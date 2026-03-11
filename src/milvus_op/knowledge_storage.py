#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgent  (/home/cv_team/miniforge3/envs/TestAgent)
Author  : 
Date    : 2025-11-18

修改内容：
通用知识更新逻辑，查找knowledge_id，如存在先删除全部再插入数据
测试点和测试用例更新逻辑（使用millvus upsert），查找id
支持集合不存在自动创建；
支持sparse向量，使用millvus bm25 function自动生成；
"""
import sys
import os
import shutil
import yaml
import urllib.request
import urllib.parse
import warnings
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Set
from pymilvus.exceptions import ConnectionNotExistException
# 添加当前目录到系统路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
# 设置当前目录
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 屏蔽 protobuf 版本告警
warnings.filterwarnings("ignore", category=UserWarning, module="google.protobuf.runtime_version")
# 导入日志配置
from log_set import LogManager
# 导入向量库操作模块
from milvus_opreation import Milvus_Collection_Opreation
from generate.document_processing.offline_pipeline import run_offline_pipeline
from generate.knowledge_base.general_knowledge.general_kb_processor import GeneralKnowledgeProcessor
from generate.knowledge_base.general_knowledge.general_kb_storage import GeneralKnowledgeStorage
from rag_service.rag_langchain import get_rag_core_instance

# def _silent_excepthook(exc_type, exc, tb):
#     return  # 静默全局未捕获异常输出

# sys.excepthook = _silent_excepthook


class Knowledge_Storage:
    GENERAL_COLLECTION = "TestKnowledge"
    TEST_POINT_COLLECTION = "TestPoint"
    TEST_CASE_COLLECTION = "TestCase"
    TEST_DEMAND_COLLECTION = "TestDemandListContent"
    VECTOR_DIM = 1024
    COLLECTION_FIELD_CONFIG = {
        "general_knowledge": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": VECTOR_DIM},
            {"name": "text", "isPrimary": False},
            # {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False},
        ],
        "testpoint": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": VECTOR_DIM},
            {"name": "text", "isPrimary": False},
            {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "demand_list_id", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False},
        ],
        "testcase": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": VECTOR_DIM},
            {"name": "text", "isPrimary": False},
            {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "test_point_id", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False},
        ],
        "demand_chunks": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": VECTOR_DIM},
            {"name": "text", "isPrimary": False},
            {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "demand_list_id", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False},
        ],
    }

    def __init__(self):
        # 加载日志模块
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("Knowledge Storage 模块初始化...")
        # 加载配置文件
        try:
            config_file = _PROJECT_ROOT / "config.yml"
            with open(config_file, 'r') as f:
                config = yaml.safe_load(f)
        except Exception as e:
            self.logger.error("配置文件加载失败...", exc_info=True)
        # 加载向量库操作模块
        self.opreator = Milvus_Collection_Opreation()
        self._rag_core = None
        try:
            self._ensure_default_collections()
        except Exception:
            self.logger.warning("默认集合校验失败，后续写入时将再次尝试创建", exc_info=True)

    def _ensure_default_collections(self) -> None:
        """
        初始化阶段确保核心集合存在。
        """
        collection_pairs = [
            (self.GENERAL_COLLECTION, "general_knowledge"),
            (self.TEST_POINT_COLLECTION, "testpoint"),
            (self.TEST_CASE_COLLECTION, "testcase"),
            (self.TEST_DEMAND_COLLECTION, "demand_chunks"),
        ]
        for collection_name, schema_key in collection_pairs:
            if not collection_name:
                continue
            try:
                self._ensure_collection_ready(collection_name, schema_key)
            except Exception:
                self.logger.error(f"集合 {collection_name} 初始化失败", exc_info=True)

    def _ensure_collection_ready(self, collection_name: str, schema_key: str) -> None:
        """
        如果集合不存在则按 schema_key 定义的字段配置自动创建。
        """
        if not collection_name:
            raise ValueError("collection_name 不能为空")
        field_config = self.COLLECTION_FIELD_CONFIG.get(schema_key)
        if not field_config:
            raise ValueError(f"未找到 {schema_key} 的字段配置")
        error_code, error_msg = self.opreator.ensure_collection(collection_name, field_config)
        if error_code != 0:
            raise RuntimeError(f"集合 {collection_name} 创建失败: {error_msg}")

    def _ensure_rag_core(self):
        if self._rag_core is None:
            self._rag_core = get_rag_core_instance()
        rag_core = self._rag_core

        def _refresh_milvus_ops():
            self.logger.info("Milvus 连接不可用，尝试重新初始化 milvus_ops")
            try:
                rag_core.milvus_ops = rag_core._create_milvus_ops()
            except Exception:
                self.logger.error("Milvus 连接重建失败", exc_info=True)
                raise

        milvus_ops = getattr(rag_core, "milvus_ops", None)
        client = getattr(milvus_ops, "client", None) if milvus_ops else None
        if client is None:
            _refresh_milvus_ops()
        else:
            try:
                # 轻量操作检测连接是否仍然可用
                client.list_collections(limit=1)
            except ConnectionNotExistException:
                _refresh_milvus_ops()
            except Exception as e:
                if "ConnectFirst" in str(e):
                    _refresh_milvus_ops()
                else:
                    raise

        if not getattr(rag_core, "embeddings", None):
            rag_core._setup_embeddings()
        return rag_core

    @staticmethod
    def _escape_filter_value(value: str) -> str:
        """
        Escape special characters in a filter value to safely construct a Milvus expression.
        """
        return value.replace("\\", "\\\\").replace('"', '\\"')

    def _cleanup_general_knowledge_by_id(self, knowledge_id: str, collection_name: Optional[str] = None) -> None:
        """
        删除指定 knowledge_id 的通用知识记录，避免重复条目叠加。
        """
        if not knowledge_id:
            return
        collection_name = collection_name or self.GENERAL_COLLECTION
        try:
            rag_core = self._ensure_rag_core()
            filter_expr = f'meta_data["knowledge_id"] == "{self._escape_filter_value(knowledge_id)}"'
            # =======调试日志=======
            self.logger.info(f"清理旧通用知识({collection_name}): {filter_expr}")
            result = rag_core.milvus_ops.client.delete(collection_name=collection_name, filter=filter_expr)
            delete_count = None
            if isinstance(result, dict):
                delete_count = result.get("delete_count") or result.get("row_count")
            else:
                delete_count = getattr(result, "delete_count", None) or getattr(result, "row_count", None)
            if delete_count:
                self.logger.info(f"已删除 {delete_count} 条旧知识({knowledge_id})")
            else:
                self.logger.info(f"未发现旧知识记录({knowledge_id})")
        except Exception as e:
            self.logger.warning("清理旧通用知识失败，将继续写入新记录", exc_info=True)

    def _encode_sparse_vector(self, rag_core, text: str) -> Dict[int, float]:
        """
        稀疏向量交由 Milvus BM25 Function 自动生成，这里仅返回空字典。
        """
        return {}


    def general_file_storage(
        self,
        knowledge_id,
        file_path,
        knowledge_type,
        _knowledge_name=None,
        status=False,
        collection_name: Optional[str] = None
    ):
        # 参数校验：
        # 1) ID 必须有值，不自动生成
        if not isinstance(knowledge_id, str) or not knowledge_id.strip():
            raise ValueError("knowledge_id 不能为空")
        
        # 2) file_path 必须存在
        if not isinstance(file_path, str) or not os.path.exists(file_path):
            raise ValueError("file_path 不存在或类型错误")

        # 3) knowledge_type 只能是指定集合
        #allowed_types = {"行业", "企业", "测试领域"}
        allowed_types = {"industry", "enterprise", "testing_field"}
        if knowledge_type not in allowed_types:
            raise ValueError("knowledge_type 仅支持: industry/enterprise/testing_field")

        self.logger.info("general_file_storage 参数校验通过，继续后续处理...")

        # 根据 knowledge_type 保存到指定临时目录
        #type_to_dir = {"行业": "industry", "企业": "enterprise", "测试领域": "testing_field"}
        base_dir = "/data1/public/test_cloud_knowledge_files/tmp_documents/general"
        #target_dir = os.path.join(base_dir, type_to_dir[knowledge_type])
        target_dir = os.path.join(base_dir, knowledge_type)
        os.makedirs(target_dir, exist_ok=True)
        src_path = os.path.abspath(file_path)
        saved_path = os.path.join(target_dir, os.path.basename(src_path))
        if os.path.abspath(src_path) != os.path.abspath(saved_path):
            shutil.copy2(src_path, saved_path)
            self.logger.info(f"文件已保存到: {saved_path}")
        else:
            self.logger.info("源文件已在目标目录，无需复制")

        collection_name = collection_name or self.GENERAL_COLLECTION
        # 删除老数据，再从保存路径读取并存入对应集合
        try:
            self._ensure_collection_ready(collection_name, "general_knowledge")
            self._cleanup_general_knowledge_by_id(knowledge_id, collection_name=collection_name)

            processor = GeneralKnowledgeProcessor(
                chunk_size=200,
                chunk_overlap=20,
                enable_title_enhance=True
            )
            documents = processor.load_single_document(saved_path)
            if not documents:
                raise RuntimeError("未生成任何通用知识文档块")

            storage = GeneralKnowledgeStorage(collection_name=collection_name)
            storage.store_documents(documents)
            self.logger.info("通用知识文档入库完成")
            return True
        except Exception:
            self.logger.error("通用知识文档入库失败...", exc_info=True)
            raise

    def test_demand_list_storage(self, file_path, status: bool = True):
        # 后台任务：保存文件到指定目录并触发离线三步流水线
        try:
            if not file_path:
                raise ValueError("file_path 不能为空")

            # 1) 保存到特定临时目录（支持本地路径或URL）
            save_dir = "/data1/public/test_cloud_knowledge_files/tmp_documents/requirements"
            os.makedirs(save_dir, exist_ok=True)

            def _is_url(path: str) -> bool:
                return isinstance(path, str) and path.lower().startswith(("http://", "https://"))

            if _is_url(file_path):
                parsed = urllib.parse.urlparse(file_path)
                filename = os.path.basename(parsed.path) or "uploaded_file"
                saved_path = os.path.join(save_dir, filename)
                self.logger.info(f"开始下载: {file_path} -> {saved_path}")
                urllib.request.urlretrieve(file_path, saved_path)
                self.logger.info(f"下载完成: {saved_path}")
            else:
                src_path = os.path.abspath(file_path)
                if not os.path.exists(src_path):
                    raise FileNotFoundError(f"文件不存在: {src_path}")
                saved_path = os.path.join(save_dir, os.path.basename(src_path))
                if os.path.abspath(src_path) != os.path.abspath(saved_path):
                    shutil.copy2(src_path, saved_path)
                    self.logger.info(f"文件已保存到: {saved_path}")
                else:
                    self.logger.info("源文件已在目标目录，无需复制")

            # 2) 调用离线流水线三步
           
            from document_processing.offline_pipeline import run_offline_pipeline # type: ignore[reportMissingImports]

            run_offline_pipeline(saved_path, os.path.basename(saved_path), status)
            self.logger.info("需求条目入库后台任务完成")
            return True

        except Exception as e:
            self.logger.error("需求条目入库后台任务失败...", exc_info=True)
            return False

    def test_point_storage(
        self,
        test_point_id,
        test_point_name,
        demand_list_id,
        demand_list_name_path,
        status=False,
        collection_name: Optional[str] = None
    ):   
        try:
            # 入参ID必须有值：test_point_id / demand_list_id
            if not isinstance(test_point_id, str) or not test_point_id.strip():
                raise ValueError("test_point_id 不能为空")
            if not isinstance(demand_list_id, str) or not demand_list_id.strip():
                demand_list_id = ""

            collection_name = collection_name or self.TEST_POINT_COLLECTION
            self._ensure_collection_ready(collection_name, "testpoint")
            rag_core = self._ensure_rag_core()
            self.logger.info(
                "准备写入测试点: id=%s, name=%s, demand_list_id=%s, path=%s, collection=%s",
                test_point_id,
                test_point_name,
                demand_list_id,
                demand_list_name_path,
                collection_name,
            )
            text_content = f"测试点: {test_point_name}\n测试点路径: {demand_list_name_path}"
            vector = rag_core.embeddings.embed_query(text_content)
            # sparse_milvus = self._encode_sparse_vector(rag_core, text_content)

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            entity = {
                "id": test_point_id,
                "text": text_content,
                "vector": vector,
                "status": status,
                "demand_list_id": demand_list_id,
                "meta_data": {
                    "test_point_id_param": test_point_id, 
                    "point_name": test_point_name,
                    "demand_list_id_param": demand_list_id,
                    "demand_list_title": demand_list_name_path,
                    "created_time": now_str,
                    "updated_time": now_str,
                    "source_type": "test_point"
                }
            }
            # 若已接入 BM25 Function，会在服务端自动生成 sparse，可选地保留本地编码结果
            # if sparse_milvus:
            #     entity["sparse"] = sparse_milvus

            # 插入到目标集合
            error_code, error_msg = self.opreator.create_entity(collection_name, [entity])
            if error_code != 0:
                raise Exception(f"测试点入库失败: {error_msg}")

            self.logger.info(
                "测试点存储成功: id=%s, name=%s, collection=%s, vector_dim=%s",
                test_point_id,
                test_point_name,
                collection_name,
                len(vector) if hasattr(vector, "__len__") else "unknown",
            )
            return True

        except Exception as e:
            self.logger.error("测试点存储失败...", exc_info=True)
            return False

    def test_case_storage(
        self,
        test_case_id,
        test_case_name,
        test_point_id,
        test_point_name,
        test_case_type,
        case_step,
        status=False,
        collection_name: Optional[str] = None
    ):
        try:
            # 入参ID必须有值：test_case_id
            if not isinstance(test_case_id, str) or not test_case_id.strip():
                raise ValueError("test_case_id 不能为空")
            # test_point_id 允许为空
            if not isinstance(test_point_id, str) or not test_point_id.strip():
                test_point_id = ""

            # 2) 初始化 embedding
            collection_name = collection_name or self.TEST_CASE_COLLECTION
            self._ensure_collection_ready(collection_name, "testcase")
            rag_core = self._ensure_rag_core()

            # 3) 构造文本并向量化
            text_content = " | ".join([
                f"用例名称: {test_case_name}",
                f"用例类型: {test_case_type}",
                f"步骤: {case_step}",
                f"所属测试点: {test_point_name}",
            ])
            vector = rag_core.embeddings.embed_query(text_content)
            sparse_milvus = self._encode_sparse_vector(rag_core, text_content)

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            entity = {
                "id": test_case_id,
                "text": text_content,
                "vector": vector,
                "status": status,
                "test_point_id": test_point_id,
                "meta_data": {
                    "case_name": test_case_name,
                    "test_point_id_param": test_point_id,
                    "case_type": test_case_type,
                    "case_step": case_step,
                    "point_name": test_point_name,
                    "created_time": now_str,
                    "updated_time": now_str,
                    "source_type": "testcase"
                }
            }
            # if sparse_milvus:
            #     entity["sparse"] = sparse_milvus

            error_code, error_msg = self.opreator.create_entity(collection_name, [entity])
            if error_code != 0:
                raise Exception(f"测试用例入库失败: {error_msg}")

            self.logger.info(f"测试用例存储成功: {test_case_name} -> {collection_name}")
            return True

        except Exception:
            self.logger.error("测试用例存储失败...", exc_info=True)
            return False




if __name__ == '__main__':
    storage = Knowledge_Storage()

    '''临时文件路径
    /data1/public/test_cloud_knowledge_files
    └── tmp_documents
        ├── general 通用知识
        │   ├── enterprise 企业
        │   ├── industry 行业
        │   └── testing_field 测试领域
        └── requirements 需求文档
    '''


    # ============================ 0. 测试参数设置 ==========================================
    # ------------------------------------------------------------------------------------
    #test_id = uuid.uuid4().hex
    test_id = "00001118"
    # demand_id = "123456"
    print(f"test_id: {test_id}")

    
    # ============================ 1. general_file_storage 测试 ============================
    # ------------------------------------------------------------------------------------
    ## 1) 首次插入（created_time=updated_time）
    storage.general_file_storage(
        test_id,
        "/home/cv_team/public/TestAgentDev/RAG_workspace_public_copy/data/raw/documents/general_knowledge/票据业务培训教材.doc",
        "industry",
        _knowledge_name="票据业务培训教材.doc",
        collection_name=storage.GENERAL_COLLECTION
    )  # save to ['Storage_TestKnowledge']

    ## 2) 同一ID再次插入（仅更新 updated_time，created_time 不变）
    storage.general_file_storage(
        test_id,
        "/home/cv_team/public/TestAgentDev/RAG_workspace_public_copy/data/raw/documents/general_knowledge/外汇概念.doc",
        "industry",
        _knowledge_name="外汇概念.doc",
        collection_name=storage.GENERAL_COLLECTION
    )  # save to ['Storage_TestKnowledge']

    ## 3) 查询验证（看是否插入成功 以及 created_time 是否不变、updated_time 是否变更）
    try:
        op = Milvus_Collection_Opreation()
        _ = op.wait_for_query_ready(
            collection_name=storage.GENERAL_COLLECTION,
            filter=f'id=="{test_id}"',
            timeout_s=20,
            interval_s=2,
            output_fields=["id"]
        )
        res = op.client.query(
            collection_name=storage.GENERAL_COLLECTION,
            filter=f'id=="{test_id}"',
            output_fields=["id", "status", "meta_data"],
            limit=1
        )
        print("query result:", res)
        if res:
            md = res[0].get("meta_data", {}) or {}
            print(f"created_time={md.get('created_time')}, updated_time={md.get('updated_time')}")
    except Exception as e:
        print("query failed:", e)
    # ------------------------------------------------------------------------------------


    # # ============================ 2. test_demand_list_storage 测试 ============================
    # # ------------------------------------------------------------------------------------
    # docx_path = "/home/cv_team/public/TestAgentDev/RAG_workspace_public_copy/data/raw/documents/requirements/数据管理平台需求规格说明书V0.20250717.docx"
    # storage.test_demand_list_storage(docx_path)  # 首次写入
    # storage.test_demand_list_storage(docx_path)  # 二次写入（按 source 判重，仅更新 updated_time）

    # # 计算去重所用的 source（与 offline_pipeline 一致）并查询验证
    # try:
    #     docx_name = os.path.basename(docx_path)
    #     stem = os.path.splitext(docx_name)[0]
    #     source_path = f"./data/processed/required/chunks/demand_chunks_{stem}.json"
    #     source_path_alt = source_path[2:] if source_path.startswith("./") else source_path
    #     op = Milvus_Collection_Opreation()
    #     _ = op.wait_for_query_ready(
    #         collection_name=storage.TEST_DEMAND_COLLECTION,
    #         filter=f'(meta_data["source"] == "{source_path}") or (meta_data["source"] == "{source_path_alt}")',
    #         timeout_s=20,
    #         interval_s=2,
    #         output_fields=["id"]
    #     )
    #     res = op.client.query(
    #         collection_name=storage.TEST_DEMAND_COLLECTION,
    #         filter=f'(meta_data["source"] == "{source_path}") or (meta_data["source"] == "{source_path_alt}")',
    #         output_fields=["id", "status", "meta_data"],
    #         limit=1
    #     )
    #     print("demand query:", res)
    #     if res:
    #         md = res[0].get("meta_data", {}) or {}
    #         print(f"created_time={md.get('created_time')}, updated_time={md.get('updated_time')} (source={md.get('source')})")
    # except Exception as e:
    #     print("demand query failed:", e)
    # # ------------------------------------------------------------------------------------


    # # ============================ 3. test_point_storage 测试 ============================
    # # ------------------------------------------------------------------------------------
    # storage.test_point_storage(test_id, "测试点11111", uuid.uuid4().hex, "功能点1", collection_name=storage.TEST_POINT_COLLECTION)  # save to ['Storage_TestPoint']
    # storage.test_point_storage(test_id, "测试点22222", uuid.uuid4().hex, "功能点2", storage.TEST_POINT_COLLECTION)  # save to ['Storage_TestPoint']
    # # 按主键 id 查询验证（created_time 不变、updated_time 变更）
    # try:
    #     op = Milvus_Collection_Opreation()
    #     _ = op.wait_for_query_ready(
    #         collection_name=storage.TEST_POINT_COLLECTION,
    #         filter=f'id=="{test_id}"',
    #         timeout_s=20,
    #         interval_s=2,
    #         output_fields=["id"]
    #     )
    #     res = op.client.query(
    #         collection_name=storage.TEST_POINT_COLLECTION,
    #         filter=f'id=="{test_id}"',
    #         output_fields=["id", "status", "meta_data"],
    #         limit=1
    #     )
    #     print("test_point query:", res)
    #     if res:
    #         md = res[0].get("meta_data", {}) or {}
    #         print(f"created_time={md.get('created_time')}, updated_time={md.get('updated_time')}")
    # except Exception as e:
    #     print("test_point query failed:", e)
    # # ------------------------------------------------------------------------------------


    # # ============================ 4. test_case_storage 测试 ============================
    # # ------------------------------------------------------------------------------------    
    # storage.test_case_storage(test_id, "测试用例11111", "", "所属测试点111", "用例类型11111", "用例步骤11111", collection_name=storage.TEST_CASE_COLLECTION)  # save to ['Storage_TestCase']
    # storage.test_case_storage(test_id, "测试用例22222", "", "所属测试点222", "用例类型22222", "用例步骤22222", storage.TEST_CASE_COLLECTION)  # save to ['Storage_TestCase']
    # # 按主键 id 查询验证（created_time 不变、updated_time 变更）
    # try:
    #     op = Milvus_Collection_Opreation()
    #     _ = op.wait_for_query_ready(
    #         collection_name=storage.TEST_CASE_COLLECTION,
    #         filter=f'id=="{test_id}"',
    #         timeout_s=20,
    #         interval_s=2,
    #         output_fields=["id"]
    #     )
    #     res = op.client.query(
    #         collection_name=storage.TEST_CASE_COLLECTION,
    #         filter=f'id=="{test_id}"',
    #         output_fields=["id", "status", "meta_data"],
    #         limit=1
    #     )
    #     print("test_case query:", res)
    #     if res:
    #         md = res[0].get("meta_data", {}) or {}
    #         print(f"created_time={md.get('created_time')}, updated_time={md.get('updated_time')}")
    # except Exception as e:
    #     print("test_case query failed:", e)
    # # ------------------------------------------------------------------------------------






