#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import logging
from typing import Any

import requests
import yaml
from langchain_core.tools import tool
from pymilvus import AnnSearchRequest, MilvusClient, RRFRanker

logger = logging.getLogger(__name__)

CURRENT_FILE = os.path.abspath(__file__)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_FILE)))
APP_CONFIG_PATH = os.path.join(ROOT_DIR, "config.yml")
RETRIEVAL_CONFIG_PATH = os.path.join(ROOT_DIR, "src", "skills", "config", "retrieval_config.yml")

with open(APP_CONFIG_PATH, "r", encoding="utf-8") as f:
    app_config = yaml.safe_load(f)

with open(RETRIEVAL_CONFIG_PATH, "r", encoding="utf-8") as f:
    retrieval_config = yaml.safe_load(f)


def _new_client() -> MilvusClient:
    db_conf = app_config["Database"]
    uri = db_conf["url"]
    if not uri.startswith(("http://", "https://")):
        uri = f"http://{uri}"
    client = MilvusClient(uri=uri, token=db_conf["token"])
    try:
        client.use_database(db_conf["db_name"])
    except Exception:
        logger.warning("use_database('%s') failed, fallback to default", db_conf["db_name"], exc_info=True)
    return client

#从全局检索配置字典 retrieval_config，按分组名称取出对应检索配置
def _get_group_config(config_group: str) -> dict[str, Any]:
    group_conf = retrieval_config.get(config_group)
    if not isinstance(group_conf, dict):
        raise ValueError(f"retrieval config group not found: {config_group}")
    return group_conf

#统一兼容不同格式的 Milvus 检索结果 hit 对象，从中提取原始text字段字符串，供后续拼接上下文喂给大模型。
def _to_hit_text(hit: Any) -> str:
    #第一种：hit 是字典结构
    if isinstance(hit, dict):
        entity = hit.get("entity") or {}
        return str(entity.get("text") or "")
    #第二种：hit 是对象，带.entity 属性、entity 支持 get ()
    entity = getattr(hit, "entity", None)
    if entity and hasattr(entity, "get"):
        return str(entity.get("text") or "")
    #第三种：hit 对象直接自带.text 属性
    return str(getattr(hit, "text", "") or "")


def _to_hit_score(hit: Any) -> float:
    # 情况1：hit是字典
    if isinstance(hit, dict):
        value = hit.get("distance", hit.get("score", 0.0))
        return float(value if value is not None else 0.0)
    # 情况2：hit是实例对象，用属性取值
    # getattr(对象, 属性名字符串, [默认值])
    # . 是硬编码写死属性名；
    # getattr 字符串动态反射属性，配置驱动、插件化、动态路由代码全靠它。
    value = getattr(hit, "distance", getattr(hit, "score", 0.0))
    return float(value if value is not None else 0.0)

#Milvus 混合检索（稠密向量 + BM25 稀疏关键词两路并行检索，RRF 算法融合排序），返回最终合并后的命中文档列表，是 RAG 召回核心函数。
def _run_hybrid_search(client: MilvusClient,collection_name: str,query_text: str,query_vector: list[float],limit: int,) -> list[Any]:
    # ① 稀疏BM25检索：用用户原文本 → 查sparse字段
    # milvus可以将原文本内部自动生成sparse稀疏向量
    reqs = [
        AnnSearchRequest(
            data=[query_text],
            anns_field="sparse",
            param={"metric_type": "BM25"},
            limit=limit,
        ),
    # ② 稠密语义检索：用问题Embedding向量 → 查vector字段、余弦相似度
        AnnSearchRequest(
            data=[query_vector],
            anns_field="vector",
            param={"metric_type": "COSINE"},
            limit=limit,
        ),
    ]
    #hybrid_search 混合搜索 + RRF 重排
    results = client.hybrid_search(
        collection_name=collection_name,
        reqs=reqs,
        ranker=RRFRanker(k=60),
        limit=limit,
        output_fields=["text"],
    )
    #用户问题 → 生成query_text+query_vector → 本函数稠密 + 稀疏双路混合召回 → 得到 hits → _to_hit_text/_to_hit_score提取正文与分数 → 过滤低分文档 → 拼接上下文喂 LLM。
    return results[0] if results else []

#稠密向量单路检索
def _run_dense_search(client: MilvusClient,collection_name: str,query_vector: list[float],limit: int,) -> list[Any]:

    results = client.search(
        collection_name=collection_name,
        data=[query_vector],
        anns_field="vector",
        search_params={"metric_type": "COSINE"},
        limit=limit,
        output_fields=["text"],
    )
    return results[0] if results else []

