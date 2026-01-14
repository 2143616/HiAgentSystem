'''
251110

使用方法：
1. 单条查询模式
python /home/cv_team/public/TestAgentDev/RAG_workspace_public_forEval/src/rag/test_retrieve.py \
  --collections TestDemandListContent_0717 \
  --query "数据申请/查看申请" \
  --top_k 5

2. 批量查询模式
python /home/cv_team/public/TestAgentDev/RAG_workspace_public_forEval/src/rag/test_retrieve.py \
  --input_json /home/cv_team/public/TestAgentDev/eval_RAG/test_recall_precision/dataset_from_0717_select.json \
  --output_json /home/cv_team/public/TestAgentDev/eval_RAG/test_recall_precision/dataset_from_0717_select_retrieved_top3.json \
  --collections TestDemandListContent_0717 \
  --top_k 3
'''

import argparse
import json
import os
import sys
from typing import List, Dict, Any
from pathlib import Path


# 确保 TestAgent 根目录在 sys.path 中
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="检索模块测试：基于集合名称与问题进行混合检索与重排序（不初始化/不入库）"
    )
    # 批量评测模式参数
    parser.add_argument(
        "--input_json",
        type=str,
        help="输入问题数据集文件（JSON数组）。若提供则按批量模式运行。",
    )
    parser.add_argument(
        "--output_json",
        type=str,
        help="输出结果文件（JSON）。未提供时默认与输入文件同目录，追加 .retrieved.json 后缀。",
    )
    parser.add_argument(
        "--max_items",
        type=int,
        default=0,
        help="仅处理前 N 条（默认0表示处理全部）。",
    )
    parser.add_argument(
        "--collections",
        type=str,
        required=True,
        help="要检索的集合名称，多个以英文逗号分隔，例如：TestPoint_bm25_test,TestDemandListContent_0717",
    )
    parser.add_argument(
        "--query",
        type=str,
        required=False,
        default="",
        help="检索问题/查询语句",
    )
    parser.add_argument(
        "--top_k",
        type=int,
        default=5,
        help="返回的候选个数（默认5）",
    )
    parser.add_argument(
        "--no_rerank",
        action="store_true",
        help="禁用重排序（默认依据配置启用）",
    )
    return parser.parse_args()


def run_retrieve(collection_names: List[str], query: str, top_k: int, disable_rerank: bool) -> Dict[str, Any]:
    """
    只执行：问询解析 -> 混合检索 ->（可选）重排序
    不执行：知识库初始化、文档入库
    """
    # 延迟导入，避免副作用
    from src.config.rag_config import MILVUS_CONFIG, RERANK_CONFIG  # type: ignore

    # 兼容多种导入路径：优先包导入，失败则按文件路径动态加载
    TestPointRAG = None
    parse_testpoint_query_llm = None
    try:
        from src.rag.rag_langchain import TestPointRAG as _TPR  # type: ignore
        TestPointRAG = _TPR
    except Exception:
        try:
            from rag.rag_langchain import TestPointRAG as _TPR2  # type: ignore
            TestPointRAG = _TPR2
        except Exception:
            try:
                import importlib.util
                _rlc_path = os.path.join(WORKSPACE_SRC, "rag", "rag_langchain.py")
                spec = importlib.util.spec_from_file_location("rag_langchain", _rlc_path)
                if spec and spec.loader:
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)  # type: ignore
                    TestPointRAG = getattr(module, "TestPointRAG", None)
            except Exception:
                TestPointRAG = None

    # 解析器同样做兼容处理
    try:
        from src.rag.parse_testpoint_query import parse_testpoint_query as _pql  # type: ignore
        parse_testpoint_query_llm = _pql
    except Exception:
        try:
            from rag.parse_testpoint_query import parse_testpoint_query as _pql2  # type: ignore
            parse_testpoint_query_llm = _pql2
        except Exception:
            try:
                import importlib.util
                _pq_path = os.path.join(WORKSPACE_SRC, "rag", "parse_testpoint_query.py")
                spec = importlib.util.spec_from_file_location("parse_testpoint_query", _pq_path)
                if spec and spec.loader:
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)  # type: ignore
                    parse_testpoint_query_llm = getattr(module, "parse_testpoint_query", None)
            except Exception:
                parse_testpoint_query_llm = None

    if TestPointRAG is None:
        raise ModuleNotFoundError("未能导入 TestPointRAG，请检查 Python 路径与文件位置是否正确")

    # 覆盖检索集合
    MILVUS_CONFIG["collection_names"] = [name.strip() for name in collection_names if name.strip()]

    # 可选禁用重排
    if disable_rerank:
        RERANK_CONFIG["enabled"] = False
    else:
        # 同步覆盖重排后的输出数量，使其与 --top_k 一致
        try:
            if isinstance(top_k, int) and top_k > 0:
                RERANK_CONFIG["top_k_after_rerank"] = top_k
        except Exception:
            pass

    rag = TestPointRAG()

    # 仅最小化初始化：embedding、milvus客户端、重排模型（如开启）
    rag._setup_embeddings()
    rag.milvus_ops = rag._create_milvus_ops()
    rag._setup_rerank_model()

    # 问询解析（失败则回退原始query）
    final_query = query
    if parse_testpoint_query_llm is not None:
        try:
            parsed = parse_testpoint_query_llm(
                prompt=query,
                sys_name="",
                func_module="",
                func_module_desc="",
                testpoint_max_number=top_k,
                use_llm=True,
            )
            if isinstance(parsed, dict):
                final_query = parsed.get("prompt", query) or query
        except Exception:
            pass

    # 执行混合检索（内部按配置决定是否BM25混合、是否启用rerank）
    results = rag._custom_similarity_search(final_query, k=top_k)

    # 结构化输出
    output_items: List[Dict[str, Any]] = []
    for item in results:
        if len(item) == 3:
            doc, sim_score, rerank_score = item
        else:
            doc, sim_score = item
            rerank_score = None
        output_items.append(
            {
                "content": getattr(doc, "page_content", ""),
                "metadata": getattr(doc, "metadata", {}),
                "similarity_score": float(sim_score) if sim_score is not None else None,
                "rerank_score": float(rerank_score) if rerank_score is not None else None,
            }
        )

    return {
        "code": "000000",
        "success": True,
        "message": "retrieve_success",
        "data": {
            "query_original": query,
            "query_parsed": final_query,
            "collections": MILVUS_CONFIG.get("collection_names", []),
            "top_k": top_k,
            "results": output_items,
        },
    }


