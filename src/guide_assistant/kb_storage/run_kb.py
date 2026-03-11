#!/usr/bin/env python3
"""
YC Guide 知识库处理脚本

一键式：读取 -> 分块 -> 存储到 Milvus

默认源目录：data/raw/documents/yc_guide/content
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path


_PROJECT_ROOT = str(Path(__file__).resolve().parents[3])
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from src.guide_assistant.kb_storage.kb_processor import process_yc_guide_documents
from src.guide_assistant.kb_storage.kb_storage import YcGuideStorage
from src.config.generate_rag_config import YC_GUIDE_COLLECTION_NAME


def _config_collection_name() -> str:
    return YC_GUIDE_COLLECTION_NAME


def main():
    parser = argparse.ArgumentParser(description="处理 YC Guide 文档并存储到 Milvus")
    parser.add_argument("--source-dir", type=str, required=True, help="源目录（必填）")
    # 集合名固定读取配置，如需覆盖，可在配置中修改
    parser.add_argument("--chunk-size", type=int, default=200, help="分块大小")
    parser.add_argument("--chunk-overlap", type=int, default=20, help="分块重叠")
    parser.add_argument("--rebuild", action="store_true", help="重建集合")
    parser.add_argument("--desensitize", action="store_true", help="启用数据脱敏")
    parser.add_argument("--no-title-enhance", action="store_true", help="关闭标题增强")

    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

    source_dir = args.source_dir
    logging.info(f"知识助手路径: {source_dir}")
    logging.info(f"集合名: {_config_collection_name()}")

    # 1) 处理与分块
    documents = process_yc_guide_documents(
        source_dir=source_dir,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        enable_title_enhance=not args.no_title_enhance,
        enable_desensitization=args.desensitize,
    )
    logging.info(f"处理完成，获得文档块数: {len(documents)}")

    # 2) 存储到 Milvus
    storage = YcGuideStorage(rebuild=args.rebuild)
    try:
        result = storage.store_documents(documents)
        logging.info(f"存储结果: {result}")
    finally:
        try:
            storage.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()


