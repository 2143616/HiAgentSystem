#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import hashlib
import logging
import os
from datetime import datetime
from typing import Any

import yaml
from langchain_core.tools import tool
from pymilvus import DataType, Function, FunctionType, MilvusClient
from tqdm import tqdm


class MilvusLimits:
    QUERY_MAX_LIMIT = 10_000  # query 单次 limit 上限，需小于 Milvus 结果窗口（如 16384）
    ID_IN_QUERY_CHUNK = 1_000  # 按 id in 分批 query，每批 id 个数
    UPSERT_BATCH_SIZE = 1_000  # insert/upsert 每批实体条数


CURRENT_FILE = os.path.abspath(__file__)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_FILE)))
CONFIG_PATH = os.path.join(ROOT_DIR, "config.yml")
COLLECTION_CONFIG_PATH = os.path.join(ROOT_DIR, "src", "skills", "config", "milvus_collections_config.yml")

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    app_config = yaml.safe_load(f)

with open(COLLECTION_CONFIG_PATH, "r", encoding="utf-8") as f:
    collection_config = yaml.safe_load(f)

logger = logging.getLogger(__name__)


#把业务字典字段规整拼接成「key: value」换行文本，过滤空值、空字符串，作为后续 Embedding 向量化的输入原文
def _build_text(data: dict[str, Any]) -> str:
    lines: list[str] = []
    for key, value in data.items():
        if value is None:
            continue
        value_str = str(value).strip()
        if value_str == "":
            continue
        lines.append(f"{key}: {value_str}")
    return "\n".join(lines)

#建立id
def _build_id(type_name: str, text: str) -> str:
    raw = f"{type_name}|{text}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()

#将原始业务数据、稠密向量、稀疏向量组装成符合 Milvus 表结构的字典列表，是向量化之后、入库之前的数据拼装函数，产出的数据直接用于 Milvus upsert/insert 入库
def build_milvus_entities(records: list[dict[str, Any]],type_name: str,dense_vectors: list[list[float]],status: bool = False,sparse_vectors: list[Any] | None = None,created_time_by_id: dict[str, str] | None = None,) -> list[dict[str, Any]]:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entities: list[dict[str, Any]] = []
    for idx, record in enumerate(tqdm(records, desc="数据组装", unit="条")):
        #拼接文本 + 生成全局唯一主键 ID
        text = _build_text(record["data"])
        entity_id = _build_id(type_name=type_name, text=text)
        created_time = now
        if created_time_by_id and entity_id in created_time_by_id:
            created_time = created_time_by_id[entity_id]
        #构造 Milvus 单条实体字典（核心字段映射）
        entity: dict[str, Any] = {
            "id": entity_id,
            "vector": dense_vectors[idx],
            "text": text,
            "status": status,
            "meta_data": {
                "created_time": created_time,
                "updated_time": now,
            },
        }
        # 可选追加稀疏向量字段
        # 稀疏召回 + 稠密召回 → RRF 融合 → Rerank 打分
        if sparse_vectors is not None:
            entity["sparse"] = sparse_vectors[idx]
        entities.append(entity)
    return entities

#根据业务分类标识 type_name，从全局配置字典 collection_config 里取出该类型对应的 Milvus 集合配置信息并返回。
def _get_collection_conf(type_name: str) -> dict[str, Any]:
    return collection_config["types"][type_name]

#读取项目配置里的 Milvus 连接信息，创建并返回一个已经切到指定数据库的 MilvusClient 实例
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

