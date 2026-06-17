#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
from typing import Optional

import requests
import yaml
from langchain_core.tools import tool

CURRENT_FILE = os.path.abspath(__file__)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_FILE)))
CONFIG_PATH = os.path.join(ROOT_DIR, "config.yml")

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = yaml.safe_load(f)

# 调用的是阿里云Dashscope或在部署在服务器上的本地大模型
# 支持两种后端：阿里云 DashScope 和自部署的本地 Embedding 服务
def embed_texts(texts: list[str], batch_size: Optional[int] = None) -> list[list[float]]:
    if not texts:
        return []
    emb_config = config["local_embedding"]
    backend = emb_config.get("backend", "local")
    size = batch_size or emb_config["rerank_batch_size"]#8
    vectors: list[list[float]] = []
    #- Embedding 模型的输入有最大 token 限制，一次塞太多文本会超限。
    #- 即使不超限，单次请求太大也会导致响应慢、内存高。
    #- 每批 8 条是经验值——在吞吐量和延迟之间取平衡。
    for i in range(0, len(texts), size):
        batch = texts[i : i + size]
        if backend == "dashscope":
            # 阿里 DashScope OpenAI 兼容格式
            request_url = emb_config["url"].rstrip("/") + "/embeddings"# https://dashscope.aliyuncs.com/compatible-mode/v1
            response = requests.post(
                request_url,
                json={"input": batch, "model": emb_config["embedding_model"]},#"text-embedding-v3"
                headers={
                    "accept": "application/json",
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {emb_config['api_key']}",
                },
                timeout=60,
            )
            response.raise_for_status()
            data = response.json()
            # DashScope 返回格式: {"data": [{"embedding": [...], "index": 0}, ...]}
            batch_vectors = [item["embedding"] for item in data.get("data", []) if "embedding" in item]
        else:
            # 原始本地 embedding 服务
            request_url = emb_config["url"].rstrip("/") + "/embeddings"#http://192.168.0.87:20120/embeddings
            response = requests.post(
                request_url,
                json={"texts": batch},
                headers={"accept": "application/json", "Content-Type": "application/json"},
                timeout=30,
            )
            response.raise_for_status()
            data = response.json()
            batch_vectors = data.get("vectors") or []
        vectors.extend([vec for vec in batch_vectors if isinstance(vec, list)])
    return vectors


@tool("embed_texts")
def embed_texts_tool(texts: list[str]) -> list[list[float]]:
    """Embed input texts into dense vectors."""
    return embed_texts(texts=texts)
