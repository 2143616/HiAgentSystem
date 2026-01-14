import warnings

# 屏蔽 Protobuf 运行时版本告警
warnings.filterwarnings(
    "ignore",
    category=UserWarning,
    module="google.protobuf.runtime_version",
)
warnings.filterwarnings(
    "ignore",
    category=UserWarning,
    message=r"Protobuf gencode version .* older than the runtime version .*",
)

from .milvus_opreation import Milvus_Collection_Opreation


if __name__ == "__main__":
    my_milvus = Milvus_Collection_Opreation()

    # # 按照 Storage_TestDemand 的建表方式创建集合
    # collection_name = "BBW_TestDemand"
    # field_lis = [
    #     {
    #         "name": "id",
    #         "isPrimary": True,
    #         "dtype": "varchar",       # 明确类型（封装已按 VARCHAR 处理）
    #         "max_length": 64,          # uuid.hex 建议 32，这里给 64 便于兼容
    #     },
    #     {
    #         "name": "vector",
    #         "isPrimary": False,
    #         "dim": 1024,
    #     },
    #     {
    #         "name": "text",  # BM25 全文检索文本字段
    #         "isPrimary": False,
    #     },
    #     {
    #         "name": "sparse",
    #         "isPrimary": False,
    #     },
    #     {
    #         "name": "status",
    #         "isPrimary": False,
    #     },
    #     {
    #         "name": "demand_list_id",
    #         "isPrimary": False,
    #         "dtype": "varchar",       # 明确类型（封装已按 VARCHAR 处理）
    #         "max_length": 64,
    #     },
    #     {
    #         "name": "meta_data",
    #         "isPrimary": False,
    #     },
    # ]

    # error, message = my_milvus.create_collection(collection_name, field_lis)
    # print(message) if error else print(f"create collection {collection_name} success!")


    # # 按照 TestDemandListContent_bm25_test 的结构创建新表 Table_Test
    # collection_name = "Table_Test"
    # field_lis = [
    #     {
    #         "name": "id",
    #         "isPrimary": True,
    #     },
    #     {
    #         "name": "vector",
    #         "isPrimary": False,
    #         "dim": 1024,
    #     },
    #     {
    #         "name": "text",  # BM25 全文检索文本字段
    #         "isPrimary": False,
    #     },
    #     {
    #         "name": "sparse",
    #         "isPrimary": False,
    #     },
    #     {
    #         "name": "status",
    #         "isPrimary": False,
    #     },
    #     {
    #         "name": "demand_list_id",
    #         "isPrimary": False,
    #     },
    #     {
    #         "name": "meta_data",
    #         "isPrimary": False,
    #     },
    # ]

    # error, message = my_milvus.create_collection(collection_name, field_lis)
    # print(message) if error else print(f"create collection {collection_name} success!")


    # 按照 TestDemandListContent_bm25_test 的结构创建新表 Yc_Kb_Chat
    collection_name = "yc_guidebook"
    field_lis = [
        {
            "name": "id",
            "isPrimary": True,
        },
        {
            "name": "vector",
            "isPrimary": False,
            "dim": 1024,
        },
        {
            "name": "text",
            "isPrimary": False,
        },
        {
            "name": "meta_data",
            "isPrimary": False,
        },
    ]

    error, message = my_milvus.create_collection(collection_name, field_lis)
    print(message) if error else print(f"create collection {collection_name} success!")
