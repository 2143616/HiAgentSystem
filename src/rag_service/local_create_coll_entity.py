#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地建库脚本：
- 直接读取 config/generate_rag_config.py 中的 KNOWLEDGE_BASE_TYPE_CONFIG
- 使用 milvus_op/milvus_opreation.py 提供的 Milvus_Collection_Opreation 创建集合
- 可选地复用 rag_langchain.RAGCoreService 的文档处理逻辑完成数据导入
- 新增自定义文件导入能力，可通过 --file-path + --collection-name 仅针对某个集合插入数据

使用方式示例：
    python rag_service/local_create_coll_entity.py --drop-existing --only-types demand_chunks
    python rag_service/local_create_coll_entity.py \
        --only-types demand_chunks \
        --collection-name TestDemandListContent_testCaseEval1 \
        --file-path /home/cv_team/public/TestAgentDev/data/processed/required/chunks/demand_chunks_京北方盘庚测试云-数据管理平台操作手册V4.6.2.json

        # --file-path /home/cv_team/public/TestAgentDev/data/processed/required/chunks/demand_chunks_数据管理平台需求规格说明书V0.20250717.json

参数说明：
    --drop-existing   集合已存在时先删除再重建
    --only-types TYPE1,TYPE2   只处理指定 source_type（逗号分隔）
    --skip-data       仅创建集合，不执行文档导入
    --force-data-rebuild  在导入阶段强制重建知识库（相当于 build_knowledge_base(force_rebuild=True)）
    --file-path PATH  指定单个数据文件，直接导入该文件解析出的文档
    --collection-name NAME   仅处理指定集合（配合 --file-path 可实现精准导入）