#自动生成 Milvus 的表结构 Schema + 索引配置 index_params
#Milvus 自动构建表结构 + 索引（RAG 混合检索：稠密向量 + BM25 稀疏 + 全文检索三合一）
def _build_schema_and_index(client: MilvusClient, field_list: list[dict[str, Any]]) -> tuple[Any, Any]:
    #建表
    schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=True)
    #遍历字段配置，逐个添加字段到 Schema + 配置索引
    has_text = False
    has_sparse = False
    index_params = client.prepare_index_params()
    for field in field_list:
        name = field["name"]
        #主键字段（isPrimary=True）
        if field["isPrimary"]:
            schema.add_field(field_name=name, datatype=DataType.VARCHAR, max_length=128, is_primary=True, auto_id=False)
            index_params.add_index(field_name=name, index_type="AUTOINDEX")
        #vector：稠密浮点向量
        elif name == "vector":
            schema.add_field(field_name=name, datatype=DataType.FLOAT_VECTOR, dim=field["dim"])
            index_params.add_index(field_name=name, index_type="AUTOINDEX", metric_type="COSINE")
        #text：中文原始文档字段（全文检索）
        elif name == "text":
            schema.add_field(
                field_name=name,
                datatype=DataType.VARCHAR,
                max_length=65535,
                enable_analyzer=True,
                analyzer_params={"type": "chinese"},
            )
            index_params.add_index(field_name=name, index_type="INVERTED")
            has_text = True
        #sparse：稀疏向量字段（用来存 BM25 稀疏权重
        elif name == "sparse":
            schema.add_field(field_name=name, datatype=DataType.SPARSE_FLOAT_VECTOR)
            has_sparse = True
        #status /meta_data 业务拓展字段
        elif name == "status":
            schema.add_field(field_name=name, datatype=DataType.BOOL)
        elif name == "meta_data":
            schema.add_field(field_name=name, datatype=DataType.JSON)
    if has_text and has_sparse:
        bm25_func = Function(
            name="bm25",
            function_type=FunctionType.BM25,
            input_field_names=["text"],
            output_field_names=["sparse"],
        )
        #给 Milvus 注册内置 BM25 计算函数：插入 text 原文时，Milvus 数据库内部自动分词、自动算出 BM25 稀疏向量，自动填充到 sparse 字段，不用你代码手动生成稀疏向量。
        schema.add_function(bm25_func)
        index_params.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")
    return schema, index_params

#自动生成表结构 + 索引并新建集合
def ensure_collection_by_type(type_name: str) -> dict[str, Any]:
    # 1. 根据类型名读取该集合的完整配置（字段、集合名、维度等）
    conf = _get_collection_conf(type_name=type_name)
    collection_name = conf["collection_name"]
    field_list = conf["field_list"]
    # 2. 创建 Milvus 客户端连接
    client = _new_client()
    # 3. 判断集合是否已存在
    if client.has_collection(collection_name=collection_name):
        try:
            client.load_collection(collection_name=collection_name)
            return {"type": type_name, "collection_name": collection_name, "created": False}
        except Exception:
            logger.warning(
                "load_collection('%s') failed, dropping and recreating", collection_name, exc_info=True
            )
            client.drop_collection(collection_name=collection_name)
    # 4. 集合不存在：构建 Schema + 索引配置
    schema, index_params = _build_schema_and_index(client=client, field_list=field_list)
    # 5. 正式创建集合（表结构+索引一并生成）
    client.create_collection(collection_name=collection_name, schema=schema, index_params=index_params)
    client.load_collection(collection_name=collection_name)
    # 6. 创建成功，标记 created=True
    return {"type": type_name, "collection_name": collection_name, "created": True}

#接收一批主键 ID 字符串列表，自动转义特殊字符 + 拼接生成 Milvus filter 表达式 id in ["xxx","yyy"]，用于批量按主键查询数据库存量数据。
def _build_id_in_expr(ids: list[str]) -> str:
    #接收ID 字符串列表，转成 Milvus 查询可用的 id in (...) 条件表达式，用于按主键批量筛选数据
    #quoted = [f'"{item.replace("\\", "\\\\").replace("\"", "\\\"")}"' for item in ids]、
    #hyl修改
    # 先处理每个 item，再格式化
    quoted = []
    for item in ids:
        escaped = item.replace("\\", "\\\\").replace('"', '\\"')
        quoted.append(f'"{escaped}"')
    return f'id in [{",".join(quoted)}]'

