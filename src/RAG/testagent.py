"""
testagent.py —— RAG Agent 测试脚本

从 Milvus kb_risk 集合检索风险知识，基于检索结果生成 Agent 回答。

用法:
    python src/RAG/testagent.py "查询内容"
    python src/RAG/testagent.py "查询内容" --mode generate
    python src/RAG/testagent.py "查询内容" --mode recommend
    python src/RAG/testagent.py "查询内容" --top_k 3
"""
import warnings
warnings.filterwarnings("ignore")

import argparse
import logging
import os
import sys

import yaml
from langchain_openai import ChatOpenAI

# 项目根路径
CURRENT_FILE = os.path.abspath(__file__)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_FILE)))
sys.path.insert(0, ROOT_DIR)

from src.tools.embedding_tools import embed_texts
from src.tools.retrieval_tools import retrieve_by_group

logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ── 加载配置 ──────────────────────────────────────────
with open(os.path.join(ROOT_DIR, "config.yml"), "r", encoding="utf-8") as f:
    config = yaml.safe_load(f)

# ── 初始化 LLM ────────────────────────────────────────
llm = ChatOpenAI(
    model=config["LLM"]["model_name"],
    base_url=config["LLM"]["url"],
    api_key=config["LLM"]["api_key"],
    temperature=0.0,
)

# 检索配置组：对应 retrieval_config.yml 中的 defect_recommendation_retrieval
RETRIEVAL_GROUP = "defect_recommendation_retrieval"

def recommend(query: str, top_k: int = 5) -> list[dict]:
    """
    流程: query → Embedding → Milvus 混合检索 → 返回文档列表
    """
    logger.info("[recommend] 向量化查询: %s", query)

    # 1. 文本 → 向量
    query_vectors = embed_texts([query])
    query_vector = query_vectors[0]

    # 2. Milvus 混合检索（稠密 + 稀疏双路召回）
    logger.info("[recommend] 检索配置组 '%s'，top_k=%d", RETRIEVAL_GROUP, top_k)
    try:
        results = retrieve_by_group(
            config_group=RETRIEVAL_GROUP,
            query_texts=[query],
            query_vectors=[query_vector],
        )
    except Exception as e:
        # 混合检索失败时降级为纯向量检索
        logger.warning("[recommend] 混合检索失败，降级为纯向量检索: %s", e)
        from src.tools.retrieval_tools import _new_client, _run_dense_search

        client = _new_client()
        hits = _run_dense_search(
            client=client,
            collection_name="kb_risk",
            query_vector=query_vector,
            limit=top_k,
        )
        docs = []
        for hit in hits:
            text = str(getattr(getattr(hit, "entity", {}), "get", lambda k: "")("text") or getattr(hit, "text", ""))
            score = getattr(hit, "distance", getattr(hit, "score", 0.0))
            docs.append({"text": text, "score": float(score), "collection_name": "kb_risk"})
        return docs[:top_k]

    if not results or not results[0].get("results"):
        logger.warning("[recommend] 未检索到相关文档")
        return []

    docs = results[0]["results"][:top_k]
    for doc in docs:
        logger.info("  score=%.4f | %s...", doc["score"], doc["text"][:80])

    logger.info("[recommend] 共检索到 %d 条文档", len(docs))
    return docs

def generate(query: str, top_k: int = 5) -> str:
    """
    流程: query → Embedding → Milvus 检索 → 拼接上下文 → LLM 生成回答
    """
    logger.info("[generate] 向量化查询: %s", query)

    # 1. 文本 → 向量
    query_vectors = embed_texts([query])
    query_vector = query_vectors[0]

    # 2. Milvus 检索
    logger.info("[generate] 检索配置组 '%s'，top_k=%d", RETRIEVAL_GROUP, top_k)
    try:
        results = retrieve_by_group(
            config_group=RETRIEVAL_GROUP,
            query_texts=[query],
            query_vectors=[query_vector],
        )
    except Exception as e:
        logger.warning("[generate] 混合检索失败，降级为纯向量检索: %s", e)
        from src.tools.retrieval_tools import _new_client, _run_dense_search

        client = _new_client()
        hits = _run_dense_search(
            client=client,
            collection_name="kb_risk",
            query_vector=query_vector,
            limit=top_k,
        )
        results = [{"query_text": query, "results": []}]
        for hit in hits:
            text = str(getattr(getattr(hit, "entity", {}), "get", lambda k: "")("text") or getattr(hit, "text", ""))
            score = getattr(hit, "distance", getattr(hit, "score", 0.0))
            results[0]["results"].append({
                "text": text,
                "score": float(score),
                "collection_name": "kb_risk",
            })

    if not results or not results[0].get("results"):
        return "❌ 未检索到相关上下文，无法回答该问题。"

    # 3. 构建上下文
    context_parts = []
    for i, doc in enumerate(results[0]["results"][:top_k], 1):
        context_parts.append(f"【文档{i}】相似度={doc['score']:.4f}\n{doc['text']}")
    context = "\n\n".join(context_parts)

    # 4. 调用 LLM 生成
    prompt = f"""你是一个测试知识助手。请根据以下检索到的知识库内容回答用户问题。
如果知识库中没有相关信息，请如实说明"根据现有知识库无法回答"，不要编造内容。

══════════ 知识库检索结果 ══════════
{context}
═══════════════════════════════════

用户问题：{query}

请给出准确、基于知识库内容的回答："""

    logger.info("[generate] 调用 %s 生成回答...", config["LLM"]["model_name"])
    response = llm.invoke(prompt)
    answer = response.content

    logger.info("[generate] 回答生成完成，长度: %d 字", len(answer))
    return answer

#配置项
# ═══════════════════════════════════════════════════════
DEFAULT_MODE = "generate"
DEFAULT_TOP_K = 20
# ═══════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="RAG Agent 测试：检索 kb_risk 集合 + 生成回答")
    parser.add_argument("query", nargs="?", default=None, help="查询文本（不填则交互输入）")
    parser.add_argument("--mode", "-m", choices=["recommend", "generate"], default=DEFAULT_MODE,
                        help=f"模式: recommend=仅检索, generate=检索+生成 (默认: {DEFAULT_MODE})",)
    parser.add_argument("--top_k", "-k", type=int, default=DEFAULT_TOP_K,help=f"检索返回数量 (默认: {DEFAULT_TOP_K})",)

    args = parser.parse_args()

    query = args.query or input("请输入问题: ").strip()
    if not query:
        print("问题不能为空")
        return

    print(f"\n{'=' * 60}")
    print(f"  模式: {args.mode}")
    print(f"  查询: {query}")
    print(f"  Top-K: {args.top_k}")
    print(f"{'=' * 60}\n")

    if args.mode == "recommend":
        docs = recommend(query=query, top_k=args.top_k)
        print(f"\n{'─' * 40}")
        print(f"  检索结果 共 {len(docs)} 条")
        print(f"{'─' * 40}")
        for i, doc in enumerate(docs, 1):
            print(f"\n  [{i}] score={doc['score']:.4f}  collection={doc.get('collection_name', 'kb_risk')}")
            print(f"  {doc['text'][:200]}{'...' if len(doc['text']) > 200 else ''}")
        print()

    elif args.mode == "generate":
        answer = generate(query=query, top_k=args.top_k)
        print(f"\n{'─' * 40}")
        print(f"  Agent 回答")
        print(f"{'─' * 40}")
        print(answer)
        print()


if __name__ == "__main__":
    main()
