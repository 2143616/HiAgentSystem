"""
Project : create_connection
Env     : conda env hiagent
Author  : huangyilong
Date    : 2026-05-29
"""
import warnings
warnings.filterwarnings("ignore")
from pymilvus import connections, FieldSchema, CollectionSchema, DataType, Collection, utility
import random

# 1. 连接 Milvus
connections.connect(host="127.0.0.1", port=19530)

# 集合名称
coll_name = "demo_with_meta"

# 2. 先删除旧集合（避免冲突）
if utility.has_collection(coll_name):
    utility.drop_collection(coll_name)
    print("旧集合已删除")

# 3. 定义所有字段（包含 meta_data）
# 主键
id_field = FieldSchema(
    name="id",
    dtype=DataType.INT64,
    is_primary=True,
    auto_id=False
)
# 向量字段
vec_field = FieldSchema(
    name="vector",
    dtype=DataType.FLOAT_VECTOR,
    dim=128
)
# 主动定义 meta_data 字符串字段
meta_field = FieldSchema(
    name="meta_data",
    dtype=DataType.VARCHAR,
    max_length=1024  # 根据需求调整长度
)

# 4. 组装结构并创建集合
schema = CollectionSchema(
    fields=[id_field, vec_field, meta_field],
    description="包含meta_data字段的测试集合"
)
coll = Collection(coll_name, schema)

# 5. 创建向量索引
index_params = {
    "metric_type": "L2",
    "index_type": "IVF_FLAT",
    "params": {"nlist": 128}
}
coll.create_index("vector", index_params)

# 6. 加载集合
coll.load()
print("集合创建完成，已包含 meta_data 字段")

# 7. 插入数据（三个字段一一对应）
ids = [1, 2, 3]
vectors = [[random.random() for _ in range(128)] for _ in range(3)]
meta_list = ["元数据1", "元数据2", "元数据3"]

coll.insert([ids, vectors, meta_list])
print("数据插入成功")

# 8. 检索 + 返回 meta_data 字段
search_vec = [random.random() for _ in range(128)]
res = coll.search(
    data=[search_vec],
    anns_field="vector",
    param={"metric_type": "L2", "params": {"nprobe": 10}},
    limit=2,
    output_fields=["meta_data"]  # 读取 meta_data
)

# 打印结果
for hits in res:
    for hit in hits:
        print(f"ID: {hit.id}, 距离: {hit.distance}, meta_data: {hit.entity.get('meta_data')}")

# 9. 标量查询 meta_data
query_res = coll.query(
    expr="id >= 1",
    output_fields=["id", "meta_data"]
)
print("\n标量查询结果：", query_res)