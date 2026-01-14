#!/usr/bin/env python3
"""
从 Milvus 集合拉取 text 字段，生成 NL2SQL 相似度测试数据文件。

默认连接信息与集合可通过环境变量覆盖：
    MILVUS_URI, MILVUS_TOKEN, MILVUS_DB, MILVUS_COLLECTION, MILVUS_TEXT_FIELD

执行示例
python generate_nl2sql_testEmbedData.py --collection TestNL2SQL_1217 --limit 0 --output test_embed_data_nl2sql_TestNL2SQL_1217.json
按表类型过滤示例（基础信息表/汇总表）：
python generate_nl2sql_testEmbedData.py --table-type 基础信息表
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Iterable, List, Optional

from pymilvus import MilvusClient


DEFAULT_URI = os.getenv("MILVUS_URI", "http://192.168.0.87:29530")
DEFAULT_TOKEN = os.getenv("MILVUS_TOKEN", "root:nlpteam666.")
DEFAULT_DB = os.getenv("MILVUS_DB", "TestAgent")
DEFAULT_COLLECTION = os.getenv("MILVUS_COLLECTION", "TestNL2SQL_1217")
DEFAULT_TEXT_FIELD = os.getenv("MILVUS_TEXT_FIELD", "text")
DEFAULT_META_FIELD = os.getenv("MILVUS_META_FIELD", "meta_data")
DEFAULT_BATCH_SIZE = 500
DEFAULT_LIMIT = 0  # 0 表示不限制条数


def _validate_fields(client: MilvusClient, collection: str, text_field: str, meta_field: Optional[str]) -> None:
    """确认集合中存在目标字段。"""
    desc = client.describe_collection(collection_name=collection)
    field_names = {f["name"] for f in desc["fields"]}
    if text_field not in field_names:
        raise ValueError(f"集合 {collection} 不存在字段 {text_field}，实际字段: {sorted(field_names)}")
    if meta_field and meta_field not in field_names:
        raise ValueError(f"集合 {collection} 不存在字段 {meta_field}，实际字段: {sorted(field_names)}")


def pull_texts_from_milvus(
    uri: str,
    token: str,
    collection: str,
    text_field: str,
    meta_field: str,
    table_types: Optional[List[str]] = None,
    database: Optional[str] = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    limit: int = DEFAULT_LIMIT,
) -> List[str]:
    """分页查询集合的 text 字段，返回文本列表。limit=0 表示无限制。"""
    client = MilvusClient(uri=uri, token=token)
    if database:
        client.use_database(database)

    _validate_fields(client, collection, text_field, meta_field if table_types else None)

    filter_expr = ""
    if table_types:
        vals = [v for v in table_types if v]
        if vals:
            quoted = ", ".join([json.dumps(v, ensure_ascii=False) for v in vals])
            filter_expr = f'{meta_field}["table_type"] in [{quoted}]'

    texts: List[str] = []
    offset = 0
    while True:
        page = client.query(
            collection_name=collection,
            filter=filter_expr,
            output_fields=[text_field],
            limit=batch_size,
            offset=offset,
        )
        if not page:
            break

        for row in page:
            value = row.get(text_field)
            if value is not None:
                texts.append(str(value))
                if limit > 0 and len(texts) >= limit:
                    return texts

        offset += len(page)
        if len(page) < batch_size:
            break

    return texts


def _build_answer_records(texts: Iterable[str]) -> list[dict]:
    """根据拉取到的文本构造测试数据对象。"""
    ground_truths = [t for t in texts if t]

    def _attach_ground_truth(base: dict) -> dict:
        merged = dict(base)
        for idx, text in enumerate(ground_truths, start=1):
            merged[f"ground_truth{idx}"] = text
        return merged

    answer1 = (
        "生成项目“项目1205”有效缺陷数、总缺陷数及缺陷有效率的分析；"
        "有效缺陷数=总缺陷数-无效状态的缺陷数，"
        "缺陷有效率=有效的缺陷数/缺陷总数*100%。"
    )

    answer2 = {
        "查询主题": "项目1205的有效缺陷数、总缺陷数及缺陷有效率的分析",
        "实体": ["项目1205"],
        "指标": ["有效缺陷数", "总缺陷数", "缺陷有效率"],
        "时间": "",
        "计算公式": [
            "有效缺陷数 = 总缺陷数 - 无效状态的缺陷数",
            "缺陷有效率 = 有效缺陷数/总缺陷数*100%",
        ],
    }

    records: list[dict] = []
    records.append(_attach_ground_truth({"answer": answer1}))
    records.append(_attach_ground_truth({"answer": json.dumps(answer2, ensure_ascii=False)}))
    return records


def write_json(records: list[dict], output_path: str) -> None:
    """将结果写入指定 JSON 文件。"""
    dir_path = os.path.dirname(output_path)
    if dir_path:
        os.makedirs(dir_path, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=4)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="从 Milvus 生成 NL2SQL 相似度测试数据")
    parser.add_argument("--uri", default=DEFAULT_URI, help="Milvus 服务 URI")
    parser.add_argument("--token", default=DEFAULT_TOKEN, help="Milvus 认证 token")
    parser.add_argument("--database", default=DEFAULT_DB, help="Milvus 数据库名称，可空")
    parser.add_argument("--collection", default=DEFAULT_COLLECTION, help="集合名称")
    parser.add_argument("--text-field", default=DEFAULT_TEXT_FIELD, help="文本字段名")
    parser.add_argument("--meta-field", default=DEFAULT_META_FIELD, help="表类型所在 JSON 字段名，默认 meta_data")
    parser.add_argument(
        "--table-type",
        action="append",
        help="按 meta_data.table_type 过滤，可多次指定，如 --table-type 基础信息表 --table-type 汇总表",
    )
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="查询分页大小")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="最多拉取的文本条数，0 表示不限制")
    parser.add_argument(
        "--output",
        default=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "test_embed_data_nl2sql.json")),
        help="输出 JSON 文件路径",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    texts = pull_texts_from_milvus(
        uri=args.uri,
        token=args.token,
        collection=args.collection,
        text_field=args.text_field,
        meta_field=args.meta_field,
        table_types=args.table_type,
        database=args.database,
        batch_size=args.batch_size,
        limit=args.limit,
    )
    if not texts:
        raise RuntimeError("未从 Milvus 拉取到任何文本，请检查集合数据或连接配置")

    records = _build_answer_records(texts)
    write_json(records, args.output)
    print(f"已写入 {len(records)} 条记录，ground_truth 条目数: {len(texts)}")
    print(f"输出文件: {args.output}")


if __name__ == "__main__":
    main()