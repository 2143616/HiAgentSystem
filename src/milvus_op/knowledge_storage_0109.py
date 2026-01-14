#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgent
Author  : 
Date    : 2025-09-18
"""
import sys
import os
import shutil
import yaml
import urllib.request
import urllib.parse
import warnings
import uuid
import time
from datetime import datetime
from pathlib import Path
# 仅保留“项目根目录”到 PYTHONPATH 的设置
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
# 设置当前目录
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 屏蔽 protobuf 版本告警
warnings.filterwarnings("ignore", category=UserWarning, module="google.protobuf.runtime_version")
# 导入日志配置
from src.log_set import LogManager
# 导入向量库操作模块（统一使用 src. 前缀）
from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation

# def _silent_excepthook(exc_type, exc, tb):
#     return  # 静默全局未捕获异常输出

# sys.excepthook = _silent_excepthook


class Knowledge_Storage:
    def __init__(self):
        # 加载日志模块
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("Knowledge Storage 模块初始化...")
        # 加载配置文件
        try:
            config_file = os.path.join(str(_PROJECT_ROOT), "config.yml")
            with open(config_file, 'r') as f:
                config = yaml.safe_load(f)
        except Exception as e:
            self.logger.error("配置文件加载失败...", exc_info=True)
            config = {}
        # 读取本地根目录（用于文件落地）：Database.local_file_dir
        self.local_base_dir = os.path.abspath(
            (config.get("Database", {}) or {}).get("local_file_dir", "").strip() or ""
        )
        if not self.local_base_dir:
            raise ValueError("config.yml 中 Database.local_file_dir 不能为空")
        # 读取文件服务器URL（远程下载用）
        try:
            self.file_server_url = str(((config.get("FILE_SERVER", {}) or {}).get("url", "")).rstrip("/"))
        except Exception:
            self.file_server_url = ""
        # 延迟初始化向量库操作模块，避免无关场景产生额外连接
        self.opreator = None

    def general_file_storage(self, knowledge_id, file_path, knowledge_type, _knowledge_name=None, status=False):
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

        # 根据配置保存到指定临时目录（支持本地路径或远程下载）
        base_dir = os.path.join(self.local_base_dir, "general")
        target_dir = os.path.join(base_dir, knowledge_type)
        os.makedirs(target_dir, exist_ok=True)
        is_abs_local = isinstance(file_path, str) and os.path.isabs(file_path) and os.path.exists(file_path)
        if is_abs_local:
            src_path = os.path.abspath(file_path)
            saved_path = os.path.join(target_dir, os.path.basename(src_path))
            if os.path.abspath(src_path) != os.path.abspath(saved_path):
                shutil.copy2(src_path, saved_path)
                self.logger.info(f"文件已保存到: {saved_path}")
            else:
                self.logger.info("源文件已在目标目录，无需复制")
        else:
            # 远程路径：将 file_path 视为远程相对路径，通过 FILE_SERVER.url 下载
            local_name = os.path.basename(str(file_path))
            saved_path = os.path.join(target_dir, local_name)
            if not self.file_server_url:
                raise ValueError("未配置 FILE_SERVER.url，且未提供本地绝对路径文件")
            remote_url = f"{self.file_server_url}/{str(file_path).lstrip('/')}"
            try:
                self.logger.info(f"开始下载远程文件: {remote_url} -> {saved_path}")
                urllib.request.urlretrieve(remote_url, saved_path)
                self.logger.info(f"下载完成: {saved_path}")
            except Exception as e:
                raise RuntimeError(f"远程文件下载失败: {remote_url}. 错误: {e}")

        # 从保存路径读取并存入 TestKnowledge
        self.logger.info(f"saved_path is: {saved_path}")
        try:
            from src.generate.knowledge_base.general_knowledge.general_kb_processor import GeneralKnowledgeProcessor
            from src.generate.knowledge_base.general_knowledge.general_kb_storage import GeneralKnowledgeStorage

            processor = GeneralKnowledgeProcessor(
                chunk_size=200,
                chunk_overlap=20,
                enable_title_enhance=True
            )
            self.logger.info(f"saved_path is 222: {saved_path}")
            documents = processor.load_single_document(saved_path)

            storage = GeneralKnowledgeStorage(collection_name="TestKnowledge")
            _ret = storage.store_documents(documents)
            if not (isinstance(_ret, dict) and _ret.get("status") == "success"):
                raise RuntimeError(_ret.get("error") if isinstance(_ret, dict) else "通用知识文档入库失败")
            self.logger.info("通用知识文档入库完成")
        except Exception:
            self.logger.error("通用知识文档入库失败...", exc_info=True)
            raise

    def test_demand_list_storage(self, file_path, status: bool = True):        
        # 后台任务：保存文件到指定目录并触发离线三步流水线
        try:
            if not file_path:
                raise ValueError("file_path 不能为空")

            # 1) 保存到特定临时目录（支持本地路径或URL）
            save_dir = os.path.join(self.local_base_dir, "requirements")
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

            # 2) 调用离线流水线三步（统一使用 src. 前缀）
            from src.generate.document_processing.offline_pipeline import run_offline_pipeline
            run_offline_pipeline(saved_path, os.path.basename(saved_path))
            self.logger.info("需求条目入库后台任务完成")
            return True

        except Exception as e:
            self.logger.error("需求条目入库后台任务失败...", exc_info=True)
            return False

    def test_point_storage(self, test_point_id, test_point_name, demand_list_id, demand_list_name_path, status=False):   
        try:
            # 入参ID必须有值：test_point_id / demand_list_id
            if not isinstance(test_point_id, str) or not test_point_id.strip():
                raise ValueError("test_point_id 不能为空")
            if not isinstance(demand_list_id, str) or not demand_list_id.strip():
                demand_list_id = ""

            # 使用 RAGCoreService 的 embedding 能力（使用 rag_service 版本）
            from src.rag_service.rag_langchain import get_rag_core_instance
            rag_core = get_rag_core_instance()
            # 确保已初始化 embedding
            if getattr(rag_core, 'embeddings', None) is None:
                rag_core._setup_embeddings()

            # 构造用于向量化的文本
            text_content = f"测试点名称: {test_point_name}\n需求列表: {demand_list_name_path}"

            # 生成稠密向量
            vector = rag_core.embeddings.embed_query(text_content)

            # 生成稀疏向量（可选）
            sparse_milvus = {}
            if hasattr(rag_core.embeddings, 'encode_with_sparse'):
                try:
                    enc = rag_core.embeddings.encode_with_sparse([text_content])
                    sv = enc.get('sparse_vecs', [{}])[0] or {}
                    if isinstance(sv, dict):
                        if 'indices' in sv and 'values' in sv:
                            idx = sv.get('indices') or []
                            val = sv.get('values') or []
                            if isinstance(idx, list) and isinstance(val, list) and len(idx) == len(val):
                                tmp_sparse = {}
                                for k, v in zip(idx, val):
                                    try:
                                        tmp_sparse[int(k)] = float(v)
                                    except Exception:
                                        continue
                                sparse_milvus = tmp_sparse
                        else:
                            try:
                                sparse_milvus = {int(k): float(v) for k, v in sv.items()}
                            except Exception:
                                sparse_milvus = {}
                except Exception:
                    sparse_milvus = {}

            # 组装实体（Storage_TestPoint schema: id, vector, text, sparse, status, demand_list_id, meta_data）
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            entity = {
                "id": test_point_id,
                "text": text_content,
                "vector": vector,
                "status": status,
                "demand_list_id": demand_list_id,
                "meta_data": {
                    "test_point_id_param": test_point_id,
                    "test_point_name": test_point_name,
                    "demand_list_id_param": demand_list_id,
                    "demand_list_name_path": demand_list_name_path,
                    "created_time": now_str,
                    "updated_time": now_str,
                    "source_type": "test_point"
                }
            }
            entity["sparse"] = sparse_milvus or {}

            # 插入到 Storage_TestPoint
            if self.opreator is None:
                from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation
                self.opreator = Milvus_Collection_Opreation()
            error_code, error_msg = self.opreator.create_entity("TestPoint", [entity])
            if error_code != 0:
                raise Exception(f"测试点入库失败: {error_msg}")

            self.logger.info(f"测试点存储成功: {test_point_name} -> TestPoint")
            return True

        except Exception as e:
            self.logger.error("测试点存储失败...", exc_info=True)
            return False

    def test_case_storage(self, test_case_id, test_case_name, test_point_id, test_point_name, test_case_type, case_step, status=False):
        try:
            # 入参ID必须有值：test_case_id
            if not isinstance(test_case_id, str) or not test_case_id.strip():
                raise ValueError("test_case_id 不能为空")
            # test_point_id 允许为空
            if not isinstance(test_point_id, str) or not test_point_id.strip():
                test_point_id = ""

            # 2) 初始化 embedding（使用 RAGCoreService，使用 rag_service 版本）
            from src.rag_service.rag_langchain import get_rag_core_instance
            rag_core = get_rag_core_instance()
            if getattr(rag_core, 'embeddings', None) is None:
                rag_core._setup_embeddings()

            # 3) 构造文本并向量化
            text_content = " | ".join([
                f"用例名称: {test_case_name}",
                f"用例类型: {test_case_type}",
                f"步骤: {case_step}",
                f"所属测试点: {test_point_name}",
            ])
            vector = rag_core.embeddings.embed_query(text_content)

            # 4) 稀疏向量（若支持）
            sparse_milvus = {}
            if hasattr(rag_core.embeddings, 'encode_with_sparse'):
                try:
                    enc = rag_core.embeddings.encode_with_sparse([text_content])
                    sv = enc.get('sparse_vecs', [{}])[0] or {}
                    if isinstance(sv, dict):
                        if 'indices' in sv and 'values' in sv:
                            idx = sv.get('indices') or []
                            val = sv.get('values') or []
                            if isinstance(idx, list) and isinstance(val, list) and len(idx) == len(val):
                                tmp_sparse = {}
                                for k, v in zip(idx, val):
                                    try:
                                        tmp_sparse[int(k)] = float(v)
                                    except Exception:
                                        continue
                                sparse_milvus = tmp_sparse
                        else:
                            try:
                                sparse_milvus = {int(k): float(v) for k, v in sv.items()}
                            except Exception:
                                sparse_milvus = {}
                except Exception:
                    sparse_milvus = {}

            # 5) 组装实体并写入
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
            entity["sparse"] = sparse_milvus or {}

            if self.opreator is None:
                from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation
                self.opreator = Milvus_Collection_Opreation()
            error_code, error_msg = self.opreator.create_entity("TestCase", [entity])
            if error_code != 0:
                raise Exception(f"测试用例入库失败: {error_msg}")

            self.logger.info(f"测试用例存储成功: {test_case_name} -> TestCase")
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
    test_id = "000103"
    # demand_id = "123456"
    print(f"test_id: {test_id}")

    
    # ============================ 1. general_file_storage 测试 ============================
    # ------------------------------------------------------------------------------------
    # ## 1) 首次插入（created_time=updated_time）
    # storage.general_file_storage(test_id, "/home/cv_team/public/TestAgentDev/RAG_workspace_public_copy/data/raw/documents/general_knowledge/票据业务培训教材.doc", "industry", _knowledge_name="票据业务培训教材.doc")  # save to ['Storage_TestKnowledge']

    # ## 2) 同一ID再次插入（仅更新 updated_time，created_time 不变）
    # storage.general_file_storage(test_id, "/home/cv_team/public/TestAgentDev/RAG_workspace_public_copy/data/raw/documents/general_knowledge/外汇概念.doc", "industry", _knowledge_name="外汇概念.doc")  # save to ['Storage_TestKnowledge']

    # ## 3) 查询验证（看是否插入成功 以及 created_time 是否不变、updated_time 是否变更）
    # try:
    #     op = Milvus_Collection_Opreation()
    #     _ = op.wait_for_query_ready(
    #         collection_name="Storage_TestKnowledge",
    #         filter=f'id=="{test_id}"',
    #         timeout_s=20,
    #         interval_s=2,
    #         output_fields=["id"]
    #     )
    #     res = op.client.query(
    #         collection_name="Storage_TestKnowledge",
    #         filter=f'id=="{test_id}"',
    #         output_fields=["id", "status", "meta_data"],
    #         limit=1
    #     )
    #     print("query result:", res)
    #     if res:
    #         md = res[0].get("meta_data", {}) or {}
    #         print(f"created_time={md.get('created_time')}, updated_time={md.get('updated_time')}")
    # except Exception as e:
    #     print("query failed:", e)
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
    #         collection_name="Storage_TestDemand",
    #         filter=f'(meta_data["source"] == "{source_path}") or (meta_data["source"] == "{source_path_alt}")',
    #         timeout_s=20,
    #         interval_s=2,
    #         output_fields=["id"]
    #     )
    #     res = op.client.query(
    #         collection_name="Storage_TestDemand",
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
    # storage.test_point_storage(test_id, "测试点11111", uuid.uuid4().hex, "功能点1")  # save to ['Storage_TestPoint']
    # storage.test_point_storage(test_id, "测试点11111", uuid.uuid4().hex, "功能点1")  # save to ['Storage_TestPoint']
    # # 按主键 id 查询验证（created_time 不变、updated_time 变更）
    # try:
    #     op = Milvus_Collection_Opreation()
    #     _ = op.wait_for_query_ready(
    #         collection_name="Storage_TestPoint",
    #         filter=f'id=="{test_id}"',
    #         timeout_s=20,
    #         interval_s=2,
    #         output_fields=["id"]
    #     )
    #     res = op.client.query(
    #         collection_name="Storage_TestPoint",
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
    # storage.test_case_storage(test_id, "测试用例11111", "", "所属测试点111", "用例类型11111", "用例步骤11111")  # save to ['Storage_TestCase']
    # storage.test_case_storage(test_id, "测试用例22222", "", "所属测试点222", "用例类型22222", "用例步骤22222")  # save to ['Storage_TestCase']
    # # 按主键 id 查询验证（created_time 不变、updated_time 变更）
    # try:
    #     op = Milvus_Collection_Opreation()
    #     _ = op.wait_for_query_ready(
    #         collection_name="Storage_TestCase",
    #         filter=f'id=="{test_id}"',
    #         timeout_s=20,
    #         interval_s=2,
    #         output_fields=["id"]
    #     )
    #     res = op.client.query(
    #         collection_name="Storage_TestCase",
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






