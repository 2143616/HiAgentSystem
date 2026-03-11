#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Milvus 简易交互式查看工具
支持：
1. 列出所有 DB -> 选择 DB
2. 列出所有 Collection -> 选择 Collection
3. 查看 Collection 结构
4. 查询数据（全表逐条 / 按 id / 退出）
"""

# 抑制 protobuf 版本提示类 UserWarning（必须在导入触发前设置）
import warnings as _early_warnings
_early_warnings.filterwarnings(
    "ignore",
    message=r"Protobuf gencode version .* is exactly one major version older than the runtime version",
    category=UserWarning,
    module=r"google\.protobuf\.runtime_version"
)

import sys
from pathlib import Path

from pymilvus import MilvusClient

# 将 TestAgent 根目录加入 sys.path，统一使用 import src.*
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# 读取配置文件中的 Milvus 连接信息
from src.generate.utils.config_loader import get_database_config  # pyright: ignore[reportMissingImports]
db_config = get_database_config()

# ---------- 1. 连接 ----------
db_url = db_config.get("url")
db_token = db_config.get("token")
if not db_url or not db_token:
    raise ValueError("配置缺失：请在 config.yml 的 Database 中配置 url 和 token")
client = MilvusClient(uri=f"http://{db_url}", token=db_token)

# ---------- 2. 选数据库 ----------
databases = client.list_databases()
print("所有数据库：", databases)

db_name = input("请输入要查询的数据库名称：").strip()
if db_name not in databases:
    print(f"数据库 {db_name} 不存在，即将退出。")
    exit(1)
client.use_database(db_name)

# ---------- 3. 选 Collection ----------
collections = client.list_collections()
print("所有集合：", collections)

clc_name = input("请输入要查询的集合名称：").strip()
if clc_name not in collections:
    print(f"集合 {clc_name} 不存在，即将退出。")
    exit(1)

# ---------- 4. 打印结构 ----------
res = client.describe_collection(collection_name=clc_name)
print("\n集合结构：")
print(res)

# 构造“非向量”字段列表
VECTOR_TYPES = {"FLOAT_VECTOR", "BINARY_VECTOR", "SPARSE_FLOAT_VECTOR"}
scalar_fields = [
    f["name"] for f in res["fields"]
    if f["type"].name not in VECTOR_TYPES
]
scalar_fields.append("meta_data")

# ---------- 5. 查询交互 ----------
while True:
    choice = input("\n是否需要查询数据？\n"
                   "0：查询该 collection 中所有数据（分页逐条打印）\n"
                   "1：按 id 查询\n"
                   "2：任意输出一条（取末条）\n"
                   "3：不查询（退出）\n"
                   "请输入 0/1/2/3：").strip()
    if choice == "3":
        print("已退出查询。")
        break
    elif choice == "0":
        # ---- 分页拉取并逐条打印 ----
        page_size = 1000
        offset = 0
        total = 0        
        print(f"\n开始逐条打印 collection [{clc_name}] 的所有数据...\n")
        while True:
            page = client.query(
                collection_name=clc_name,
                filter="",               # 空串表示查全部
                output_fields=scalar_fields,
                limit=page_size,
                offset=offset
            )
            if not page:
                break
            for row in page:
                print(row)
            count = len(page)
            total += count
            offset += count
        print(f"\n已全部打印完毕，共 {total} 条记录。\n")
        continue
    elif choice == "2":
        # ---- 任意输出一条（取末条） ----
        page_size = 1000
        offset = 0
        last_row = None
        while True:
            page = client.query(
                collection_name=clc_name,
                filter="",
                output_fields=scalar_fields,
                limit=page_size,
                offset=offset
            )
            if not page:
                break
            last_row = page[-1]
            count = len(page)
            if count < page_size:
                break
            offset += count
        if last_row is not None:
            print("任意一条记录（取末条）：")
            print(last_row)
        else:
            print("集合为空或无可查询数据。")
        continue
    elif choice == "1":
        # ---- 按 id 查询 ----
        target_id = input("请输入要查询的 id：").strip()
        results = client.query(
            collection_name=clc_name,
            filter=f'id == "{target_id}"',   # id 为 VARCHAR 需加引号
            output_fields=[f["name"] for f in res["fields"]]
        )
        if results:
            print("查询结果：")
            for row in results:
                print(row)
        else:
            print(f"未找到 id 为 '{target_id}' 的记录。")
        continue
    else:
        print("输入无效，请重新输入 0/1/2/3。")
        continue





