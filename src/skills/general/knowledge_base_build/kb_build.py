#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import logging

from src.tools.embedding_tools import embed_texts
from src.tools.milvus_tools import build_milvus_entities, upsert_entities_by_type

logger = logging.getLogger(__name__)


def _record_to_text(record: dict) -> str:
    data = record["data"]
    return "\n".join([f"{k}: {v}" for k, v in data.items()])#取出内层data字典，键值对换行拼接成一段自然文本，作为后续向量化原文。


#uild_embeddings 内部执行: 文本拼接 → embed_texts向量化 → build_milvus_entities组装 → upsert_entities_by_type写入Milvus集合
def build_embeddings(records: list[dict], type_name: str, status: bool = False) -> dict:
    # 所有数据转文本
    texts = [_record_to_text(record) for record in records]
    logger.info("embedding start:type_name=%s,text_count=%s", type_name, len(texts))
    # 文本向量化
    vectors = embed_texts(texts=texts)
    logger.info("向量化完成：vector_count=%s", len(vectors))
    # 组装 Milvus 入库结构化数据
    entities = build_milvus_entities(
        records=records,
        type_name=type_name,
        dense_vectors=vectors,
        status=status,
    )
    logger.info("数据组装完成：entity_count=%s", len(entities))
    logger.info("milvus upsert start:type_name=%s,entity_count=%s", type_name, len(entities))
    #Milvus upsert 写入（存在即更新、不存在则新增）
    upsert_result = upsert_entities_by_type(type_name=type_name, entities=entities)
    logger.info(
        "入库完成：collection_name=%s,upsert_count=%s,collection_created=%s",
        upsert_result["collection_name"],
        upsert_result["count"],
        upsert_result["collection_created"],
    )
    return {
        "record_count": len(records),
        "vector_count": len(vectors),
        "upsert": upsert_result,
        "entities": entities,
    }
