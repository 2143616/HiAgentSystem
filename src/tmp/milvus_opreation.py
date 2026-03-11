from pymilvus import MilvusClient, DataType


class Milvus_Collection_Opreation:
    def __init__(self):
        try:
            self.client = MilvusClient(
                uri="http://localhost:19530",
                token="root:Milvus"
            )
        except Exception as e:
            print(f"Failed to Init Milvus. Error: {str(e)}")
        try:
            self.client.create_database("TestAgent")
            self.client.use_database("TestAgent")
        except Exception as e:
            print(f"Failed to connect to database TestAgent. Error: {str(e)}")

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
                        self.schema.add_field(field_name=field["name"], datatype=DataType.INT64, is_primary=True, description="Primary key field")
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
                        return 1, f"Failed to add {field["name"]} field: {str(e)}"
                elif "status" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.BOOL, is_nullable=False)
                    except Exception as e:
                        return 1, f"Failed to add {field["name"]} field: {str(e)}"
                elif "meta" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.JSON)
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
                index_params=self.index_params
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