def _resolve_path_candidate(path_str: str) -> str:
    """
    兼容路径解析：支持绝对/相对路径，尝试在常见根目录下定位文件。
    """
    if not path_str:
        raise FileNotFoundError("未提供路径")
    candidates = []
    if os.path.isabs(path_str):
        candidates.append(path_str)
    else:
        cwd = os.getcwd()
        candidates.extend([
            os.path.join(cwd, path_str),
            os.path.join(WORKSPACE_ROOT, path_str),
            os.path.join(PROJECT_ROOT, path_str),
            os.path.join(REPO_ROOT, path_str),
        ])
    for p in candidates:
        if os.path.exists(p):
            return p
    # 未找到则返回原始（便于报错信息显示）
    return candidates[0] if candidates else path_str


def run_batch_build_dataset(
    input_json_path: str,
    output_json_path: str,
    collections: List[str],
    top_k: int,
    disable_rerank: bool,
    max_items: int = 0,
) -> Dict[str, Any]:
    """
    从问题数据集读取问题，执行检索，生成所需数据集格式：
    { "question": "", "query_parsed": "", "content": ["doc1", ...] }
    """
    in_path = _resolve_path_candidate(input_json_path)
    with open(in_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("输入JSON需为数组")

    out_items = []
    total = len(data)
    limit = max_items if isinstance(max_items, int) and max_items > 0 else total

    for idx, item in enumerate(data[:limit]):
        # 兼容多种字段名
        question = None
        if isinstance(item, dict):
            question = item.get("question") or item.get("query") or item.get("prompt")
        elif isinstance(item, str):
            question = item
        if not question:
            continue

        result = run_retrieve(collections, question, top_k, disable_rerank)
        d = result.get("data", {})
        query_parsed = d.get("query_parsed") or question
        results_list = d.get("results", []) or []
        # 收集文本内容，去重
        contents = []
        seen = set()
        for r in results_list:
            c = r.get("content", "")
            if c and c not in seen:
                contents.append(c)
                seen.add(c)

        out_items.append(
            {
                "question": question,
                "query_parsed": query_parsed,
                "content": contents,
            }
        )

    # 处理输出路径
    if not output_json_path:
        base_dir = os.path.dirname(in_path)
        base_name = os.path.basename(in_path)
        output_json_path = os.path.join(base_dir, f"{base_name}.retrieved.json")
    else:
        # 解析输出兼容路径，但必要时创建目录
        output_json_path = _resolve_path_candidate(output_json_path)
        out_dir = os.path.dirname(output_json_path)
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)

    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(out_items, f, ensure_ascii=False, indent=2)

    return {
        "code": "000000",
        "success": True,
        "message": "batch_retrieve_success",
        "input": in_path,
        "output": output_json_path,
        "count": len(out_items),
    }


def main():
    args = parse_args()
    collections = [c.strip() for c in args.collections.split(",") if c.strip()]

    # 批量模式
    if args.input_json:
        result = run_batch_build_dataset(
            input_json_path=args.input_json,
            output_json_path=args.output_json or "",
            collections=collections,
            top_k=args.top_k,
            disable_rerank=args.no_rerank,
            max_items=args.max_items,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    # 单条查询模式
    result = run_retrieve(collections, args.query, args.top_k, args.no_rerank)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

