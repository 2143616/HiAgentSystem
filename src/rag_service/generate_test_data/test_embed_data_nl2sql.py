#!/usr/bin/env python3
"""
读取 test_embed_data_nl2sql.json，计算 answer 与各 ground_truth 文本的相似度，
输出到 test_embed_data_nl2sql_similarity.json。

执行示例（在当前目录含输入文件的情况下）：
python test_embed_data_nl2sql.py --input test_embed_data_nl2sql_TestNL2SQL_1217.json --output test_embed_data_nl2sql_similarity_TestNL2SQL_1217.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Iterable, Sequence

# 添加 TestAgent 根目录到 Python 路径
PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from src.rag_service import rag_langchain  # noqa: E402


def _resolve_device(local_cfg: dict) -> str:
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
            model_dir
            if os.path.isabs(model_dir)
            else os.path.abspath(os.path.join(str(PROJECT_ROOT), model_dir))
        )
        device = _resolve_device(local_cfg)
        return rag_langchain.LocalSTEmbeddings(
            abs_model_dir, device=device, normalize=normalize
        )

    embed_url = rag_langchain.embed_url
    embed_model = rag_langchain.embed_model
    if not embed_url or not embed_model:
        raise RuntimeError("未检测到 embedding 服务配置，请检查 config.yml")
    return rag_langchain.CustomOllamaEmbeddings(base_url=embed_url, model=embed_model)


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    if len(vec_a) != len(vec_b):
        raise ValueError("向量维度不一致，无法计算余弦相似度")
    dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0 or norm_b == 0:
        raise ValueError("检测到零向量，无法计算余弦相似度")
    return dot_product / (norm_a * norm_b)


def _iter_records(data) -> Iterable[dict]:
    if isinstance(data, dict):
        yield data
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                yield item
            else:
                raise ValueError("列表元素必须为对象")
    else:
        raise ValueError("JSON 需为对象或对象列表")


def compute_similarity(
    records: Iterable[dict],
    embedder,
    answer_field: str = "answer",
    gt_prefix: str = "ground_truth",
) -> list[dict]:
    results: list[dict] = []
    for idx, rec in enumerate(records):
        if answer_field not in rec:
            raise KeyError(f"记录缺少字段: {answer_field} (index={idx})")
        answer_text = str(rec[answer_field])
        answer_vec = embedder.embed_query(answer_text)

        gt_keys = [k for k in rec.keys() if k.startswith(gt_prefix)]
        if not gt_keys:
            continue
        for gt_key in sorted(gt_keys):
            gt_text = rec[gt_key]
            if gt_text is None or gt_text == "":
                continue
            gt_str = str(gt_text)
            gt_vec = embedder.embed_query(gt_str)
            score = cosine_similarity(answer_vec, gt_vec)
            results.append(
                {
                    "record_index": idx,
                    "ground_truth_key": gt_key,
                    "answer": answer_text,
                    "ground_truth": gt_str,
                    "similarity": score,
                }
            )
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="计算 NL2SQL 测试数据的相似度")
    parser.add_argument(
        "--input",
        default="test_embed_data_nl2sql.json",
        help="输入 JSON 文件（包含 answer 与 ground_truth*），默认当前目录下同名文件",
    )
    parser.add_argument(
        "--output",
        default="test_embed_data_nl2sql_similarity.json",
        help="输出相似度结果 JSON 文件，默认写到当前目录",
    )
    parser.add_argument(
        "--answer-field", default="answer", help="answer 字段名，默认 answer"
    )
    parser.add_argument(
        "--ground-truth-prefix",
        default="ground_truth",
        help="ground truth 字段前缀，默认 ground_truth",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    embedder = _create_embedding_client()
    results = compute_similarity(
        _iter_records(data),
        embedder,
        answer_field=args.answer_field,
        gt_prefix=args.ground_truth_prefix,
    )

    # 按问题分组并在组内按分数从高到低排序
    results.sort(key=lambda x: (x["record_index"], -x["similarity"]))

    # 追加组内排名
    ranked: list[dict] = []
    current_idx = None
    rank = 0
    for item in results:
        if item["record_index"] != current_idx:
            current_idx = item["record_index"]
            rank = 1
        else:
            rank += 1
        new_item = dict(item)
        new_item["rank"] = rank
        ranked.append(new_item)
    results = ranked

    if not results:
        raise RuntimeError("未生成任何相似度结果，请检查输入数据字段")

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=4)

    print(f"已写入 {len(results)} 条相似度记录 -> {args.output}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"计算失败: {exc}", file=sys.stderr)
        sys.exit(1)
