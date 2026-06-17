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

from pymilvus import MilvusClient
from pathlib import Path
import yaml

# ---------- 1. 连接 ----------
config_path = Path(__file__).resolve().parents[2] / "config.yml"
with config_path.open("r", encoding="utf-8") as f:
    config = yaml.safe_load(f)
database_config = config["Database"]
uri = database_config["url"]
if not uri.startswith(("http://", "https://")):
    uri = f"http://{uri}"
token = database_config["token"]


def _make_client(db: str) -> MilvusClient:
    """创建指定数据库的 MilvusClient（pymilvus 2.x 通过构造参数指定 db_name）"""
    return MilvusClient(uri=uri, token=token, db_name=db)


# 先用 default 库连接以获取数据库列表
client = _make_client("default")

# ---------- 2. 选数据库 ----------
databases = client.list_databases()
print("所有数据库：", databases)

db_name = input("请输入要查询的数据库名称：").strip()
if db_name not in databases:
    print(f"数据库 {db_name} 不存在，即将退出。")
    exit(1)
client = _make_client(db_name)

# ---------- 3. 选 Collection ----------
collections = client.list_collections()
print("所有集合：", collections)

clc_name = input("请输入要查询的集合名称：").strip()
if clc_name not in collections:
    print(f"集合 {clc_name} 不存在，即将退出。")
    exit(1)

def _refresh_collection_state(name: str):
    res_local = client.describe_collection(collection_name=name)
    print("\n集合结构：")
    print(res_local)
    vector_types = {"FLOAT_VECTOR", "BINARY_VECTOR", "SPARSE_FLOAT_VECTOR"}
    scalar_local = [f["name"] for f in res_local["fields"] if f["type"].name not in vector_types]
    scalar_local.append("meta_data")
    return res_local, scalar_local


# ---------- 4. 打印结构 ----------
res, scalar_fields = _refresh_collection_state(clc_name)

# ---------- 5. 查询交互 ----------
while True:
    choice = input("\n是否需要查询数据？\n"
                   "0：查询该 collection 中所有数据（分页逐条打印）\n"
                   "1：按 id 查询\n"
                   "2：按 demand_list_id 查询\n"
                   "3：任意输出一条（取末条）\n"
                   "4：自定义过滤条件查询\n"
                   "5：不查询（退出）\n"
                   "6：查询其他集合（返回选择集合）\n"
                   "7：选择其他库（返回选择数据库）\n"
                   "8：只查当前 collection 数据条数\n"
                   "请输入 0/1/2/3/4/5/6/7/8：").strip()
    if choice == "5":
        print("已退出查询。")
        break
    elif choice == "6":
        collections = client.list_collections()
        print("所有集合：", collections)
        while True:
            clc_name_new = input("请输入要查询的集合名称：").strip()
            if clc_name_new in collections:
                clc_name = clc_name_new
                res, scalar_fields = _refresh_collection_state(clc_name)
                break
            print(f"集合 {clc_name_new} 不存在，请重新输入。")
        continue
    elif choice == "7":
        databases = client.list_databases()
        print("所有数据库：", databases)
        while True:
            db_name_new = input("请输入要查询的数据库名称：").strip()
            if db_name_new in databases:
                db_name = db_name_new
                client = _make_client(db_name)
                break
            print(f"数据库 {db_name_new} 不存在，请重新输入。")
        collections = client.list_collections()
        print("所有集合：", collections)
        while True:
            clc_name_new = input("请输入要查询的集合名称：").strip()
            if clc_name_new in collections:
                clc_name = clc_name_new
                res, scalar_fields = _refresh_collection_state(clc_name)
                break
            print(f"集合 {clc_name_new} 不存在，请重新输入。")
        continue
    elif choice == "4":
        # ---- 自定义过滤条件查询 ----
        print('示例1：meta_data["name_path"] == "/功能需求说明/数据申请/数据申请列表"')
        print('示例2: meta_data["created_time"] > "2026-02-25 00:00:00"')
        custom_filter = input("请输入 Milvus 过滤表达式：").strip()
        if not custom_filter:
            print("过滤表达式为空，请重新输入。")
            continue
        try:
            limit_str = input("请输入返回条数（默认 20）：").strip()
            limit = int(limit_str) if limit_str else 20
            if limit <= 0:
                print("返回条数必须大于 0。")
                continue
        except ValueError:
            print("返回条数格式错误，请输入整数。")
            continue

        try:
            results = client.query(
                collection_name=clc_name,
                filter=custom_filter,
                output_fields=scalar_fields,
                limit=limit
            )
        except Exception as e:
            print(f"查询失败，请检查过滤表达式是否正确：{e}")
            continue

        if results:
            print(f"查询结果（共 {len(results)} 条）：")
            for row in results:
                print(row)
        else:
            print("未查询到符合条件的数据。")
        continue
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
        # ---- 按 demand_list_id 查询 ----
        target_demand_list_id = input("请输入要查询的 demand_list_id：").strip()
        try:
            results = client.query(
                collection_name=clc_name,
                filter=f'demand_list_id == "{target_demand_list_id}"',
                output_fields=scalar_fields
            )
        except Exception as e:
            print(f"查询失败：{e}")
            continue
        if results:
            print("查询结果：")
            for row in results:
                print(row)
        else:
            print(f"未找到 demand_list_id 为 '{target_demand_list_id}' 的记录。")
        continue
    elif choice == "3":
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
        target_id = int(input("请输入要查询的 id：").strip())
        results = client.query(
            collection_name=clc_name,
            #filter=f'id == "{target_id}"',  # id 为 VARCHAR 需加引号
            filter=f'id == {target_id}',  # id 为 VARCHAR 需加引号
            # output_fields=[f["name"] for f in res["fields"]] #query 不允许直接返回稀疏向量字段
            output_fields=scalar_fields
        )
        if results:
            print("查询结果：")
            for row in results:
                print(row)
        else:
            print(f"未找到 id 为 '{target_id}' 的记录。")
        continue
    elif choice == "8":
        stats = client.get_collection_stats(collection_name=clc_name)
        print(int(stats.get("row_count", 0)))
        continue
    else:
        print("输入无效，请重新输入 0/1/2/3/4/5/6/7/8。")
        continue