# 调用本地部署的重排 (Rerank) 接口，用 Query 对候选文档做精细打分，返回和文档一一对应的相关性分数列表；自动兼容多种后端返回格式、多接口地址容错，是 RAG 召回后的精排步骤。
# RAG 流程里「召回→精排」的本地重排通用工具函数：
# 把 BM25 + 向量捞出来的一堆候选文档，丢给本地 Rerank 模型接口，
# 给每篇文档打相关性分数，用来从高到低重排文档；自带多接口容错、兼容市面上 3 种不同 rerank 接口返回格式。
def _rerank_scores(query: str, documents: list[str]) -> list[float]:
    if not documents:
        return []
    #读取本地 Rerank 服务配置、拼装请求体
    local_conf = app_config.get("local_embedding", {})
    base_url = str(local_conf.get("rerank_url", "")).strip().rstrip("/")
    if not base_url:
        raise RuntimeError("rerank_url not configured in local_embedding section")
    payload = {
        "query": query,# 原始查询文本
        "documents": documents, # 候选文档列表（标准字段名）
        "candidates": documents,# 候选文档列表（兼容另一种字段名）
        "batch_size": local_conf.get("rerank_batch_size"),
        "max_length": local_conf.get("rerank_max_length"),
        "use_gpu": local_conf.get("use_gpu"),
    }
    payload = {k: v for k, v in payload.items() if v is not None}
    headers = {"Content-Type": "application/json"}
    #多接口路径容错轮询
    endpoints = ["/v1/rerank", "/api/rerank", "/rerank"]
    last_error: Exception | None = None
    for endpoint in endpoints:
        try:
            response = requests.post(f"{base_url}{endpoint}", json=payload, headers=headers, timeout=120)
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict):
                if isinstance(data.get("scores"), list):
                    return [float(x) for x in data["scores"]]
                if isinstance(data.get("data"), dict) and isinstance(data["data"].get("scores"), list):
                    return [float(x) for x in data["data"]["scores"]]
                if isinstance(data.get("order"), list):
                    score_map = {
                        int(item.get("index", -1)): float(item.get("score", -999.0))
                        for item in data["order"]
                        if isinstance(item, dict)
                    }
                    return [score_map.get(i, -999.0) for i in range(len(documents))]
        except Exception as e:
            last_error = e
            continue
    raise last_error if last_error else RuntimeError("rerank service error")

# 这是一个典型的 RAG 检索管线 —— 跨多集合检索 → 分数过滤 → 可选 rerank → 排序截断 → 返回带排名的结果。
def retrieve_by_group(config_group: str,query_texts: list[str],query_vectors: list[list[float]],) -> list[dict[str, Any]]:
    #获取配置
    group_conf = _get_group_config(config_group=config_group)
    collections = group_conf.get("target_collections") or []
    params = group_conf.get("retrieval_params") or {}
    rerank_conf = group_conf.get("rerank") or {}
    top_k = int(params.get("top_k", 10))
    score_threshold = float(params.get("score_threshold", 0.0))
    rerank_enabled = bool(rerank_conf.get("enabled", False))
    rerank_top_k = int(rerank_conf.get("top_k_after_rerank", top_k))

    if len(query_texts) != len(query_vectors):
        raise ValueError("query_texts and query_vectors length mismatch")
    #逐条查询，跨集合检索
    client = _new_client()
    all_query_results: list[dict[str, Any]] = []
    for idx, query_text in enumerate(query_texts):
        query_vector = query_vectors[idx]
        candidates: list[dict[str, Any]] = []
        for collection_name in collections:
            try:
                # 1️⃣优先：混合检索（向量 + 文本）
                # 混合检索 = 向量相似度 + 全文检索（BM25/稀疏向量），效果最好
                # B25按关键词字面相似度搜文档，靠 “词出现频率 + 文档长短” 算分数，分越高越匹配。
                hits = _run_hybrid_search(
                    client=client,
                    collection_name=collection_name,
                    query_text=query_text,
                    query_vector=query_vector,
                    limit=top_k,
                )
            except Exception:
                # 2️⃣降级：纯向量检索
                hits = _run_dense_search(
                    client=client,
                    collection_name=collection_name,
                    query_vector=query_vector,
                    limit=top_k,
                )
            for hit in hits:
                score = _to_hit_score(hit)
                #过滤低分结果
                if score < score_threshold:
                    continue
                #收集候选( 此时 candidates 是所有集合的结果合并池。)
                candidates.append(
                    {
                        "text": _to_hit_text(hit),
                        "score": score,
                        "collection_name": collection_name,
                    }
                )
        # - 把所有候选文本和原始 query 一起丢给重排序模型（如 BGE-reranker、cohere rerank）
        # - rerank 模型会输出一个更精确的相关性分数，替换掉原始的向量相似度分
        # - 然后按新分数排序，取 rerank_top_k 条
        if rerank_enabled and candidates:
            try:
                documents = [item["text"] for item in candidates]
                rerank_scores = _rerank_scores(query=query_text, documents=documents)
                for i, rerank_score in enumerate(rerank_scores):
                    candidates[i]["score"] = float(rerank_score)
                candidates.sort(key=lambda x: x["score"], reverse=True)
                candidates = candidates[:rerank_top_k]
            except Exception:
                candidates.sort(key=lambda x: x["score"], reverse=True)
                candidates = candidates[:top_k]
        else:
            candidates.sort(key=lambda x: x["score"], reverse=True)
            candidates = candidates[:top_k]

        for rank, item in enumerate(candidates, start=1):
            item["rank"] = rank

        all_query_results.append(
            {
                "query_text": query_text,
                "results": candidates,
            }
        )
    return all_query_results


@tool("retrieve_by_group")
def retrieve_by_group_tool(
    config_group: str,
    query_texts: list[str],
    query_vectors: list[list[float]],
) -> list[dict[str, Any]]:
    """Retrieve from Milvus by retrieval config group."""
    return retrieve_by_group(
        config_group=config_group,
        query_texts=query_texts,
        query_vectors=query_vectors,
    )