"""

#测试图像文本入库
#python rag_service/local_create_coll_entity.py --drop-existing --only-types demand_images



from typing import Any, Dict, Optional, Set


import argparse
import sys
from pathlib import Path

# 确保 TestAgent 根目录在 sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config.generate_rag_config import KNOWLEDGE_BASE_TYPE_CONFIG  # noqa: E402
from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation  # noqa: E402
from src.log_set import LogManager  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="本地创建 Milvus 集合并导入实体")
    parser.add_argument(
        "--drop-existing",
        action="store_true",
        help="如果集合已存在，则先删除再重建",
    )
    parser.add_argument(
        "--only-types",
        type=str,
        default="",
        help="仅处理指定 source_type（逗号分隔），例如 testpoint,testcase",
    )
    parser.add_argument(
        "--skip-data",
        action="store_true",
        help="仅创建集合，不执行文档导入",
    )
    parser.add_argument(
        "--force-data-rebuild",
        action="store_true",
        help="导入阶段强制重建知识库数据（build_knowledge_base(force_rebuild=True)）",
    )
    parser.add_argument(
        "--file-path",
        type=str,
        default="",
        help="指定单个文件路径，仅导入该文件内容",
    )
    parser.add_argument(
        "--collection-name",
        type=str,
        default="",
        help="仅处理指定集合名称，可配合 --file-path 精准导入",
    )
    return parser.parse_args()


def _build_collection_mapping() -> Dict[str, str]:
    """collection -> source_type 映射"""
    mapping: Dict[str, str] = {}
    for source_type, cfg in KNOWLEDGE_BASE_TYPE_CONFIG.items():
        for collection_name in cfg.get("collections", []) or []:
            if collection_name:
                mapping[collection_name] = source_type
    return mapping


def _import_single_file(
    rag_service,
    file_path: Path,
    selected_types: Set[str],
    target_collection: str,
    logger,
) -> None:
    """复用 RAGCoreService 的加载 + 插入逻辑导入单个文件"""
    docs = rag_service._load_single_document(str(file_path))  # noqa: SLF001
    if not docs:
        logger.warning("文件 %s 未解析出任何文档，跳过导入", file_path)
        return

    allowed_types = {t.strip().lower() for t in selected_types if t.strip()}
    if allowed_types:
        before = len(docs)
        docs = [
            doc
            for doc in docs
            if str(doc.metadata.get("source_type", "")).strip().lower() in allowed_types
        ]
        if not docs:
            logger.warning(
                "文件 %s 中未找到匹配 source_type=%s 的文档，跳过导入",
                file_path,
                ",".join(sorted(allowed_types)),
            )
            return
        if before != len(docs):
            logger.info("根据 source_type 过滤文档: %s -> %s", before, len(docs))

    if target_collection:
        for doc in docs:
            metadata = dict(doc.metadata or {})
            metadata["target_collection"] = target_collection
            doc.metadata = metadata

    rag_service._add_documents_with_defaults(docs)  # noqa: SLF001
    logger.info("文件 %s 导入完成，共插入 %s 个文档", file_path, len(docs))


def main():
    args = parse_args()
    logger = LogManager.get_logger("LocalCreateCollection")
    # 屏蔽 urllib3 DEBUG 日志（避免Ollama或HTTP请求刷屏）
    try:
        import logging
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)
    except Exception:
        pass
    
    selected_types: Set[str] = set()
    if args.only_types:
        selected_types = {t.strip().lower() for t in args.only_types.split(",") if t.strip()}

    if selected_types:
        missing = [t for t in selected_types if t not in KNOWLEDGE_BASE_TYPE_CONFIG]
        if missing:
            logger.error("未知的 source_type: %s", ",".join(missing))
            sys.exit(1)

    target_collection = args.collection_name.strip()
    collection_mapping = _build_collection_mapping()
    if target_collection:
        owner_type = collection_mapping.get(target_collection)
        if not owner_type:
            if not selected_types:
                logger.error(
                    "未知的集合名称: %s，且未提供 --only-types，无法推断 source_type",
                    target_collection,
                )
                sys.exit(1)
            if len(selected_types) != 1:
                logger.error(
                    "未知的集合名称: %s，当前 --only-types=%s 无法唯一确定 source_type",
                    target_collection,
                    ",".join(sorted(selected_types)),
                )
                sys.exit(1)
            owner_type = next(iter(selected_types))
            cfg = KNOWLEDGE_BASE_TYPE_CONFIG.get(owner_type)
            if not cfg:
                logger.error("source_type=%s 未在配置中定义", owner_type)
                sys.exit(1)
            collections = cfg.setdefault("collections", [])
            if target_collection not in collections:
                collections.append(target_collection)
                logger.info(
                    "集合 %s 不存在配置，已附加到 source_type=%s 并将在执行时自动创建",
                    target_collection,
                    owner_type,
                )
            collection_mapping[target_collection] = owner_type
        if selected_types and owner_type not in selected_types:
            logger.error(
                "集合 %s 属于 source_type=%s，但 --only-types 不包含该类型",
                target_collection,
                owner_type,
            )
            sys.exit(1)
        selected_types = {owner_type}
        logger.info(
            "根据集合名称限制 source_type=%s",
            owner_type,
        )

    file_path: Optional[Path] = None
    if args.file_path:
        file_path = Path(args.file_path).expanduser().resolve()
        if not file_path.is_file():
            logger.error("指定的文件不存在: %s", file_path)
            sys.exit(1)
        if not (selected_types or target_collection):
            logger.error("--file-path 需要配合 --only-types 或 --collection-name 使用")
            sys.exit(1)

    milvus = Milvus_Collection_Opreation()

    logger.info(
        (
            "开始本地集合创建：drop_existing=%s, types=%s, skip_data=%s, "
            "force_data_rebuild=%s, file=%s, collection=%s"
        ),
        args.drop_existing,
        ",".join(sorted(selected_types)) if selected_types else "ALL",
        args.skip_data,
        args.force_data_rebuild,
        str(file_path) if file_path else "CONFIGURED",
        target_collection or "ALL",
    )

    for source_type, cfg in KNOWLEDGE_BASE_TYPE_CONFIG.items():
        if selected_types and source_type not in selected_types:
            continue

        collections = cfg.get("collections", []) or []
        field_list = cfg.get("field_list", [])
        if not collections or not field_list:
            logger.warning("source_type=%s 缺少 collections 或 field_list，跳过", source_type)
            continue

        for collection_name in collections:
            if not collection_name:
                continue
            if target_collection and collection_name != target_collection:
                continue

            logger.info("处理集合 %s (source_type=%s)", collection_name, source_type)
            if args.drop_existing:
                try:
                    if milvus.client.has_collection(collection_name):
                        logger.info("集合已存在，删除: %s", collection_name)
                        milvus.client.drop_collection(collection_name)
                except Exception as drop_err:
                    logger.warning("删除集合 %s 失败: %s", collection_name, drop_err)

            err_code, err_msg = milvus.create_collection(collection_name, field_list)
            if err_code != 0:
                logger.error("创建集合 %s 失败: %s", collection_name, err_msg)
            else:
                logger.info("集合 %s 创建成功", collection_name)

    if args.skip_data:
        logger.info("跳过文档导入阶段，仅创建集合")
    else:
        logger.info("开始文档导入阶段，force_rebuild=%s", args.force_data_rebuild)
        from rag_service.rag_langchain import RAGCoreService  # noqa: E402

        rag = RAGCoreService()
        if selected_types:
            rag.restrict_source_types(selected_types)
        rag.initialize(force_rebuild=False)

        if file_path:
            logger.info(
                "使用自定义文件导入：file=%s, target_collection=%s",
                file_path,
                target_collection or "AUTO",
            )
            _import_single_file(rag, file_path, selected_types, target_collection, logger)
        else:
            rag.build_knowledge_base(
                force_rebuild=args.force_data_rebuild,
                allowed_source_types=selected_types if selected_types else None
            )
        logger.info("文档导入完成")

    logger.info("本地建库脚本执行完毕")


if __name__ == "__main__":
    main()

