#!/usr/bin/env python3
"""
简易脚本：调用 `rag_service.rag_langchain` 中的 embedding 服务计算两个文本的余弦相似度。

用法示例:
    python test_embedding.py "文本1" "文本2"
    python test_embedding.py --json-file test_embed_data.json --json-all
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Sequence

# 添加 TestAgent 根目录到 Python 路径
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from src.rag_service import rag_langchain

def _resolve_device(local_cfg: dict) -> str:
    """按配置和硬件情况选择 embedding 设备。"""
    device_cfg = str(local_cfg.get("device", "auto")).lower()
    has_cuda = False
    try:
        import torch  # type: ignore

        has_cuda = torch.cuda.is_available()
    except Exception:
        has_cuda = False

    if device_cfg == "cpu":
        return "cpu"
    if device_cfg in ("cuda", "auto") and has_cuda:
        return "cuda"
    return "cpu"


def _create_embedding_client():
    """复用 rag_langchain 与配置的逻辑，创建 embedding 客户端。"""
    service_cfg = rag_langchain.local_embed_service_config or {}
    svc_url = (service_cfg.get("url") or "").strip()
    if svc_url:
        return rag_langchain.LocalEmbeddingServiceClient(
            base_url=svc_url,
            embedding_path=service_cfg.get("embedding_path"),
        )

    local_cfg = rag_langchain.local_embed_config or {}
    if local_cfg.get("enabled"):
        model_dir = local_cfg.get("model_dir")
        if not model_dir:
            raise ValueError("local embedding 配置缺少 model_dir")

        normalize = bool(local_cfg.get("normalize", True))
        abs_model_dir = (
            model_dir if os.path.isabs(model_dir) else os.path.abspath(os.path.join(str(PROJECT_ROOT), model_dir))
        )
        device = _resolve_device(local_cfg)
        return rag_langchain.LocalSTEmbeddings(abs_model_dir, device=device, normalize=normalize)

    embed_url = rag_langchain.embed_url
    embed_model = rag_langchain.embed_model
    if not embed_url or not embed_model:
        raise RuntimeError("未检测到 embedding 服务配置，请检查 config.yml")
    return rag_langchain.CustomOllamaEmbeddings(base_url=embed_url, model=embed_model)


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """手动计算两个向量的余弦相似度。"""
    if len(vec_a) != len(vec_b):
        raise ValueError("向量维度不一致，无法计算余弦相似度")

    dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))

    if norm_a == 0 or norm_b == 0:
        raise ValueError("检测到零向量，无法计算余弦相似度")

    return dot_product / (norm_a * norm_b)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="调用 RAG embedding 服务计算文本余弦相似度")
    parser.add_argument("text_a", nargs="?", help="第一个文本，当未提供 --json-file 时必填")
    parser.add_argument("text_b", nargs="?", help="第二个文本，当未提供 --json-file 时必填")
    parser.add_argument("--json-file", help="包含待比较文本的 JSON 文件")
    parser.add_argument(
        "--json-index",
        type=int,
        default=0,
        help="当 JSON 为列表时选择第几个对象，默认 0",
    )
    parser.add_argument(
        "--json-all",
        action="store_true",
        help="当 JSON 为列表时，遍历并计算全部对象",
    )
    parser.add_argument(
        "--json-field-a",
        default="answer",
        help="JSON 文件中第一个文本字段名，默认 answer",
    )
    parser.add_argument(
        "--json-field-b",
        default="ground_truth",
        help="JSON 文件中第二个文本字段名，默认 ground_truth",
    )
    return parser.parse_args()


def _load_text_pairs_from_json(
    file_path: str,
    field_a: str,
    field_b: str,
    index: int = 0,
    load_all: bool = False,
) -> list[tuple[str, str]]:
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    records: list[dict]
    if isinstance(data, list):
        if not data:
            raise ValueError("JSON 列表为空，无法读取文本")
        if load_all:
            records = data
        else:
            try:
                records = [data[index]]
            except IndexError as exc:
                raise IndexError(f"JSON 列表索引越界: {index}") from exc
    elif isinstance(data, dict):
        records = [data]
    else:
        raise ValueError("不支持的 JSON 结构，只能是对象或对象列表")

    pairs: list[tuple[str, str]] = []
    for idx, record in enumerate(records):
        if field_a not in record or field_b not in record:
            raise KeyError(f"JSON 记录缺少字段: {field_a} 或 {field_b} (index={idx})")
        pairs.append((str(record[field_a]), str(record[field_b])))
    return pairs


def _resolve_text_pairs(args: argparse.Namespace) -> list[tuple[str, str]]:
    if args.json_file:
        return _load_text_pairs_from_json(
            args.json_file,
            args.json_field_a,
            args.json_field_b,
            index=args.json_index,
            load_all=args.json_all,
        )
    if args.text_a is None or args.text_b is None:
        raise ValueError("请提供两个文本，或使用 --json-file 指定 JSON 输入")
    return [(args.text_a, args.text_b)]


def main():
    args = parse_args()
    text_pairs = _resolve_text_pairs(args)
    embedder = _create_embedding_client()
    multi_pairs = len(text_pairs) > 1

    for idx, (text_a, text_b) in enumerate(text_pairs):
        vec_a = embedder.embed_query(text_a)
        vec_b = embedder.embed_query(text_b)
        score = cosine_similarity(vec_a, vec_b)

        if multi_pairs:
            print(f"=== 记录 {idx} ===")
        print(f"文本1向量维度: {len(vec_a)}")
        print(f"文本2向量维度: {len(vec_b)}")
        print(f"余弦相似度: {score:.6f}")
        if multi_pairs:
            print()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"计算失败: {exc}", file=sys.stderr)
        sys.exit(1)