#批量分批从 Milvus 查询传入的一批 id，取出库里已存在数据的 created_time，返回字典 {id: 创建时间}；用于后续入库时：旧数据保留原有创建时间、只更新更新时间。
def _load_existing_created_time(client: MilvusClient, collection_name: str, ids: list[str]) -> dict[str, str]:
    if not ids:
        return {}
    created_time_by_id: dict[str, str] = {}
    step = MilvusLimits.ID_IN_QUERY_CHUNK
    for i in range(0, len(ids), step):
        chunk = ids[i : i + step]
        start = i + 1
        end = min(i + len(chunk), len(ids))
        logger.info(
            "查询已有 created_time 开始：collection_name=%s,id_range=%s-%s/%s",
            collection_name,
            start,
            end,
            len(ids),
        )
        expr = _build_id_in_expr(chunk)
        rows = client.query(
            collection_name=collection_name,
            filter=expr,
            output_fields=["id", "meta_data"],
            limit=min(len(chunk), MilvusLimits.QUERY_MAX_LIMIT),
        )
        for row in rows:
            row_id = row.get("id")
            meta = row.get("meta_data") or {}
            if row_id and isinstance(meta, dict) and meta.get("created_time"):
                created_time_by_id[row_id] = meta["created_time"]
        done = min(i + len(chunk), len(ids))
        logger.info(
            "查询已有 created_time 进度：collection_name=%s,id_progress=%s/%s",
            collection_name,
            done,
            len(ids),
        )
    return created_time_by_id

#RAG 向量库最终入库主控函数
def upsert_entities_by_type(type_name: str, entities: list[dict[str, Any]]) -> dict[str, Any]:
    #读取集合配置
    conf = _get_collection_conf(type_name=type_name)
    collection_name = conf["collection_name"]
    dedup_by = conf.get("dedup_by", "id")
    if dedup_by != "id":
        raise ValueError(f"unsupported dedup_by: {dedup_by}")
    #自动保证集合存在
    ensure_result = ensure_collection_by_type(type_name=type_name)
    #批量查询库中已有数据的创建时间
    client = _new_client()
    ids = [item["id"] for item in entities if item.get("id")]
    created_time_by_id = _load_existing_created_time(
        client=client,
        collection_name=collection_name,
        ids=ids,
    )
    #统一修正 meta_data 里的时间（核心业务规则）
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for item in entities:
        item_id = item.get("id")
        meta = item.get("meta_data") or {}
        if item_id and item_id in created_time_by_id:
            meta["created_time"] = created_time_by_id[item_id]
        else:
            meta.setdefault("created_time", now)
        meta["updated_time"] = now
        item["meta_data"] = meta
    supports_upsert = hasattr(client, "upsert") and callable(getattr(client, "upsert"))
    #判断 Milvus 是否支持 upsert
    batch = MilvusLimits.UPSERT_BATCH_SIZE
    for j in range(0, len(entities), batch):
        chunk = entities[j : j + batch]
        start = j + 1
        end = min(j + len(chunk), len(entities))
        logger.info(
            "入库写入开始：collection_name=%s,entity_range=%s-%s/%s",
            collection_name,
            start,
            end,
            len(entities),
        )
        # 有则更新，无则插入
        if supports_upsert:
            client.upsert(collection_name=collection_name, data=chunk)
        else:
            client.insert(collection_name=collection_name, data=chunk)
        done = min(j + batch, len(entities))
        logger.info(
            "入库写入进度：collection_name=%s,entity_progress=%s/%s",
            collection_name,
            done,
            len(entities),
        )
    # 强制刷盘，将内存缓冲区的数据持久化到 Milvus（usert/insert 是异步的）
    client.flush(collection_name=collection_name)
    logger.info("刷盘完成：collection_name=%s", collection_name)
    # 返回入库汇总信息
    return {
        "type": type_name,
        "collection_name": collection_name,
        "count": len(entities),
        "supports_upsert": supports_upsert,
        "collection_created": ensure_result["created"],
    }


@tool("build_milvus_entities")
def build_milvus_entities_tool(
    records: list[dict[str, Any]],
    type_name: str,
    dense_vectors: list[list[float]],
    status: bool = False,
) -> list[dict[str, Any]]:
    """Build Milvus entities from records and vectors."""
    return build_milvus_entities(
        records=records,
        type_name=type_name,
        dense_vectors=dense_vectors,
        status=status,
    )


@tool("ensure_collection_by_type")
def ensure_collection_by_type_tool(type_name: str) -> dict[str, Any]:
    """Ensure Milvus collection exists for the given type."""
    return ensure_collection_by_type(type_name=type_name)


@tool("upsert_entities_by_type")
def upsert_entities_by_type_tool(type_name: str, entities: list[dict[str, Any]]) -> dict[str, Any]:
    """Upsert entities into Milvus collection by type."""
    return upsert_entities_by_type(type_name=type_name, entities=entities)



