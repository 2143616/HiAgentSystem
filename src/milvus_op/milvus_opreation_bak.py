from pymilvus import MilvusClient, DataType
from src.generate.utils.config_loader import get_database_config


class Milvus_Collection_Opreation:
    def __init__(self):
        db_config = get_database_config() or {}
        url = str(db_config.get("url", "")).strip()
        token = str(db_config.get("token", "")).strip()
        db_name = str(db_config.get("db_name", "")).strip()
        if not url or not token or not db_name:
            raise ValueError("config.yml 中 Database.url/token/db_name 不能为空")
        uri = url if url.startswith(("http://", "https://")) else f"http://{url}"
        try:
            self.client = MilvusClient(
                uri=uri,
                token=token
                # url="http://localhost:19530"
            )
        except Exception as e:
            print(f"Failed to Init Milvus. Error: {str(e)}")
        try:
            self.client.use_database(db_name)
        except Exception as e:
            print(f"Failed to connect to database {db_name}. Error: {str(e)}")

    def create_schema(self, field_lis):
        try: 
            self.schema = MilvusClient.create_schema(
                auto_id=False,
                enable_dynamic_field=True,
            )
        except Exception as e:
            return 1, f"Failed to create schema: {str(e)}"
        
        for field in field_lis:
            try:
                if field["isPrimary"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.INT64, is_primary=True, auto_id=True, description="Primary key field")
                    except Exception as e:
                        return 1, f"Failed to add primary field {field['name']}: {str(e)}"
                elif "vector" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.FLOAT_VECTOR, dim=field["dim"], description="Vector field")
                    except Exception as e:
                        return 1, f"Failed to add vector field: {str(e)}"
                elif "id" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.INT64, is_nullable=False)
                    except Exception as e:
                        return 1, f"Failed to add {field['name']} field: {str(e)}"
                elif "status" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.BOOL, is_nullable=True)
                    except Exception as e:
                        return 1, f"Failed to add {field['name']} field: {str(e)}"
                elif "text" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.VARCHAR, max_length=65535, is_nullable=False)
                    except Exception as e:
                        return 1, f"Failed to add text field: {str(e)}"
                elif "metadata" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.JSON, is_nullable=True)
                    except Exception as e:
                        return 1, f"Failed to add meta_data field: {str(e)}"
            except KeyError as e:
                return 1, f"Missing required key in field: {str(e)}"

        return 0, None

    def create_index(self, field_lis):
        self.index_params = self.client.prepare_index_params()
        for field in field_lis:
            try:
                if field["isPrimary"]:
                    try:
                        self.index_params.add_index(field_name=field["name"], index_type="AUTOINDEX") 
                    except Exception as e:
                        return 1, f"Failed to add index to primary field {field['name']}: {str(e)}"
                elif field["name"] == "vector":
                    try:
                        self.index_params.add_index(field_name="vector", index_type="AUTOINDEX", metric_type="COSINE")
                    except Exception as e:
                        return 1, f"Failed to add index to vector field: {str(e)}"
            except KeyError as e:
                return 1, f"Missing required key in field: {str(e)}"
        return 0, None

    def create_collection(self, collection_name, field_lis):
        if not collection_name:
            return 1, f"Missing Params collection_name."
        if not field_lis:
            return 1, f"Missing Params field_lis."

        schema_error, schema_message = self.create_schema(field_lis)
        index_error, index_message = self.create_index(field_lis)
        if schema_error:
            return 1, schema_message
        print("Create Schema Success.")
        if index_error:
            return 1, index_message
        print("Create Index Success.")

        try:
            self.client.create_collection(
                collection_name = collection_name,
                schema=self.schema,
                index_params=self.index_params,
                # 启用动态字段以支持metadata（替代已弃用的metadata_field参数）
                enable_dynamic_field=True
            )
        except Exception as e:
            return 1, f"Create Collection failed with error: {str(e)}"
        return 0, None

    def create_entity(self, collection_name, data):
        if not collection_name:
            return 1, f"Missing Params collection_name."
        if not data:
            return 1, f"Missing Params Data."
        try:
            res = self.client.insert(
                collection_name=collection_name,
                data=data
            )
        except Exception as e:
            return 1, f"Create Collection failed with error: {str(e)}"
        return 0, None
