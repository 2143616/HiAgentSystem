from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation


if __name__ == "__main__":
    my_milvus = Milvus_Collection_Opreation()

    collection_name = "Storage_TestDemand"
    field_lis = [{
            "name": "id",
            "isPrimary": True,
        },
        {
            "name": "vector",
            "isPrimary": False,
            "dim": 1024,
        },
        {
            "name": "status",
            "isPrimary": False,
        },
        {
            "name": "meta_data",
            "isPrimary": False,
    }]

    error, message = my_milvus.create_collection(collection_name, field_lis)
    print(message) if error else print(f"create collection {collection_name} success!")

    collection_name = "Storage_TestDemandList"
    field_lis = [{
            "name": "id",
            "isPrimary": True,
        },
        {
            "name": "vector",
            "isPrimary": False,
            "dim": 1024,
        },
        {
            "name": "status",
            "isPrimary": False,
        },
        {
            "name": "demand_id",
            "isPrimary": False,
        },
        {
            "name": "meta_data",
            "isPrimary": False,
    }]

    error, message = my_milvus.create_collection(collection_name, field_lis)
    print(message) if error else print(f"create collection {collection_name} success!")

    collection_name = "Storage_TestPoint"
    field_lis = [{
            "name": "id",
            "isPrimary": True,
        },
        {
            "name": "vector",
            "isPrimary": False,
            "dim": 1024,
        },
        {
            "name": "status",
            "isPrimary": False,
        },
        {
            "name": "demand_list_id",
            "isPrimary": False,
        },
        {
            "name": "meta_data",
            "isPrimary": False,
    }]

    error, message = my_milvus.create_collection(collection_name, field_lis)
    print(message) if error else print(f"create collection {collection_name} success!")

    collection_name = "TestExample"
    field_lis = [{
            "name": "id",
            "isPrimary": True,
        },
        {
            "name": "vector",
            "isPrimary": False,
            "dim": 1024,
        },
        {
            "name": "status",
            "isPrimary": False,
        },
        {
            "name": "demand_id",
            "isPrimary": False,
        },
        {
            "name": "demand_list_id",
            "isPrimary": False,
        },
        {
            "name": "test_point_id",
            "isPrimary": False,
        },
        {
            "name": "meta_data",
            "isPrimary": False,
    }]

    error, message = my_milvus.create_collection(collection_name, field_lis)
    print(message) if error else print(f"create collection {collection_name} success!")

    collection_name = "Storage_TestKnowlegde"
    field_lis = [{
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
            "name": "sparse",
            "isPrimary": False,
        },
        {
            "name": "status",
            "isPrimary": False,
        },
        {
            "name": "meta_data",
            "isPrimary": False,
    }]

    error, message = my_milvus.create_collection(collection_name, field_lis)
    print(message) if error else print(f"create collection {collection_name} success!")

    collection_name = "Storage_TestCase"
    field_lis = [{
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
            "name": "sparse",
            "isPrimary": False,
        },
        {
            "name": "status",
            "isPrimary": False,
        },
        {
            "name": "test_point_id",
            "isPrimary": False,
        },
        {
            "name": "meta_data",
            "isPrimary": False,
    }]

    error, message = my_milvus.create_collection(collection_name, field_lis)
    print(message) if error else print(f"create collection {collection_name} success!")

