from pymilvus import MilvusClient, DataType
from pymilvus import AnnSearchRequest, RRFRanker
from pymilvus import Function, FunctionType

from datetime import datetime
from typing import List, Optional, Tuple

from src.generate.utils.config_loader import get_database_config  # pyright: ignore[reportMissingImports]
db_config = get_database_config()
from src.log_set import LogManager

class Milvus_Collection_Opreation:
    def __init__(self):
        # 日志器
        self.logger = LogManager.get_logger(self.__class__.__name__)
        try:
            # 配置关键信息
            self.logger.info(
                f"Init MilvusClient with url=http://{db_config.get('url')} db={db_config.get('db_name')}"
            )
            self.client = MilvusClient(
                uri = f"http://{db_config['url']}",
                token =f"{db_config['token']}"
            )
            self.logger.info("MilvusClient 初始化成功")
        except Exception as e:
            self.logger.error(f"Failed to Init Milvus. Error: {str(e)}")
        # 数据库准备：如不存在则创建，再 use_database
        try:
            db_name = db_config.get('db_name')
            if db_name:
                try:
                    dbs = self.client.list_databases()
                    if db_name not in dbs:
                        self.client.create_database(db_name)
                        self.logger.info(f"创建数据库成功: {db_name}")
                except Exception as e:
                    self.logger.warning(f"检查/创建数据库异常: {e}")
                try:
                    self.client.use_database(db_name)
                    self.logger.info(f"使用数据库: {db_name}")
                except Exception as e:
                    self.logger.error(f"Failed to connect to database {db_name}. Error: {str(e)}")
        except Exception as e:
            self.logger.error(f"数据库初始化流程失败: {e}")
        # 能力探测
        try:
            self._support_upsert = hasattr(self.client, "upsert") and callable(getattr(self.client, "upsert"))
            self.logger.info(f"supports_upsert={self._support_upsert}")
        except Exception:
            self._support_upsert = False

    def create_schema(self, field_lis):
        try: 
            self.schema = MilvusClient.create_schema(
                auto_id=False,
                enable_dynamic_field=True,
            )
        except Exception as e:
            return 1, f"Failed to create schema: {str(e)}"
        
        has_text_field = False
        has_sparse_field = False
        
        for field in field_lis:
            try:
                if field["isPrimary"]:
                    try:
                        max_len = field.get("max_length", 128)
                        self.schema.add_field(
                            field_name=field["name"],
                            datatype=DataType.VARCHAR,
                            max_length=max_len,
                            is_primary=True,
                            auto_id=False,
                            description="Primary key field"
                        )
                    except Exception as e:
                        return 1, f"Failed to add primary field {field['name']}: {str(e)}"
                elif "vector" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.FLOAT_VECTOR, dim=field["dim"], description="Vector field")
                    except Exception as e:
                        return 1, f"Failed to add vector field: {str(e)}"
                elif "id" in field["name"] and "vector" not in field["name"]:
                    try:
                        max_len = field.get("max_length", 128)
                        self.schema.add_field(field_name=field["name"], datatype=DataType.VARCHAR, max_length=max_len, is_nullable=False)
                    except Exception as e:
                        return 1, f"Failed to add {field['name']} field: {str(e)}"
                elif "status" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.BOOL, is_nullable=True)
                    except Exception as e:
                        return 1, f"Failed to add {field['name']} field: {str(e)}"
                elif field.get("name") == "table_type":
                    try:
                        max_len = field.get("max_length", 256)
                        self.schema.add_field(field_name="table_type", datatype=DataType.VARCHAR, max_length=max_len, is_nullable=True)
                    except Exception as e:
                        return 1, f"Failed to add table_type field: {str(e)}"
                elif "text" in field["name"]:
                    try:
                        self.schema.add_field(
                            field_name=field["name"],
                            datatype=DataType.VARCHAR,
                            max_length=65535,
                            is_nullable=False,
                            enable_analyzer=True,
                            analyzer_params={"type": "chinese"}
                        )
                        has_text_field = True
                    except Exception as e:
                        return 1, f"Failed to add text field: {str(e)}"
                elif "metadata" in field["name"] or "meta_data" in field["name"]:
                    try:
                        self.schema.add_field(field_name=field["name"], datatype=DataType.JSON, is_nullable=True)
                    except Exception as e:
                        return 1, f"Failed to add meta_data field: {str(e)}"
                elif "sparse" in field["name"]:
                    try:
                        self.schema.add_field(field_name="sparse", datatype=DataType.SPARSE_FLOAT_VECTOR, is_nullable=True)
                        has_sparse_field = True
                    except Exception as e:
                        return 1, f"Failed to add sparse field: {str(e)}"
            except KeyError as e:
                return 1, f"Missing required key in field: {str(e)}"

        if has_text_field and has_sparse_field:
            try:
                bm25_function = Function(
                    name="bm25",
                    function_type=FunctionType.BM25,
                    input_field_names=["text"],
                    output_field_names="sparse"
                )
                self.schema.add_function(bm25_function)
                self.logger.info("BM25 Function added to schema")
            except Exception as e:
                return 1, f"Failed to add BM25 function: {str(e)}"

        self.logger.debug("Create Schema configured successfully")
        return 0, None

    def create_index(self, field_lis):
        self.index_params = self.client.prepare_index_params()
        has_text_field = any("text" in field.get("name", "") for field in field_lis)
        has_sparse_field = any("sparse" in field.get("name", "") for field in field_lis)
        use_bm25_function = has_text_field and has_sparse_field

        for field in field_lis:
            try:
                if field["isPrimary"]:
                    try:
                        self.index_params.add_index(field_name=field["name"], index_type="AUTOINDEX") 
                    except Exception as e:
                        return 1, f"Failed to add index to primary field {field['name']}: {str(e)}"
                elif "vector" in field["name"]:
                    try:
                        self.index_params.add_index(field_name=field["name"], index_type="AUTOINDEX", metric_type="COSINE")
                    except Exception as e:
                        return 1, f"Failed to add index to vector field: {str(e)}"
                elif field.get("name") == "table_type":
                    try:
                        self.index_params.add_index(field_name="table_type", index_type="AUTOINDEX")
                    except Exception as e:
                        return 1, f"Failed to add index to table_type field: {str(e)}"
                elif "text" in field["name"]:
                    try:
                        self.index_params.add_index(field_name=field["name"], index_type="INVERTED")
                    except Exception as e:
                        return 1, f"Failed to add inverted index to text field {field['name']}: {str(e)}"
                elif "sparse" in field["name"]:
                    try:
                        metric_type = "BM25" if use_bm25_function else "IP"
                        self.index_params.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type=metric_type)
                    except Exception as e:
                        return 1, f"Failed to add index to sparse field: {str(e)}"
            except KeyError as e:
                return 1, f"Missing required key in field: {str(e)}"
        self.logger.debug("Create Index configured successfully")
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
        self.logger.info("Create Schema Success.")
        if index_error:
            return 1, index_message
        self.logger.info("Create Index Success.")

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
        self.logger.info(f"Create Collection Success: {collection_name}")
        return 0, None

    def create_entity(self, collection_name, data, dedup_by: str = "id", partition_name: Optional[str] = None):
        """
        插入或按指定规则去重更新（保留 created_time，仅更新 updated_time）。
        - dedup_by="id": 按主键判重
        - dedup_by="source": 按 meta_data.source 判重（若命中，将旧 id 赋回本次实体以完成 upsert）
        说明：若客户端不支持 upsert，且命中重复，则返回错误，不做 delete。
        """
        if not collection_name:
            return 1, f"Missing Params collection_name."
        if not data:
            return 1, f"Missing Params Data."

        # 统一为列表
        entities = data if isinstance(data, list) else [data]

        # 探测 upsert 能力
        support_upsert = hasattr(self.client, "upsert") and callable(getattr(self.client, "upsert"))
        self.logger.debug(f"create_entity start: collection={collection_name}, dedup_by={dedup_by}, support_upsert={support_upsert}")

        to_insert = []
        to_upsert = []
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        for entity in entities:
            if not isinstance(entity, dict):
                continue
            meta = entity.get("meta_data") or {}
            if not isinstance(meta, dict):
                meta = {}
            meta["updated_time"] = now_str

            # 判重路径
            try:
                if dedup_by == "source":
                    src = (meta.get("source") or "").strip()
                    exists = []
                    if src:
                        try:
                            exists = self.client.query(
                                collection_name=collection_name,
                                filter=f'meta_data["source"] == "{src}"',
                                output_fields=["id", "meta_data"],
                                limit=1
                            )
                        except Exception:
                            exists = []
                    if exists:
                        old = exists[0]
                        old_meta = old.get("meta_data", {}) or {}
                        old_created = old_meta.get("created_time")
                        if old_created:
                            meta["created_time"] = old_created
                        # 确保以旧主键进行 upsert
                        entity["id"] = old.get("id") or entity.get("id")
                        entity["meta_data"] = meta
                        if support_upsert:
                            to_upsert.append(entity)
                        else:
                            return 1, "Upsert not supported by MilvusClient; duplicate by source detected."
                    else:
                        # 新记录
                        meta.setdefault("created_time", now_str)
                        entity["meta_data"] = meta
                        to_insert.append(entity)
                else:
                    # 默认按 id 判重
                    pk = (entity.get("id") or "").strip()
                    exists = []
                    if pk:
                        try:
                            exists = self.client.query(
                                collection_name=collection_name,
                                filter=f'id=="{pk}"',
                                output_fields=["id", "meta_data"],
                                limit=1
                            )
                        except Exception:
                            exists = []
                    if exists:
                        old_meta = exists[0].get("meta_data", {}) or {}
                        old_created = old_meta.get("created_time")
                        if old_created:
                            meta["created_time"] = old_created
                        entity["meta_data"] = meta
                        if support_upsert:
                            to_upsert.append(entity)
                        else:
                            return 1, "Upsert not supported by MilvusClient; duplicate id detected."
                    else:
                        meta.setdefault("created_time", now_str)
                        entity["meta_data"] = meta
                        to_insert.append(entity)
            except Exception as e:
                return 1, f"Dedup/Prepare failed: {str(e)}"

        # 执行插入/更新
        try:
            if to_insert:
                self.logger.debug(f"insert count={len(to_insert)}")
            if to_insert:
                insert_kwargs = dict(collection_name=collection_name, data=to_insert)
                if partition_name:
                    insert_kwargs["partition_name"] = partition_name
                self.client.insert(**insert_kwargs)
            if to_upsert:
                # 仅当客户端支持时才调用
                self.logger.debug(f"upsert count={len(to_upsert)}")
                upsert_kwargs = dict(collection_name=collection_name, data=to_upsert)
                if partition_name:
                    upsert_kwargs["partition_name"] = partition_name
                self.client.upsert(**upsert_kwargs)
        except Exception as e:
            return 1, f"Insert/Upsert failed: {str(e)}"
        return 0, None

    def supports_upsert(self) -> bool:
        """便捷方法：探测当前 MilvusClient 是否支持 upsert。"""
        return getattr(self, "_support_upsert", False)

    def health_check(self) -> dict:
        """简单健康检查与信息汇总，不抛异常，返回字典结果。"""
        info = {
            "status": "unknown",
            "db_name": db_config.get("db_name"),
            "supports_upsert": self.supports_upsert(),
        }
        try:
            # 版本信息（若支持）
            version = None
            get_ver = getattr(self.client, "get_server_version", None)
            if callable(get_ver):
                try:
                    version = get_ver()
                except Exception:
                    version = None
            info["server_version"] = version

            # 轻量操作验证连通性
            try:
                dbs = self.client.list_databases()
                info["databases"] = dbs
            except Exception:
                info["databases"] = None

            try:
                cols = self.client.list_collections(limit=1) if hasattr(self.client, "list_collections") else []
                info["collections_sample"] = cols
            except Exception:
                info["collections_sample"] = None

            info["status"] = "ok"
        except Exception as e:
            self.logger.error(f"health_check failed: {e}")
            info["status"] = "error"
            info["error"] = str(e)
        return info

    def close(self) -> None:
        """显式关闭底层客户端连接（若支持）。"""
        try:
            client = getattr(self, 'client', None)
            if client is not None:
                close_fn = getattr(client, 'close', None)
                if callable(close_fn):
                    close_fn()
                    self.logger.info("MilvusClient closed")
        except Exception as e:
            self.logger.warning(f"close() failed: {e}")

    # ------------------------- 便捷/健壮性工具 -------------------------
    def drop_if_exists(self, collection_name: str) -> bool:
        try:
            if not collection_name:
                return False
            if self.client.has_collection(collection_name):
                self.logger.info(f"删除集合: {collection_name}")
                self.client.drop_collection(collection_name)
                return True
            return False
        except Exception as e:
            self.logger.error(f"drop_if_exists failed: {e}")
            return False

    def ensure_collection(self, collection_name: str, field_lis: list) -> Tuple[int, Optional[str]]:
        try:
            if self.client.has_collection(collection_name):
                self.logger.info(f"集合已存在: {collection_name}")
                return 0, None
        except Exception as e:
            self.logger.warning(f"has_collection 调用失败，尝试继续: {e}")
        return self.create_collection(collection_name, field_lis)

    def wait_for_query_ready(
        self,
        collection_name: str,
        filter: str,
        timeout_s: int = 20,
        interval_s: int = 2,
        output_fields: Optional[List[str]] = None,
    ) -> list:
        """
        轮询查询直到可查或超时；返回查询结果（可能为空）。
        """
        import time
        deadline = time.time() + max(1, timeout_s)
        last_err = None
        while time.time() < deadline:
            try:
                res = self.client.query(
                    collection_name=collection_name,
                    filter=filter or "",
                    output_fields=output_fields or [],
                    limit=1,
                )
                if res:
                    return res
            except Exception as e:
                last_err = e
                # 针对常见 1100 / RPC 错误做轻量重试
                msg = str(e)
                if "code=1100" not in msg and "RPC error" not in msg:
                    self.logger.debug(f"wait_for_query_ready non-retry error: {e}")
                    break
            time.sleep(max(0.1, interval_s))
        if last_err:
            self.logger.warning(f"wait_for_query_ready timeout or error: {last_err}")
        return []

    # 内部：带有限退避的重试执行
    def _retry_call(self, fn, max_tries: int = 3, base_sleep: float = 0.5):
        import time
        tries = 0
        while True:
            try:
                return fn()
            except Exception as e:
                msg = str(e)
                retryable = ("code=1100" in msg) or ("RPC error" in msg)
                if not retryable or tries >= max_tries - 1:
                    raise
                sleep_s = base_sleep * (2 ** tries)
                self.logger.warning(f"retryable error, retry after {sleep_s}s: {e}")
                time.sleep(sleep_s)
                tries += 1

    def search_sparse(self, collection_name, sparse_queries, limit=10, output_fields=None, search_params=None, filter_expr: Optional[str] = None, partition_names: Optional[List[str]] = None):
        if not collection_name:
            return 1, f"Missing Params collection_name.", None
        if not sparse_queries:
            return 1, f"Missing Params sparse_queries.", None
        try:
            params = search_params or {"params": {"drop_ratio_search": 0.6}}
            kwargs = dict(
                collection_name=collection_name,
                data=sparse_queries,
                anns_field="sparse",
                limit=limit,
                params=params,
                output_fields=output_fields or []
            )
            if filter_expr:
                kwargs["filter"] = filter_expr
            if partition_names:
                kwargs["partition_names"] = partition_names
            results = self.client.search(**kwargs)
            return 0, None, results
        except Exception as e:
            return 1, f"Sparse search failed with error: {str(e)}", None

    def search_hybrid(self, collection_name, dense_vectors=None, sparse_queries=None, weights=(0.5, 0.5), limit=10, output_fields=None, dense_field="vector", dense_params=None, sparse_params=None, filter_expr: Optional[str] = None, partition_names: Optional[List[str]] = None):
        if not collection_name:
            return 1, f"Missing Params collection_name.", None
        if not dense_vectors and not sparse_queries:
            return 1, f"Provide at least one of dense_vectors or sparse_queries.", None
        try:
            reqs = []
            if dense_vectors:
                d_params = dense_params or {"metric_type": "COSINE"}
                reqs.append(
                    AnnSearchRequest(
                        data=dense_vectors,
                        anns_field=dense_field,
                        param=d_params,
                        limit=limit,
                    )
                )
            if sparse_queries:
                s_params = sparse_params or {"params": {"drop_ratio_search": 0.6}}
                # 官方接口期望 data 为 list[dict[int,float]]
                reqs.append(
                    AnnSearchRequest(
                        data=sparse_queries,
                        anns_field="sparse",
                        param=s_params.get("params", s_params),
                        limit=limit,
                    )
                )
            ranker = RRFRanker()
            hs_kwargs = dict(
                collection_name=collection_name,
                reqs=reqs,
                ranker=ranker,
                limit=limit,
                output_fields=output_fields or [],
            )
            if filter_expr:
                hs_kwargs["filter"] = filter_expr
            if partition_names:
                hs_kwargs["partition_names"] = partition_names
            try:
                results = self.client.hybrid_search(**hs_kwargs)
            except TypeError:
                hs_kwargs.pop("filter", None)
                results = self.client.hybrid_search(**hs_kwargs)
            return 0, None, results
        except Exception as e:
            return 1, f"Hybrid search failed with error: {str(e)}", None

    def query_by_id(self, collection_name: str, pk_id: str) -> bool:
        """
        按主键(id)查询一条记录
        :param collection_name: 表名
        :param pk_id: 主键值（字符串）
        :return: 查到返回 True，并把非向量字段打印出来；否则返回 False
        """
        try:
            # 注意：id 在 schema 里是 VARCHAR，查询时要加引号
            expr = f'id=="{pk_id}"'
            self.logger.debug(f"query_by_id: collection={collection_name}, id={pk_id}")
            res = self.client.query(
                collection_name=collection_name,
                filter=expr,
                output_fields=["id", "text", "status", "meta_data"]  # 按需列出非向量字段
            )
            if res:
                self.logger.info(f"查到记录: {res[0]}")
                return True
            else:
                self.logger.info("未找到相应数据")
                return False
        except Exception as e:
            self.logger.error(f"查询失败: {str(e)}")
            return False



