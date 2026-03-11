"""
RAG核心服务模块
提供统一的RAG检索服务接口
"""

import warnings as _pb_warnings
_pb_warnings.filterwarnings(
    "ignore",
    message=r"Protobuf gencode version .* is exactly one major version older than the runtime version",
    category=UserWarning,
    module=r"google\.protobuf\.runtime_version",
)

import json
import copy
from datetime import datetime
import pandas as pd
from typing import List, Dict, Any, Optional, Iterable, Set
import sys
import os
from pathlib import Path

# 将 TestAgent 根目录加入 sys.path，统一使用 import src.*
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# 使用统一的日志系统
from src.log_set import LogManager
# import logging

# # 临时关闭DEBUG日志
# logging.getLogger().setLevel(logging.ERROR)
# # 关闭urllib3的DEBUG日志
# logging.getLogger('urllib3.connectionpool').setLevel(logging.WARNING)
# logging.getLogger('urllib3').setLevel(logging.WARNING)

# LangChain核心组件 - 用于文档处理和向量存储
from langchain.schema import Document  # 文档数据结构
from langchain.text_splitter import RecursiveCharacterTextSplitter  # 文本分割器
from langchain_milvus import Milvus  # Milvus向量存储
import requests  # HTTP请求库
import yaml

# 统一通过本目录 utils 加载配置
from src.generate.utils.config_loader import (
    get_database_config,
    get_LLM_config,
    get_embed_config,
    get_local_embed_config,
    get_local_embedding_service_config,
)

# 向量库连接配置
db_config = get_database_config()
# LLM配置
llm_config = get_LLM_config()
# Embedding配置（优先本地）
local_embed_config = get_local_embed_config() or get_embed_config()
# 本地 embedding/rerank 统一服务配置
local_embed_service_config = get_local_embedding_service_config()
# ollama embedding服务配置
ollama_embed_service_config = get_embed_config()
embed_url = ollama_embed_service_config.get("embed_url", "")
embed_model = ollama_embed_service_config.get("embed_model", "")

# Rerank相关导入
AutoTokenizer = None
AutoModelForSequenceClassification = None
torch = None
RERANK_AVAILABLE = True
RERANK_IMPORT_ERROR = None
logger = LogManager.get_logger("RAG_Global")
logger.info("Rerank默认按服务模式运行，不依赖torch本地安装")
    
def check_rerank_dependencies() -> Dict[str, Any]:
    """
    检查rerank功能的依赖是否满足
    
    Returns:
        Dict包含依赖检查结果和安装建议
    """
    result = {
        "available": RERANK_AVAILABLE,
        "missing_packages": [],
        "install_commands": [],
        "error_details": RERANK_IMPORT_ERROR
    }
    
    if not RERANK_AVAILABLE:
        # 分别检查每个依赖
        missing_packages = []
        
        try:
            import transformers
        except ImportError:
            missing_packages.append("transformers")
            
        try:
            import torch
        except ImportError:
            missing_packages.append("torch")
        
        result["missing_packages"] = missing_packages
        
        # 生成安装命令
        if missing_packages:
            result["install_commands"] = [
                f"pip install {' '.join(missing_packages)}",
                "# 或者使用conda安装:",
                f"conda install {' '.join(missing_packages)}"
            ]
            result["suggestions"] = [
                "请安装缺失的依赖包以启用rerank功能",
                "安装完成后重启应用程序",
                "确保使用的Python环境正确"
            ]
    
    return result

# ========================================
# 自定义Ollama Embedding客户端
# ========================================
class CustomOllamaEmbeddings:
    """
    自定义Ollama Embedding客户端
    """
    
    def __init__(self, base_url: str, model: str):
        """
        初始化Ollama客户端
        
        Args:
            base_url: Ollama服务器地址，如 'http://localhost:11434'
            model: 使用的embedding模型名称，如 'bge-m3'
        """
        # 初始化日志系统
        self.logger = LogManager.get_logger(self.__class__.__name__)
        
        self.base_url = base_url.rstrip('/')  # 移除末尾的斜杠
        self.model = model
        self.api_url = f"{self.base_url}/api/embeddings"  # 使用正确的API端点
        self.logger.info(f"初始化自定义Ollama客户端: {self.api_url}")
        
    def embed_query(self, text: str) -> List[float]:
        """
        为单个查询文本生成embedding向量
        
        Args:
            text: 输入文本
            
        Returns:
            List[float]: embedding向量
        """
        return self._embed_texts([text])[0]
    
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """
        为文档列表生成embedding向量
        
        Args:
            texts: 文本列表
            
        Returns:
            List[List[float]]: embedding向量列表
        """
        return self._embed_texts(texts)
    
    def _embed_texts(self, texts: List[str]) -> List[List[float]]:
        """
        调用Ollama API生成embedding向量
        
        Args:
            texts: 文本列表
            
        Returns:
            List[List[float]]: embedding向量列表
            
        Raises:
            ValueError: API响应格式错误
            Exception: API调用失败
        """
        try:
            embeddings = []
            # 逐个处理文本（Ollama API通常不支持批量处理）
            for text in texts:
                payload = {
                    "model": self.model,
                    "prompt": text
                }
                
                # self.logger.debug(f"调用Ollama API: {self.api_url}")
                response = requests.post(
                    self.api_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    # timeout=30  # 可根据需要设置超时
                )
                
                # 检查HTTP响应状态
                response.raise_for_status()
                result = response.json()
                
                # 提取embedding向量
                if "embedding" in result:
                    embeddings.append(result["embedding"])
                else:
                    raise ValueError(f"Ollama API响应格式错误: {result}")
            
            return embeddings
            
        except Exception as e:
            self.logger.error(f"Ollama API调用失败: {e}")
            raise

# ========================================
# 本地 Sentence-Transformers Embedding 客户端（可选）
# ========================================
class LocalSTEmbeddings:
    """
    使用本地 sentence-transformers 模型生成稠密向量
    稀疏向量由 Milvus BM25 Function 自动生成，无需手动处理
    """

    def __init__(self, model_dir: str, device: str = "cpu", normalize: bool = True):
        self.logger = LogManager.get_logger(self.__class__.__name__)
        try:
            from sentence_transformers import SentenceTransformer
        except Exception as e:
            raise ImportError("未安装 sentence-transformers，请先安装：pip install sentence-transformers") from e
        if not os.path.isdir(model_dir):
            raise FileNotFoundError(f"本地模型目录不存在: {model_dir}")
        self.model = SentenceTransformer(model_dir, device=device)
        self.normalize = bool(normalize)
        self.logger.info(f"初始化本地ST模型: dir={model_dir}, device={device}, normalize={self.normalize}")

    # 稠密向量
    def embed_query(self, text: str) -> List[float]:
        vecs = self.embed_documents([text])
        return vecs[0]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        import numpy as np
        arr = self.model.encode(texts, batch_size=8, normalize_embeddings=False, show_progress_bar=False)
        if hasattr(arr, 'tolist'):
            arr = arr.tolist()
        vecs = [[float(x) for x in v] for v in arr]
        if self.normalize:
            # L2 归一化，保持与COSINE检索一致
            def _l2n(v):
                import math
                n = math.sqrt(sum(x * x for x in v)) or 1.0
                return [x / n for x in v]
            vecs = [_l2n(v) for v in vecs]
        return vecs

class LocalEmbeddingServiceClient:
    """
    统一本地 Embedding/Rerank 服务客户端
    - Embedding: POST {texts, model_path} -> {embeddings: [[...], ...]}
    - Rerank: POST {query, documents, model_path, batch_size, max_length, use_gpu} -> {scores: [...]}
    """
    def __init__(self, base_url: str, embedding_path: Optional[str] = None, rerank_path: Optional[str] = None,
                 use_gpu: Optional[bool] = None, batch_size: Optional[int] = None, max_length: Optional[int] = None):
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.base_url = (base_url or "").rstrip("/")
        self.embedding_path = embedding_path
        self.rerank_path = rerank_path
        self.use_gpu = use_gpu
        self.batch_size = batch_size
        self.max_length = max_length
        # 兼容常见两种端点前缀
        self.embed_endpoints = ["/v1/embeddings", "/api/embeddings", "/embeddings", "/embedding", "/v1/embed"]
        self.rerank_endpoints = ["/v1/rerank", "/api/rerank", "/rerank"]

    # Embedding
    def embed_query(self, text: str) -> List[float]:
        vecs = self.embed_documents([text])
        return vecs[0]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        payload = {
            "texts": list(texts or []),
            "model_path": self.embedding_path
        }
        headers = {"Content-Type": "application/json"}
        last_err = None
        tried = []
        for ep in self.embed_endpoints:
            try:
                url = f"{self.base_url}{ep}"
                tried.append(url)
                resp = requests.post(url, json=payload, headers=headers, timeout=60)
                resp.raise_for_status()
                data = resp.json()
                # 支持多种返回键
                if isinstance(data, dict):
                    # 服务A: {"vectors": [[...],[...]]}
                    if "vectors" in data and isinstance(data["vectors"], list):
                        return data["vectors"]
                    if "embeddings" in data and isinstance(data["embeddings"], list):
                        return data["embeddings"]
                    if "data" in data and isinstance(data["data"], list):
                        # 可能是 [{embedding:[...]}]
                        out = []
                        for item in data["data"]:
                            emb = item.get("embedding")
                            if isinstance(emb, list):
                                out.append(emb)
                        if out:
                            return out
                raise ValueError("Invalid embedding service response")
            except Exception as e:
                last_err = e
                continue
        self.logger.error(f"调用本地Embedding服务失败: {last_err}; tried={tried}")
        raise last_err or RuntimeError("embedding service error")

    # Rerank
    def rerank(self, query: str, documents: List[str]) -> List[float]:
        payload = {
            "query": str(query or ""),
            # 同时发送两个键以兼容不同实现
            "documents": list(documents or []),
            "candidates": list(documents or []),
            "model_path": self.rerank_path,
            "use_gpu": bool(self.use_gpu) if self.use_gpu is not None else None,
            "batch_size": self.batch_size,
            "max_length": self.max_length
        }
        # 清理 None 字段
        payload = {k: v for k, v in payload.items() if v is not None}
        headers = {"Content-Type": "application/json"}
        last_err = None
        tried = []
        for ep in self.rerank_endpoints:
            try:
                url = f"{self.base_url}{ep}"
                tried.append(url)
                resp = requests.post(url, json=payload, headers=headers, timeout=120)
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data, dict):
                    if "scores" in data and isinstance(data["scores"], list):
                        return [float(s) for s in data["scores"]]
                    if "data" in data and isinstance(data["data"], dict) and isinstance(data["data"].get("scores"), list):
                        return [float(s) for s in data["data"]["scores"]]
                    # 服务A: {"order":[{"index":i,"score":s}, ...]}
                    if "order" in data and isinstance(data["order"], list):
                        scores_map = {int(item.get("index", -1)): float(item.get("score", -999.0)) for item in data["order"] if isinstance(item, dict)}
                        # 还原为与原始documents对齐的分数列表
                        return [scores_map.get(i, -999.0) for i in range(len(documents or []))]
                raise ValueError("Invalid rerank service response")
            except Exception as e:
                last_err = e
                continue
        self.logger.error(f"调用本地Rerank服务失败: {last_err}; tried={tried}")
        raise last_err or RuntimeError("rerank service error")

# ========================================
# 导入database目录下的Milvus操作类
# ========================================
import sys
import os
from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation  # type: ignore[reportMissingImports]

# ========================================
# Milvus相关导入
# ========================================
# Milvus客户端（用于兼容检查和传统操作）
from pymilvus import connections, Collection, FieldSchema, CollectionSchema, DataType, utility, AnnSearchRequest, RRFRanker

# ========================================
# 项目配置导入
# ========================================
# 导入配置 - 使用项目根目录路径
import sys
import os

# 统一使用包导入，无需修改sys.path

# 导入路径配置
from src.generate.utils.path_utils import DATA_DIR, PROCESSED_DIR, JSON_DIR, RAW_DIR, CHUNKS_DIR

from src.config.generate_rag_config import (
    RETRIEVAL_CONFIG,       # 检索参数配置
    KNOWLEDGE_BASE_USAGE,   # 知识库使用策略配置
    TEXT_SPLITTER_CONFIG,   # 文本分割配置
    RERANK_CONFIG,          # Rerank重排序配置
    TESTPOINT_KNOWLEDGE_BASE_CONFIG,  # 测试点知识库配置
    TESTCASE_KNOWLEDGE_BASE_CONFIG,  # 测试用例知识库配置
    KNOWLEDGE_BASE_TYPE_CONFIG,      # source_type 级配置
    validate_rerank_config  # Rerank配置验证函数
)

# ========================================
# 自定义文档加载器导入
# ========================================
# 支持多种文档格式的加载器
from src.generate.knowledge_base.document_loaders.mydocloader import RapidOCRDocLoader      # Word文档加载器
from src.generate.knowledge_base.document_loaders.mypdfloader import RapidOCRPDFLoader      # PDF文档加载器  
from src.generate.knowledge_base.document_loaders.mypptloader import RapidOCRPPTLoader      # PPT文档加载器
from src.generate.knowledge_base.document_loaders.myimgloader import MyImgLoader            # 图片加载器
from src.generate.knowledge_base.document_loaders.FilteredCSVloader import FilteredCSVLoader  # CSV加载器

# 解析问询（优先使用大模型，失败保留原始入参）
from src.generate.parse_testpoint_query import parse_testpoint_query as parse_testpoint_query_llm

# ========================================
# 动态获取知识库配置
# ========================================
def get_knowledge_base_config():
    """
    动态获取知识库数据源配置
    从 path_utils.py 中获取数据文件路径
    """
    try:
        # 使用已导入的 path_utils 中的路径配置
        base_data_dir = RAW_DIR
        base_chunk_dir = CHUNKS_DIR
        
        # 构建具体文件路径
        testpoint_excel_path = base_data_dir / "testpoints" / "merged_testpoints.xlsx"
        # testpoint_excel_path = base_data_dir / "testpoints" / "testpoint_0715.xlsx"
        # docx_path = base_data_dir / "requirements" / "数据管理平台需求规格说明书V0.20250717.docx"
        demand_chunks_path = base_chunk_dir /  "demand_chunks*数据管理平台*.json"
        demand_images_path = base_chunk_dir / "demand_images*数据管理平台*.json"
        testcase_excel_path = base_data_dir / "testcases" / "merged_testcases.xlsx"
        # testcase_excel_path = base_data_dir / "testcases" / "_V4.3云测日常迭代_项目-用例部分导出-迭代更新.xlsx"

        
        return {
            "sources": [
                str(testpoint_excel_path),
                str(demand_chunks_path),
                str(demand_images_path),
                str(testcase_excel_path),
            ],
            "excel_config": {
                # "sheet_name": "测试点数据 (2)",
                "sheet_name": "Sheet1",
                # "sheet_name": "测试点数据",
                "columns": {
                    "testpoint_name": "测试点名称",
                    "testpoint_category": "测试点目录"
                }
            },
            # "docx_source": str(docx_path)
        }
    except Exception as e:
            # 使用根logger记录全局错误
            logger = LogManager.get_logger("RAG_Global")
            logger.warning(f"获取知识库配置失败: {e}")

# ========================================
# RAG核心服务类
# ========================================
class RAGCoreService:
    """
    RAG核心服务类
    提供统一的RAG检索服务接口
    """
    
    def __init__(self):
        """
        初始化RAG核心服务
        """
        # 初始化日志系统
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("RAGCoreService 模块初始化...")
        
        # ========================================
        # 核心组件初始化
        # ========================================
        self.embeddings = None      # Embedding模型实例
        self.vectorstore = None     # Milvus向量存储实例
        self.retriever = None       # LangChain检索器
        self.qa_chain = None        # QA链（预留，当前使用自定义LLM调用）
        
        # ========================================
        # 系统状态和配置
        # ========================================
        self._initialized = False                    # 系统初始化状态标志
        self._milvus_alias = "rag_connection"       # Milvus连接别名
        self._vector_field = "vector"               # 向量字段名（标准化）
        self._primary_field = "id"                  # 主键字段名（标准化）- 使用LangChain期望的字段名
        
        # ========================================
        # database模块操作类
        # ========================================
        # 使用database模块的操作类，传入RAG配置
        self.milvus_ops = self._create_milvus_ops()
        
        # ========================================
        # Rerank重排序组件
        # ========================================
        self.rerank_tokenizer = None    # Rerank tokenizer
        self.rerank_model = None        # Rerank model
        self.rerank_device = "cpu"      # Rerank模型运行设备
        self.rerank_available = RERANK_AVAILABLE  # Rerank功能是否可用
        self.rerank_service = None       # 本地 rerank 服务客户端
        self.use_rerank_service = False
        self._needs_rebuild = False     # 标记是否需要构建知识库
        self._base_type_configs = copy.deepcopy(KNOWLEDGE_BASE_TYPE_CONFIG or {})
        self.type_configs = copy.deepcopy(KNOWLEDGE_BASE_TYPE_CONFIG or {})
        self._type_filter: Optional[Set[str]] = None
        self.collection_to_type = self._build_collection_type_map()
        self.route_collection_map = self._build_route_collection_map()
        self.default_source_type = self._get_default_source_type()
        self.default_route_collection = (
            self.route_collection_map.get(self.default_source_type)
            or self.route_collection_map.get("default")
            or self._get_primary_collection()
        )
        
        self.logger.info("初始化RAGCoreService系统")
    
    def initialize(self, force_rebuild: bool = False):
        """
        初始化RAG系统的主流程
        
        Args:
            force_rebuild (bool): 是否强制重建知识库，默认False
        """
        try:
            self.logger.info("开始初始化RAG核心服务...")
            
            # ========================================
            # 第1步：初始化embedding模型
            # ========================================
            self._setup_embeddings()
            
            # ========================================
            # 第1.5步：创建数据库操作实例
            # ========================================
            self.milvus_ops = self._create_milvus_ops()
            
            # ========================================
            # 第2步：确保配置中的集合存在
            # ========================================
            self._setup_collection_simple()
            
            # ========================================
            # 第3步：初始化LangChain向量存储
            # ========================================
            self._setup_vectorstore()
            
            # ========================================
            # 第4步：检查现有向量库状态
            # ========================================
            existing_status = self._check_existing_vectorstore()
            self.logger.info(f"现有向量库检查结果: {existing_status}")
            
            # ========================================
            # 第5步：智能决定是否重建知识库
            # ========================================
            should_rebuild = self._should_rebuild_kb(force_rebuild, existing_status)
            
            self._needs_rebuild = should_rebuild
            if should_rebuild:
                self.logger.info("检测到需要重建知识库，请在初始化完成后单独调用构建方法")
            else:
                self.logger.info("现有向量库数据可用，暂不需要重建")
            
            # ========================================
            # 第6步：设置检索器
            # ========================================
            self._setup_retriever()
            
            # ========================================
            # 第7步：加载Rerank模型（如果可用）
            # ========================================
            self._setup_rerank_model()
            
            # ========================================
            # 标记初始化完成
            # ========================================
            self._initialized = True
            self.logger.info("RAG核心服务初始化完成")
            
        except Exception as e:
            self.logger.error(f"RAG核心服务初始化失败: {e}")
            raise

    def _collection_supports_sparse(self, collection_name: str) -> bool:
        """检测集合是否包含名为'sparse'的稀疏向量字段"""
        try:
            if not self.milvus_ops or not self.milvus_ops.client:
                return False
            # 优先通过 describe_collection 获取字段列表
            try:
                desc = self.milvus_ops.client.describe_collection(collection_name)
                field_names = []
                if isinstance(desc, dict):
                    if 'schema' in desc and isinstance(desc['schema'], dict):
                        fields = desc['schema'].get('fields', [])
                        field_names = [f.get('name') for f in fields if isinstance(f, dict)]
                    elif 'fields' in desc and isinstance(desc['fields'], list):
                        field_names = [f.get('name') for f in desc['fields'] if isinstance(f, dict)]
                return 'sparse' in (field_names or [])
            except Exception:
                # 兜底：尝试创建稀疏搜索计划以快速判断（不实际执行）—不可行则返回False
                return False
        except Exception:
            return False
    
    def _setup_embeddings(self):
        """设置embeddings：
        优先使用 config.yml[local_embedding] 的统一服务；
        否则使用 Ollama 作为备选。
        """ 
        try:
            svc_url = (local_embed_service_config.get("url") or "").strip()
            if svc_url:
                self.embeddings = LocalEmbeddingServiceClient(
                    base_url=svc_url,
                    embedding_path=local_embed_service_config.get("embedding_path")
                )
                print(f"使用本地Embedding服务: url={svc_url}")
                self.logger.info(f"使用本地Embedding服务: url={svc_url}")
                try:
                    logger.info(f"[Embedding] 使用本地Embedding服务: url={svc_url}")
                except Exception:
                    pass
            else:
                enabled = bool(local_embed_config.get('enabled', False))
                if enabled:
                    model_dir = local_embed_config.get('model_dir')
                    # 支持 device: cpu/cuda/auto（auto 表示有 GPU 则用 cuda，否则用 cpu）
                    device_cfg = str(local_embed_config.get('device', 'auto')).lower()
                    try:
                        import torch as _torch
                        _has_cuda = bool(_torch.cuda.is_available())
                    except Exception:
                        _has_cuda = False
                    if device_cfg == 'cpu':
                        device = 'cpu'
                    elif device_cfg in ('cuda', 'auto') and _has_cuda:
                        device = 'cuda'
                    else:
                        device = 'cpu'
                    # 终端与日志同时输出最终设备选择
                    try:
                        logger.info(f"[Embedding] 设备选择: device={device}, 配置={device_cfg}, CUDA可用={_has_cuda}")
                    except Exception:
                        pass
                    try:
                        self.logger.info(f"Embedding 设备选择: device={device}, 配置={device_cfg}, CUDA可用={_has_cuda}")
                    except Exception:
                        pass
                    normalize = bool(local_embed_config.get('normalize', True))
                    # 解析相对路径为绝对路径（相对 TestAgent 根目录）
                    proj_root = Path(__file__).resolve().parents[2]
                    abs_model_dir = str((proj_root / str(model_dir)).resolve()) if model_dir else ""
                    self.embeddings = LocalSTEmbeddings(abs_model_dir, device=device, normalize=normalize)
                    # 终端打印与日志同时输出
                    print(f"使用本地embedding: dir={abs_model_dir}, device={device}")
                    try:
                        logger.info(f"[Embedding] 使用本地embedding: 路径={abs_model_dir}, 设备={device}")
                    except Exception:
                        pass
                    self.logger.info(f"使用本地embedding: dir={abs_model_dir}, device={device}")
                else:
                    self.embeddings = CustomOllamaEmbeddings(
                        base_url=embed_url,
                        model=embed_model
                    )
                    logger.info("========embedding url=========%s", embed_url)
                    logger.info("========embedding model=========%s", embed_model)
                    self.logger.info(f"使用Ollama embedding: model={embed_model}")
        except Exception as e:
            self.logger.error(f"初始化embedding失败: {e}")
            raise
    
    def _create_milvus_ops(self):
        """
        创建配置化的数据库操作实例
        """
        # 保存milvus_80原始的初始化方法
        original_init = Milvus_Collection_Opreation.__init__
        
        def patched_init(self_ops):
            """
            补丁化的初始化方法，使用RAG配置
            """
            try:
                self_ops.logger = LogManager.get_logger(self_ops.__class__.__name__)
                from pymilvus import MilvusClient
                
                # 构建连接参数（使用RAG配置）
                uri = f"http://{db_config['url']}"
                token =f"{db_config['token']}"
                self_ops.client = MilvusClient(uri=uri, token=token)
                # 如果有数据库配置，切换到指定数据库
                self_ops.client.use_database(db_config['db_name'])
                    
                self.logger.info(f"milvus连接成功: {uri}")
                
            except Exception as e:
                self.logger.error(f"milvus连接失败: {str(e)}")
        
        # 执行monkey patching
        Milvus_Collection_Opreation.__init__ = patched_init
        ops = Milvus_Collection_Opreation()
        Milvus_Collection_Opreation.__init__ = original_init
        
        return ops
    
    def _setup_collection_simple(self):
        """简化的集合设置"""
        try:
            # 使用HTTP客户端连接（与_create_milvus_ops保持一致）
            self.logger.info(f"使用HTTP方式连接Milvus: {db_config['url']}")
            
            # 检查milvus_ops是否已创建
            if not hasattr(self, 'milvus_ops') or self.milvus_ops is None:
                self.milvus_ops = self._create_milvus_ops()
            
            self.logger.info("连接到Milvus成功")
            
            # 数据库切换已在_create_milvus_ops中处理
            self.logger.info(f"数据库配置: {db_config['db_name']} (已在HTTP客户端中处理)")
            
            # 从配置中获取需要检测的集合
            collection_names = self._get_all_configured_collections()
            if not collection_names:
                self.logger.warning("配置文件中未定义需要检测的集合，跳过集合校验")
                return
            
            self.logger.info(f"配置中共 {len(collection_names)} 个集合需要验证")
            for collection_name in collection_names:
                if not self.milvus_ops.client.has_collection(collection_name):
                    self.logger.info(f"集合 {collection_name} 不存在，重新创建")
                    self._create_collection_with_milvus80(collection_name=collection_name)
                else:
                    self.logger.info(f"集合 {collection_name} 已存在")
            
        except Exception as e:
            self.logger.error(f"设置集合失败: {e}")
            raise
    
    def _create_collection_with_milvus80(self, collection_name: Optional[str] = None):
        """按照配置化字段定义创建集合"""
        collection_name = collection_name or self._get_primary_collection()
        
        try:
            field_list = self._get_collection_field_list(collection_name)
            if not field_list:
                raise ValueError(f"集合 {collection_name} 未配置 field_list，请在KNOWLEDGE_BASE_TYPE_CONFIG中补充")
            
            error_code, error_msg = self.milvus_ops.create_collection(
                collection_name,
                field_list
            )
            
            if error_code != 0:
                raise Exception(f"创建集合失败: {error_msg}")
            
            self.logger.info(f"通过配置成功创建集合: {collection_name}")
            self._primary_field = "id"
            self._vector_field = "vector"
            return True
                
        except Exception as e:
            self.logger.error(f"创建集合失败: {e}")
            raise
    
    def _setup_vectorstore(self):
        """设置向量存储"""
        # 暂时跳过LangChain向量存储的初始化，因为它使用gRPC连接
        # 我们主要使用自定义的HTTP客户端进行操作
        self.logger.info("跳过LangChain向量存储初始化，使用自定义HTTP客户端")
        self.vectorstore = None
        self._primary_field = "id"
    
    def _check_existing_vectorstore(self) -> Dict[str, Any]:
        """检查现有向量库状态"""
        status = {
            "exists": False,
            "entity_count": 0,
            "connectivity": False,
            "can_search": False,
            "error": None
        }
        
        try:
            # 优先使用milvus_80方法检查数据量（更准确）
            collection_name = self._get_primary_collection()
            
            # 检查集合是否存在
            if self.milvus_ops.client.has_collection(collection_name):
                status["connectivity"] = True
                
                # 获取实体数量（使用HTTP客户端的统计接口）
                try:
                    # 使用get_collection_stats获取实体数量
                    stats = self.milvus_ops.client.get_collection_stats(collection_name=collection_name)
                    if stats and 'row_count' in stats:
                        status["entity_count"] = int(stats['row_count'])
                    else:
                        # 备用方法：使用query限制获取部分数据来估算
                        query_result = self.milvus_ops.client.query(
                            collection_name=collection_name,
                            filter_="",
                            output_fields=["id"],
                            limit=100
                        )
                        if query_result:
                            # 如果能查询到数据，假设有一定数量的实体
                            status["entity_count"] = len(query_result) if len(query_result) < 100 else 100
                        else:
                            status["entity_count"] = 0
                    status["can_search"] = True
                    
                except Exception as count_error:
                    self.logger.warning(f"获取实体数量失败: {count_error}")
                    # 设置默认值，表示连接成功但无法获取详细信息
                    status["entity_count"] = 1  # 假设有数据
                    status["can_search"] = True
                
                # 如果有数据则认为存在
                if status["entity_count"] > 0:
                    status["exists"] = True
                    status["can_search"] = True
                
            return status
            
        except Exception as e:
            status["error"] = str(e)
            self.logger.warning(f"检查现有向量库失败: {e}")
            return status
    
    def _should_rebuild_kb(self, force_rebuild: bool, existing_status: Dict[str, Any]) -> bool:
        """智能判断是否需要重建知识库"""
        
        # 1. 如果强制重建，直接返回True
        if force_rebuild:
            self.logger.info("强制重建知识库")
            return True
        
        # 2. 如果配置不使用现有向量库，则重建
        if not KNOWLEDGE_BASE_USAGE.get("use_existing_vectorstore", True):
            self.logger.info("配置不使用现有向量库，需要重建")
            return True
        
        # 3. 检查所有相关集合的状态
        configured_collections = self._get_all_configured_collections()
        if not configured_collections:
            self.logger.warning("配置中未定义需要检查的集合，默认跳过重建判断")
            return False
        collections_status = {}
        
        for collection_name in configured_collections:
            try:
                if self.milvus_ops.client.has_collection(collection_name):
                    # 获取集合实体数量（使用HTTP客户端）
                    try:
                        # 使用get_collection_stats获取实体数量
                        stats = self.milvus_ops.client.get_collection_stats(collection_name=collection_name)
                        if stats and 'row_count' in stats:
                            entity_count = int(stats['row_count'])
                        else:
                            # 备用方法：使用query限制获取部分数据来估算
                            query_result = self.milvus_ops.client.query(
                                collection_name=collection_name,
                                filter_="",
                                output_fields=["id"],
                                limit=100
                            )
                            if query_result:
                                entity_count = len(query_result) if len(query_result) < 100 else 100
                            else:
                                entity_count = 0
                    except Exception as e:
                        self.logger.warning(f"获取集合{collection_name}实体数量失败: {e}")
                        # 假设有少量数据，避免不必要的重建
                        entity_count = 1
                    
                    collections_status[collection_name] = {
                        "exists": True,
                        "entity_count": entity_count
                    }
                    self.logger.info(f"集合 {collection_name}: 存在，实体数量 {entity_count}")
                else:
                    collections_status[collection_name] = {
                        "exists": False,
                        "entity_count": 0
                    }
                    self.logger.info(f"集合 {collection_name}: 不存在")
            except Exception as e:
                self.logger.warning(f"检查集合{collection_name}状态失败: {e}")
                collections_status[collection_name] = {
                    "exists": False,
                    "entity_count": 0
                }
        
        # 4. 检查是否有任何集合需要重建
        min_threshold = KNOWLEDGE_BASE_USAGE.get("min_entities_threshold", 10)
        need_rebuild = False
        
        for collection_name, status in collections_status.items():
            if not status["exists"]:
                self.logger.info(f"集合 {collection_name} 不存在，需要重建")
                need_rebuild = True
                break
            elif status["entity_count"] < min_threshold:
                self.logger.info(f"集合 {collection_name} 数据量({status['entity_count']})低于阈值({min_threshold})，需要重建")
                need_rebuild = True
                break
        
        if need_rebuild:
            return True
        
        # 5. 检查当前配置的集合是否可以正常搜索（保持向后兼容）
        if not existing_status["can_search"]:
            self.logger.info("向量库无法正常搜索，需要重建")
            return True
        
        # 6. 如果配置跳过重建且所有集合都有足够数据
        if KNOWLEDGE_BASE_USAGE.get("skip_rebuild_if_exists", True):
            self.logger.info("所有集合都符合要求，跳过重建")
            for collection_name, status in collections_status.items():
                self.logger.info(f"  {collection_name}: {status['entity_count']} 个实体")
            return False
        
        # 7. 默认不重建
        return False
    
    def _load_knowledge_documents(self) -> List[Document]:
        """加载知识文档，支持多格式"""
        try:
            knowledge_config = get_knowledge_base_config()
            sources = knowledge_config["sources"]
            all_documents = []
            for source in sources:
                # 处理通配符路径
                if '*' in source:
                    import glob
                    matching_files = glob.glob(source)
                    if not matching_files:
                        self.logger.warning(f"未找到匹配的文件: {source}")
                        continue
                    # 对每个匹配的文件进行处理
                    for file_path in matching_files:
                        docs = self._load_single_document(file_path)
                        all_documents.extend(docs)
                else:
                    # 处理单个文件
                    docs = self._load_single_document(source)
                    all_documents.extend(docs)
            return all_documents
        except Exception as e:
            self.logger.error(f"加载知识文档失败: {e}")
            return []
    
    def _load_single_document(self, source: str) -> List[Document]:
        """加载单个文档"""
        try:
            ext = source.lower().split('.')[-1]
            if ext in ['docx']:
                loader = RapidOCRDocLoader(source)
                docs = loader.load()
            elif ext in ['pdf']:
                loader = RapidOCRPDFLoader(source)
                docs = loader.load()
            elif ext in ['ppt', 'pptx']:
                loader = RapidOCRPPTLoader(source)
                docs = loader.load()
            elif ext in ['jpg', 'jpeg', 'png']:
                loader = MyImgLoader(source)
                docs = loader.load()
            elif ext in ['csv']:
                loader = FilteredCSVLoader(source)
                docs = loader.load()
            elif ext in ['xlsx', 'xls']:
                # 根据文件名判断是测试用例文件还是测试点文件
                if '用例' in source or 'testcase' in source:
                    docs = self._load_testcase_excel_documents(source)
                else:
                    docs = self._load_excel_documents(source)
            elif ext == 'json' and 'demand_chunks' in source:
                # 处理demand_chunks.json文件
                docs = self._load_demand_chunks_documents(source)
            elif ext == 'json' and 'demand_images' in source:
                # 处理demand_images.json文件
                docs = self._load_demand_images_documents(source)
            else:
                return []
            return docs
        except Exception as e:
            self.logger.error(f"加载文档失败 {source}: {e}")
            return []

    def _build_knowledge_base(self, allowed_source_types: Optional[Set[str]] = None):
        """构建知识库，使用自定义分词器"""
        documents = self._load_knowledge_documents()
        if not documents:
            self.logger.warning("没有加载到任何文档，知识库将为空")
            return
        
        if allowed_source_types:
            normalized_types = {str(t).strip().lower() for t in allowed_source_types if str(t).strip()}
            before_filter = len(documents)
            documents = [
                doc for doc in documents
                if str(doc.metadata.get("source_type", "")).strip().lower() in normalized_types
            ]
            self.logger.info(
                "根据 source_type 过滤文档: 原始 %s 个 -> 过滤后 %s 个",
                before_filter,
                len(documents)
            )
            if not documents:
                self.logger.warning("过滤后没有匹配的文档，终止知识库构建")
                return
        
        # 检查是否应该跳过文本分割
        should_skip_splitting = self._should_skip_text_splitting(documents)
        
        if should_skip_splitting:
            # 结构化数据不需要分割，直接使用原始文档
            self.logger.info("检测到结构化数据，跳过文本分割步骤")
            splits = documents
        else:
            # 其他类型文档需要分割
            self.logger.info("检测到需要分割的文档类型，使用文本分割器")
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=TEXT_SPLITTER_CONFIG["chunk_size"],
                chunk_overlap=TEXT_SPLITTER_CONFIG["chunk_overlap"]
            )
            splits = text_splitter.split_documents(documents)
        
        # 集合配置已在初始化阶段确保正确，直接添加文档
        
        if splits:
            try:
                self.logger.info("开始添加文档到向量存储...")
                # 使用自定义插入方法，为业务字段提供默认值
                self._add_documents_with_defaults(splits)
                self.logger.info(f"知识库构建完成，共处理{len(splits)}个文档块")
            except Exception as e:
                self.logger.error(f"添加文档到向量存储失败: {e}")
                raise
        else:
            self.logger.warning("文档分割后为空，知识库构建失败")
    
    def build_knowledge_base(
        self,
        force_rebuild: bool = False,
        allowed_source_types: Optional[Iterable[str]] = None
    ) -> bool:
        """
        对外暴露的知识库构建入口
        
        Args:
            force_rebuild: 是否无视缓存直接重建
            allowed_source_types: 限定只处理指定 source_type 的文档
        
        Returns:
            bool: 是否实际执行了构建
        """
        if not self._initialized:
            raise ValueError("RAG系统未初始化，无法构建知识库")
        
        if not force_rebuild and not self._needs_rebuild:
            self.logger.info("现有向量库满足要求，跳过知识库构建")
            return False
        
        self.logger.info("开始执行知识库构建流程...")
        allowed_type_set: Optional[Set[str]] = None
        if allowed_source_types:
            allowed_type_set = {
                str(t).strip().lower()
                for t in allowed_source_types
                if str(t).strip()
            }
        self._build_knowledge_base(allowed_source_types=allowed_type_set)
        self._needs_rebuild = False
        self.logger.info("知识库构建流程完成")
        return True
    
    def _add_documents_with_defaults(self, documents: List[Document]):
        """
        使用milvus_80直接添加文档到向量存储，为业务字段提供默认值
        
        Args:
            documents: 文档列表
        """
        try:
            # 直接使用milvus_80方法插入（更可靠，避免LangChain兼容性问题）
            self.logger.info("使用milvus_80方法直接插入文档...")
            self._insert_with_milvus80(documents)
                
        except Exception as e:
            self.logger.error(f"文档插入失败: {e}")
            raise
    
    def _insert_with_milvus80(self, documents: List[Document]):
        """
        使用milvus_80直接插入文档数据，智能路由到不同集合，支持去重
        """
        try:
            # 按照数据源类型分组文档
            grouped_docs = self._group_documents_by_target_collection(documents)
            
            # 为每个目标集合插入数据
            for target_collection, docs in grouped_docs.items():
                if not docs:
                    continue
                    
                self.logger.info(f"准备插入 {len(docs)} 个文档到集合 {target_collection}")
                
                # 检查集合是否已经有足够的数据，如果有则跳过插入
                if self._collection_has_sufficient_data(target_collection):
                    self.logger.info(f"集合 {target_collection} 已有足够数据，跳过插入")
                    continue
                
                # 去重处理：过滤掉已存在的文档
                filtered_docs = self._filter_duplicate_documents(target_collection, docs)
                if not filtered_docs:
                    self.logger.info(f"集合 {target_collection} 中所有文档都已存在，跳过插入")
                    continue
                
                self.logger.info(f"集合 {target_collection} 去重后需要插入 {len(filtered_docs)} 个文档")
                
                # 准备插入数据
                entities = []
                
                # 只生成稠密向量（稀疏向量由 BM25 Function 自动生成）
                texts = [doc.page_content for doc in filtered_docs]
                self.logger.info(f"生成稠密向量，文档数量: {len(texts)}")
                dense_vectors = self.embeddings.embed_documents(texts)
                
                type_cfg = self._get_type_config_by_collection(target_collection)
                entity_mapping = type_cfg.get("entity_mapping", {})
                
                for i, doc in enumerate(filtered_docs):
                    vector = dense_vectors[i]
                    entity = self._build_entity_from_mapping(entity_mapping, doc, vector)
                    entity.setdefault("vector", vector)
                    entity.setdefault("meta_data", doc.metadata)
                    entities.append(entity)
                
                # 使用milvus_80批量插入
                error_code, error_msg = self.milvus_ops.create_entity(target_collection, entities)
                
                if error_code != 0:
                    raise Exception(f"milvus插入到集合{target_collection}失败: {error_msg}")
                    
                # HTTP客户端的数据插入后自动可查询，无需手动刷新
                self.logger.info(f"集合{target_collection}数据插入完成，使用HTTP客户端无需手动刷新")
                    
                self.logger.info(f"成功使用milvus_80插入{len(entities)}个实体到集合{target_collection}")
                
        except Exception as e:
            self.logger.error(f"milvus_80插入失败: {e}")
            raise
    
    def _collection_has_sufficient_data(self, collection_name: str) -> bool:
        """
        检查集合是否已经有足够的数据
        
        Args:
            collection_name: 集合名称
            
        Returns:
            bool: 如果集合有足够数据返回True，否则返回False
        """
        try:
            min_threshold = KNOWLEDGE_BASE_USAGE.get("min_entities_threshold", 10)
            
            if not self.milvus_ops.client.has_collection(collection_name):
                return False
            
            # 获取集合实体数量（使用HTTP客户端）
            try:
                # 使用get_collection_stats获取实体数量
                stats = self.milvus_ops.client.get_collection_stats(collection_name=collection_name)
                if stats and 'row_count' in stats:
                    entity_count = int(stats['row_count'])
                else:
                    # 备用方法：使用query限制获取部分数据来估算
                    query_result = self.milvus_ops.client.query(
                        collection_name=collection_name,
                        filter_="",
                        output_fields=["id"],
                        limit=100
                    )
                    if query_result:
                        entity_count = len(query_result) if len(query_result) < 100 else 100
                    else:
                        entity_count = 0
            except Exception as e:
                self.logger.warning(f"获取集合{collection_name}实体数量失败: {e}")
                # 假设有足够数据，避免不必要的重建
                return True
            
            has_sufficient = entity_count >= min_threshold
            self.logger.info(f"集合 {collection_name} 实体数量: {entity_count}, 阈值: {min_threshold}, 是否足够: {has_sufficient}")
            
            return has_sufficient
            
        except Exception as e:
            self.logger.warning(f"检查集合 {collection_name} 数据量失败: {e}")
            return False
    
    def _filter_duplicate_documents(self, collection_name: str, documents: List[Document]) -> List[Document]:
        """
        过滤重复文档，避免重复插入
        
        Args:
            collection_name: 目标集合名称
            documents: 待插入的文档列表
            
        Returns:
            List[Document]: 去重后的文档列表
        """
        try:
            if not self.milvus_ops.client.has_collection(collection_name):
                self.logger.info(f"集合 {collection_name} 不存在，无需去重")
                return documents
            
            type_cfg = self._get_type_config_by_collection(collection_name)
            dedup_keys = type_cfg.get("dedup_keys", ["source"])
            source_type = self.collection_to_type.get(collection_name) or self.default_source_type
            query_filter = ""
            if source_type:
                query_filter = f"meta_data.source_type == '{source_type}'"
            
            existing_identifiers = set()
            try:
                results = self.milvus_ops.client.query(
                    collection_name=collection_name,
                    filter_=query_filter,
                    output_fields=["meta_data"],
                    limit=10000
                )
                for result in results:
                    meta_data = result.get("meta_data", {}) or {}
                    identifier = "|".join(str(meta_data.get(key, "") or "") for key in dedup_keys)
                    if identifier:
                        existing_identifiers.add(identifier)
                self.logger.info(f"集合 {collection_name} 中发现 {len(existing_identifiers)} 个现有数据标识符")
            except Exception as e:
                self.logger.warning(f"查询集合 {collection_name} 现有数据失败: {e}")
                return documents
            
            filtered_docs = []
            for doc in documents:
                metadata = doc.metadata if isinstance(doc.metadata, dict) else {}
                identifier = "|".join(str(metadata.get(key, "") or "") for key in dedup_keys)
                if not identifier or identifier not in existing_identifiers:
                    filtered_docs.append(doc)
                else:
                    self.logger.debug(f"跳过重复文档: {identifier}")
            
            self.logger.info(f"集合 {collection_name} 去重结果: 原始 {len(documents)} 个 -> 过滤后 {len(filtered_docs)} 个")
            return filtered_docs
        except Exception as e:
            self.logger.error(f"文档去重失败: {e}")
            return documents
    
    def restrict_source_types(self, allowed_types: Optional[Iterable[str]] = None):
        """
        限制RAG服务仅处理指定的source_type，更新内部配置映射
        """
        if not allowed_types:
            self.logger.warning("restrict_source_types 调用但未提供有效的 source_type，忽略")
            return
        
        normalized = {
            str(t).strip().lower()
            for t in allowed_types
            if str(t).strip()
        }
        if not normalized:
            self.logger.warning("restrict_source_types 收到空的 source_type 集合，忽略")
            return
        
        filtered = {
            key: copy.deepcopy(cfg)
            for key, cfg in (self._base_type_configs or {}).items()
            if key.lower() in normalized
        }
        
        if not filtered:
            raise ValueError(f"restrict_source_types 未找到匹配的配置: {', '.join(sorted(normalized))}")
        
        self.type_configs = filtered
        self._type_filter = set(filtered.keys())
        self.collection_to_type = self._build_collection_type_map()
        self.route_collection_map = self._build_route_collection_map()
        self.default_source_type = self._get_default_source_type()
        self.default_route_collection = (
            self.route_collection_map.get(self.default_source_type)
            or self.route_collection_map.get("default")
            or self._get_primary_collection()
        )
        self.logger.info(
            "RAGCoreService 已限制 source_type: %s",
            ", ".join(sorted(self._type_filter))
        )
    
    def _get_default_source_type(self) -> str:
        if "testpoint" in self.type_configs:
            return "testpoint"
        return next(iter(self.type_configs.keys()), "testpoint")
    
    def _build_collection_type_map(self) -> Dict[str, str]:
        mapping: Dict[str, str] = {}
        for source_type, cfg in (self.type_configs or {}).items():
            for collection_name in cfg.get("collections", []) or []:
                if collection_name and collection_name not in mapping:
                    mapping[collection_name] = source_type
        return mapping
    
    def _build_route_collection_map(self) -> Dict[str, str]:
        """根据source_type配置构建route->默认集合映射"""
        route_map: Dict[str, str] = {}
        for source_type, cfg in (self.type_configs or {}).items():
            route_key = cfg.get("route") or source_type
            collections = cfg.get("collections", []) or []
            if route_key and collections and route_key not in route_map:
                route_map[route_key] = collections[0]
        if "default" not in route_map and route_map:
            route_map["default"] = route_map.get("testpoint") or next(iter(route_map.values()))
        return route_map
    
    def _get_type_config(self, source_type: Optional[str]) -> Dict[str, Any]:
        if not source_type:
            source_type = self.default_source_type
        return self.type_configs.get(source_type, {})
    
    def _get_type_config_by_collection(self, collection_name: str) -> Dict[str, Any]:
        source_type = self.collection_to_type.get(collection_name)
        if not source_type:
            return {}
        return self._get_type_config(source_type)
    
    def _get_collection_role(self, collection_name: str) -> str:
        cfg = self._get_type_config_by_collection(collection_name)
        return cfg.get("role") or cfg.get("route") or "default"
    
    def _get_collection_schema(self, collection_name: str) -> str:
        cfg = self._get_type_config_by_collection(collection_name)
        return cfg.get("schema", "dense")
    
    def _get_collection_field_list(self, collection_name: str) -> List[Dict[str, Any]]:
        """根据集合配置获取字段定义"""
        cfg = self._get_type_config_by_collection(collection_name)
        if not cfg:
            return [
                {"name": "id", "isPrimary": True},
                {"name": "vector", "isPrimary": False, "dim": 1024},
                {"name": "status", "isPrimary": False},
                {"name": "meta_data", "isPrimary": False}
            ]
        overrides = cfg.get("collection_field_overrides", {})
        if collection_name in overrides:
            return overrides[collection_name]
        if cfg.get("field_list"):
            return cfg["field_list"]
        schema_type = cfg.get("schema")
        if schema_type == "bm25":
            return [
                {"name": "id", "isPrimary": True},
                {"name": "vector", "isPrimary": False, "dim": 1024},
                {"name": "text", "isPrimary": False},
                {"name": "sparse", "isPrimary": False},
                {"name": "status", "isPrimary": False},
                {"name": "meta_data", "isPrimary": False}
            ]
        return [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": 1024},
            {"name": "status", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False}
        ]
    
    def _determine_document_route(self, document: Document) -> str:
        """根据文档元数据推断路由key"""
        metadata = document.metadata if isinstance(document.metadata, dict) else {}
        if metadata.get("route_key"):
            return str(metadata["route_key"]).strip().lower()
        source_type = str(metadata.get("source_type") or self.default_source_type).strip().lower()
        type_cfg = self._get_type_config(source_type)
        if type_cfg.get("route"):
            return type_cfg["route"]
        return source_type or "default"
    
    def _resolve_collection_for_document(self, document: Document) -> str:
        metadata = document.metadata if isinstance(document.metadata, dict) else {}
        source_type = str(metadata.get("source_type") or self.default_source_type).strip().lower()
        type_cfg = self._get_type_config(source_type)
        allowed_collections = type_cfg.get("collections", []) or []
        target_collection = metadata.get("target_collection")
        if target_collection and target_collection in allowed_collections:
            return target_collection
        route_key = self._determine_document_route(document)
        if route_key and route_key in self.route_collection_map:
            return self.route_collection_map[route_key]
        if allowed_collections:
            return allowed_collections[0]
        return self.default_route_collection or self._get_primary_collection()
    
    def _group_documents_by_target_collection(self, documents: List[Document]) -> Dict[str, List[Document]]:
        """
        根据文档来源将文档分组到不同的目标集合
        """
        grouped: Dict[str, List[Document]] = {}
        logged_once: set[str] = set()
        
        for doc in documents:
            target_collection = self._resolve_collection_for_document(doc)
            grouped.setdefault(target_collection, []).append(doc)
            if target_collection not in logged_once:
                self.logger.debug(
                    "文档分配到%s: %s",
                    target_collection,
                    doc.metadata.get("source", ""),
                )
                logged_once.add(target_collection)
        
        for collection_name, docs in grouped.items():
            if docs:
                self.logger.info(f"集合 {collection_name} 将接收 {len(docs)} 个文档")
        
        return grouped
    
    def _build_entity_from_mapping(self, mapping: Dict[str, Any], document: Document, vector: List[float]) -> Dict[str, Any]:
        """根据配置的字段映射构建插入实体"""
        metadata = document.metadata if isinstance(document.metadata, dict) else {}
        entity: Dict[str, Any] = {}
        for field_name, rule in (mapping or {}).items():
            if rule is None:
                continue
            if isinstance(rule, dict):
                source_type = rule.get("source")
                if rule.get("type") == "uuid":
                    import uuid
                    entity[field_name] = uuid.uuid4().hex
                elif source_type == "vector":
                    entity[field_name] = vector
                elif source_type == "page_content":
                    entity[field_name] = document.page_content
                elif source_type == "metadata":
                    entity[field_name] = metadata
                elif "metadata" in rule:
                    key = rule.get("metadata")
                    entity[field_name] = metadata.get(key, rule.get("default"))
                elif "value" in rule:
                    entity[field_name] = rule.get("value")
            else:
                entity[field_name] = rule
        return entity
    
    def _get_all_configured_collections(self) -> List[str]:
        """
        汇总配置文件中声明的所有集合名称（去重保持顺序）
        """
        configured: List[str] = []
        
        type_filter = self._type_filter
        for source_type, cfg in (self.type_configs or {}).items():
            if type_filter and source_type not in type_filter:
                continue
            configured.extend(cfg.get("collections", []) or [])
        
        if not type_filter:
            tp_cfg = TESTPOINT_KNOWLEDGE_BASE_CONFIG or {}
            if "collection_names" in tp_cfg and isinstance(tp_cfg["collection_names"], list):
                configured.extend(tp_cfg["collection_names"])
            elif tp_cfg.get("collection_name"):
                configured.append(tp_cfg["collection_name"])
            
            tc_cfg = TESTCASE_KNOWLEDGE_BASE_CONFIG or {}
            tc_collections = tc_cfg.get("collections", [])
            if isinstance(tc_collections, list):
                configured.extend(tc_collections)
        
        # 去重同时保持相对顺序
        seen = set()
        ordered = []
        for name in configured:
            if not name or name in seen:
                continue
            ordered.append(name)
            seen.add(name)
        return ordered
    
    def _get_search_collections(self) -> List[str]:
        """
        获取要搜索的集合列表，支持单集合和多集合模式
        """
        if self._type_filter:
            filtered_collections: List[str] = []
            for source_type in self._type_filter:
                cfg = self.type_configs.get(source_type) or {}
                filtered_collections.extend(cfg.get("collections", []) or [])
            return filtered_collections
        
        # 支持新的多集合配置
        if "collection_names" in TESTPOINT_KNOWLEDGE_BASE_CONFIG:
            return TESTPOINT_KNOWLEDGE_BASE_CONFIG["collection_names"]
        # 兼容旧的单集合配置
        elif "collection_name" in TESTPOINT_KNOWLEDGE_BASE_CONFIG:
            return [TESTPOINT_KNOWLEDGE_BASE_CONFIG["collection_name"]]
        else:
            # 默认使用BM25集合
            return ["TestPoint_bm25_test", "TestDemandListContent_bm25_test"]
    
    def _get_primary_collection(self) -> str:
        """
        获取主要集合名称（用于向后兼容）
        """
        collections = self._get_search_collections()
        return collections[0] if collections else "TestPoint_bm25_test"
    
    def _custom_similarity_search(
        self,
        query: str,
        k: int = 5,
        collection_names: List[str] = None,
        filter_expr: str | None = None,
        partition_names: List[str] | None = None,
        use_rerank: bool | None = None,
        rerank_query: str | None = None,
    ) -> List[tuple]:
        """
        自定义相似度搜索
        如果启用了rerank功能，会在向量检索后进行重排序
        
        Args:
            query: 搜索查询
            k: 返回结果数量
            collection_names: 要搜索的集合列表，如果为None则使用默认集合
            
        Returns:
            (Document, similarity_score) 元组列表
        """
        try:
            # 生成查询向量
            query_vector = self.embeddings.embed_query(query)
            
            # 获取要搜索的集合列表
            if collection_names is None:
                collection_names = self._get_search_collections()
            self.logger.info(f"多集合搜索，目标集合: {collection_names}")
            
            # 构建搜索参数
            search_params = {
                "metric_type": "COSINE",
                "params": {"nprobe": 10} #聚类中心的数量
            }
            
            # 确定搜索数量：如果启用rerank，先获取更多候选
            rerank_enabled = RERANK_CONFIG.get("enabled", False) if use_rerank is None else bool(use_rerank)
            search_k = k
            if (
                self.rerank_available
                and rerank_enabled
                and self.rerank_model is not None
            ):
                search_k = RERANK_CONFIG.get("top_k_before_rerank", 10)
                self.logger.info(f"启用rerank，先检索{search_k}个候选")
            
            # 执行向量搜索（混合：稠密+稀疏）
            import time
            milvus_start_time = time.time()
            
            # 只查询必要字段；table_type 仅在需要按表类型过滤时请求
            output_fields = ["text", "meta_data"]  
            if filter_expr and "table_type" in filter_expr:
                output_fields.append("table_type")
           
            # 原逻辑（已按要求注释）：若存在过滤条件，则优先使用稠密检索以保证过滤可靠性
            # prefer_dense_for_filter = bool(filter_expr)

            # 多集合搜索结果合并
            all_results = []
            for collection_name in collection_names:
                try:
                    # 检查集合是否存在
                    if not self.milvus_ops.client.has_collection(collection_name):
                        self.logger.warning(f"集合 {collection_name} 不存在，跳过")
                        continue
                    
                    # 使用 BM25 Function 进行混合检索（如果集合支持）
                    search_mode_word = "BM25混合"
                    search_results = None

                    supports_sparse = self._collection_supports_sparse(collection_name)
                    if supports_sparse:
                        try:
                            err, msg, hybrid_results = self.search_hybrid_with_bm25_text(
                                collection_name=collection_name,
                                query_text=query,  # 直接传查询文本，BM25 Function 自动处理
                                dense_vectors=[query_vector],
                                limit=search_k,
                                output_fields=output_fields,
                                dense_field="vector",
                                dense_params=search_params,
                                filter_expr=filter_expr,
                                partition_names=partition_names,
                            )
                            if err == 0 and hybrid_results and len(hybrid_results) > 0:
                                search_results = hybrid_results
                            else:
                                if err != 0:
                                    self.logger.warning(f"BM25混合检索失败，回退稠密检索: {msg}")
                                else:
                                    self.logger.info("BM25混合检索无结果，回退稠密检索")
                                search_mode_word = "稠密回退"
                        except Exception as e:
                            self.logger.warning(f"BM25混合检索异常，回退稠密检索：{e}")
                            search_mode_word = "稠密回退"
                    else:
                        self.logger.info(f"集合 {collection_name} 不支持稀疏检索，回退稠密检索")
                        search_mode_word = "稠密回退"

                    # 如果混合检索失败或不支持，则回退到稠密检索
                    if search_results is None:
                        search_kwargs = dict(
                            collection_name=collection_name,
                            data=[query_vector],
                            anns_field="vector",
                            search_params=search_params,
                            limit=search_k,
                            output_fields=output_fields,
                        )
                        if filter_expr:
                            search_kwargs["filter"] = filter_expr
                        if partition_names:
                            search_kwargs["partition_names"] = partition_names
                        try:
                            search_results = self.milvus_ops.client.search(**search_kwargs)
                            if search_mode_word == "BM25混合":
                                search_mode_word = "稠密"
                        except Exception as e:
                            self.logger.warning(f"稠密检索回退仍失败，跳过集合 {collection_name}：{e}")
                            continue
                    
                    # 添加集合来源信息到结果中
                    for hits in search_results:
                        for hit in hits:
                            # 在meta_data中添加来源集合信息
                            meta_data = hit.entity.get("meta_data", {})
                            if isinstance(meta_data, dict):
                                meta_data["source_collection"] = collection_name
                            all_results.append(hit)
                    
                    # 带检索方式的统计输出
                    result_count = 0
                    try:
                        result_count = len(search_results[0]) if search_results and len(search_results) > 0 else 0
                    except Exception:
                        result_count = 0
                    self.logger.info(f"集合 {collection_name} {search_mode_word}检索到 {result_count} 个结果")
                    
                    # 调试信息：打印每个集合召回的文档详情
                    logger.info(f"\n=== 集合 {collection_name} 召回的文档详情 ===")
                    if search_results and search_results[0]:
                        for i, hit in enumerate(search_results[0]):  # 打印所有召回的文档详情
                            meta_data = hit.entity.get("meta_data", {})
                            similarity_score = hit.distance
                            logger.info(f"文档 {i+1}:")
                            logger.info(f"  相似度分数: {similarity_score:.4f}")
                            logger.info(f"  来源集合: {collection_name}")
                            table_type_val = hit.entity.get("table_type", "")
                            if table_type_val:
                                logger.info(f"  表类型: {table_type_val}")
                            
                            # 打印text字段（如果存在）
                            text_field = hit.entity.get("text", "")
                            if text_field:
                                logger.info(f"  text字段: {text_field[:200]}..." if len(text_field) > 200 else f"  text字段: {text_field}")
                            else:
                                logger.info(f"  text字段: 无")
                            
                            # # 根据不同的source_type显示不同的内容
                            # if isinstance(meta_data, dict):
                            #     source_type = meta_data.get("source_type", "")
                            #     print(f"  文档类型: {source_type}")
                                
                            #     if source_type == "demand_chunks":
                            #         content = meta_data.get("chunk_text", "")
                            #         print(f"  内容: {content[:200]}..." if len(content) > 200 else f"  内容: {content}")
                            #     elif source_type == "testpoint":
                            #         testpoint = meta_data.get("point_name", "")
                            #         print(f"  测试点: {testpoint[:200]}..." if len(testpoint) > 200 else f"  测试点: {testpoint}")
                            #     elif source_type == "general_knowledge":
                            #         content = meta_data.get("content", "")
                            #         print(f"  知识内容: {content[:200]}..." if len(content) > 200 else f"  知识内容: {content}")
                            #     else:
                            #         # 显示所有meta_data字段
                            #         print(f"  meta_data: {meta_data}")
                            # else:
                            #     print(f"  meta_data: {meta_data}")
                            # print()
                    else:
                        logger.info(f"  集合 {collection_name} 没有检索到任何结果")
                    logger.info("=" * 50)
                            
                except Exception as e:
                    self.logger.warning(f"搜索集合 {collection_name} 失败: {e}")
                    continue
            
            # 按相似度分数排序，但不截取，让rerank模型看到所有候选结果
            all_results.sort(key=lambda x: x.distance, reverse=True)  # COSINE相似度，分数越高越相似
            # 注释掉截取逻辑，让rerank处理所有结果
            all_results = all_results[:search_k]
            milvus_time = time.time() - milvus_start_time
            logger.info(f" Milvus多集合检索完成，耗时: {milvus_time:.3f}秒，候选数量: {len(all_results)}")
            
            # 转换搜索结果为Document对象和相似度分数
            results = []
            for hit in all_results:
                # 从 meta_data 中提取文本内容
                meta_data = hit.entity.get("meta_data", {})
                
                # 根据不同的source_type确定文本内容的来源
                text_content = ""
                if isinstance(meta_data, dict):
                    source_type = meta_data.get("source_type", "")
                        
                    if source_type == "demand_chunks":
                        # 需求文档分块数据：从metadata原始字段重新构建显示文本
                        chunk_text = meta_data.get("chunk_text", "")
                        name_path = meta_data.get("name_path", "")
                        if name_path and chunk_text:
                            text_content = f"功能模块/功能点：{name_path} | 功能描述：{chunk_text}"
                        elif chunk_text:
                            text_content = chunk_text
                        else:
                            text_content = name_path
                    
                    elif source_type == "demand_images":
                        # 需求图片数据：从metadata原始字段重新构建显示文本
                        image_description = meta_data.get("image_description", "")
                        name_path = meta_data.get("name_path", "")
                        if name_path and image_description:
                            text_content = f"功能模块/功能点：{name_path} | 图片描述：{image_description}"
                        elif image_description:
                            text_content = image_description
                        else:
                            text_content = name_path

                    elif source_type == "testcase":
                        # 测试用例数据：重新构建完整的文本内容
                        content_parts = []
                        testpoint_name = meta_data.get("point_name", "")
                        case_name = meta_data.get("case_name", "")
                        case_type = meta_data.get("case_type", "")
                        step_name = meta_data.get("step_name", "")
                        step_description = meta_data.get("step_description", "")
                        step_result = meta_data.get("step_result", "")
                        case_path = meta_data.get("case_path", "")
                        
                        if testpoint_name:
                            content_parts.append(f"测试点名称：{testpoint_name}")
                        if case_name:
                            content_parts.append(f"用例名称：{case_name}")
                        if case_type:
                            content_parts.append(f"用例类型：{case_type}")
                        if step_name:
                            content_parts.append(f"步骤名称：{step_name}")
                        if step_description:
                            content_parts.append(f"步骤描述：{step_description}")
                        if step_result:
                            content_parts.append(f"预期结果：{step_result}")
                        if case_path:
                            content_parts.append(f"用例路径：{case_path}")
                        text_content = " \n ".join(content_parts)
                    elif source_type == "general_knowledge":
                        # 通用知识库：直接使用元数据中的全文内容，保证与metadata.content一致
                        text_content = meta_data.get("content", "")
                    else:
                        # 默认情况（如excel测试点数据）：重新构建文本内容
                        content_parts = []
                        point_name = meta_data.get("point_name", "")
                        demand_list_title = meta_data.get("demand_list_title", "")
                        
                        if point_name:
                            content_parts.append(f"测试点：{point_name}")
                        if demand_list_title:
                            content_parts.append(f"测试点路径：{demand_list_title}")

                        # if demand_list_title:
                        #     content_parts.append(f"功能模块/功能点：{demand_list_title}")
                        # if point_name:
                        #     content_parts.append(f"测试点：{point_name}")

                        # if point_name:
                        #     content_parts.append(f"{point_name}")
                        # if demand_list_title:
                        #     content_parts.append(f"{demand_list_title}")

                        text_content = " \n ".join(content_parts)
                                            
                    # 如果基于metadata组装不到内容，优先回退到原始text字段
                    if not text_content:
                        try:
                            text_field = hit.entity.get("text", "")
                        except Exception:
                            text_field = ""
                        text_content = text_field or "无可用文本内容"
                    
                    similarity_score = hit.distance

                    # 创建Document对象
                    doc = Document(
                        page_content=text_content,
                        metadata=meta_data if isinstance(meta_data, dict) else {}
                    )
                    results.append((doc, similarity_score))
            
            # ========================================
            # Rerank重排序处理
            # ========================================
            rerank_enabled = RERANK_CONFIG.get("enabled", False) if use_rerank is None else bool(use_rerank)
            logger.info(
                f"🔍 RERANK检查: available={self.rerank_available}, enabled={rerank_enabled}, model_loaded={self.rerank_model is not None}, results_count={len(results)}"
            )
            
            if (self.rerank_available and 
                rerank_enabled and 
                self.rerank_model is not None and 
                results):
                
                logger.info("✅ RERANK条件满足，开始重排序...")
                try:
                    self.logger.info(f"开始rerank重排序，候选数量: {len(results)}")
                    logger.info(f"🚀 调用_apply_rerank，候选数量: {len(results)}")
                    results = self._apply_rerank(query, results, rerank_query=rerank_query)
                    self.logger.info(f"rerank重排序完成，最终数量: {len(results)}")
                    logger.info(f"✅ RERANK重排序完成，最终数量: {len(results)}")
                except Exception as e:
                    self.logger.error(f"rerank重排序失败，使用原始结果: {e}")
                    logger.warning(f"❌ RERANK重排序失败: {e}")
                    # 如果rerank失败，截取前k个结果
                    results = results[:k]
            else:
                # 如果没有启用rerank，直接截取前k个结果
                logger.info("⚠️ RERANK条件不满足，使用原始排序")
                if not self.rerank_available:
                    logger.info("  - Rerank不可用")
                if not RERANK_CONFIG.get("enabled", False):
                    logger.info("  - Rerank未启用")
                if self.rerank_model is None:
                    logger.info("  - 模型未加载")
                if not results:
                    logger.info("  - 无候选结果")
                results = results[:k]
            
            self.logger.info(f"自定义搜索成功，返回{len(results)}个结果")
            if results:
                # 调试：逐条打印 meta_data，便于核验过滤是否生效
                for i, item in enumerate(results, start=1):
                    try:
                        meta_dbg = item[0].metadata if isinstance(item[0].metadata, dict) else {}
                    except Exception:
                        meta_dbg = {}
                    self.logger.info("检索结果%d meta_data: %s", i, json.dumps(meta_dbg, ensure_ascii=False) if meta_dbg else "{}")
                
                # 处理可能包含rerank分数的结果
                if len(results[0]) == 3:
                    # 包含rerank分数的结果
                    original_scores = [score for _, score, _ in results]
                    rerank_scores = [rerank_score for _, _, rerank_score in results]
                    self.logger.info(f"原始相似度分数范围: {min(original_scores):.4f} - {max(original_scores):.4f}")
                    self.logger.info(f"Rerank分数范围: {min(rerank_scores):.4f} - {max(rerank_scores):.4f}")
                else:
                    # 只有原始相似度分数的结果
                    scores = [score for _, score in results]
                    self.logger.info(f"相似度分数范围: {min(scores):.4f} - {max(scores):.4f}")
            
            return results
            
        except Exception as e:
            self.logger.error(f"自定义相似度搜索失败: {e}")
            raise

    def _validate_existing_collection(self) -> bool:
        """验证现有集合是否配置正确"""
        try:
            from pymilvus import connections, utility, Collection
            
            # 连接到Milvus
            connections.connect(
                alias=f"{self._milvus_alias}_validate",
                host=self._milvus_host,
                port=self._milvus_port
            )
            
            collection_name = self._get_primary_collection()
            
            # 检查集合是否存在
            if not utility.has_collection(collection_name):
                self.logger.info("集合不存在，需要创建")
                return False
            
            # 检查集合schema
            collection = Collection(collection_name)
            schema = collection.schema
            
            # 检查是否有id字段且为主键
            has_id_primary = False
            id_field_auto_id = False
            
            for field in schema.fields:
                if field.name == "id" and field.is_primary:
                    has_id_primary = True
                    id_field_auto_id = field.auto_id
                    break
            
            if not has_id_primary:
                self.logger.info("集合没有正确的id主键字段")
                return False
            
            if not id_field_auto_id:
                self.logger.info("集合id字段没有设置auto_id=True")
                return False
            
            required_fields = {
                "id", "vector", "text", 
                "status", "demand_list_id", "meta_data"
            }
            existing_fields = {field.name for field in schema.fields}
            
            if not required_fields.issubset(existing_fields):
                missing = required_fields - existing_fields
                self.logger.info(f"集合{collection_name}缺少milvus_80定义的字段: {missing}")
                return False
            
            self.logger.info("现有集合配置验证通过")
            return True
            
        except Exception as e:
            self.logger.warning(f"验证集合配置时出错: {e}")
            return False
    
    def _is_excel_only_data(self, documents: List[Document]) -> bool:
        """检查是否只有Excel数据"""
        if not documents:
            return False
        
        # 检查所有文档的source是否都是Excel文件
        excel_extensions = ['.xlsx', '.xls']
        for doc in documents:
            source = doc.metadata.get('source', '')
            if not any(source.lower().endswith(ext) for ext in excel_extensions):
                return False
        
        return True
    
    def _should_skip_text_splitting(self, documents: List[Document]) -> bool:
        """检查是否应该跳过文本分割"""
        if not documents:
            return True
        
        # 如果只有Excel数据，跳过分割
        if self._is_excel_only_data(documents):
            return True
        
        # 检查是否包含结构化数据（如测试用例、测试步骤、需求文档分块、需求图片）
        for doc in documents:
            source_type = doc.metadata.get('source_type', '')
            # demand_chunks 和 demand_images 已经是预处理好的分块数据，不应该再次分割
            if source_type in ['testcase', 'demand_chunks', 'demand_images']:
                return True
        
        return False
    
    def _load_excel_documents(self, file_path: str) -> List[Document]:
        """加载Excel文档 - 简化版本，只处理测试点名称和测试点目录两列"""
        try:
            knowledge_config = get_knowledge_base_config()
            excel_config = knowledge_config["excel_config"]
            
            # 读取Excel文件
            df = pd.read_excel(
                file_path, 
                sheet_name=excel_config["sheet_name"],
                dtype=str,  # 强制所有列为字符串类型
                keep_default_na=False
            )
            
            # 检查必需的列是否存在
            required_columns = ["测试点名称", "测试点目录"]
            missing_columns = [col for col in required_columns if col not in df.columns]
            
            if missing_columns:
                self.logger.error(f"Excel文件缺少必需列: {missing_columns}")
                return []
            
            self.logger.info(f"Excel文件信息: 工作表={excel_config['sheet_name']}, 行数={len(df)}")
            
            documents = []
            
            # 处理每一行数据
            for idx in range(len(df)):
                try:
                    row = df.iloc[idx]
                    
                    # 获取测试点名称和目录
                    testpoint_name = str(row["测试点名称"]).strip()
                    testpoint_category = str(row["测试点目录"]).strip()
                    
                    # 跳过空行
                    if not testpoint_name or testpoint_name.lower() in ['nan', 'none', '']:
                        continue

                    # content = f"功能模块/功能点：{testpoint_category}"
                    # if testpoint_name and testpoint_name.lower() not in ['nan', 'none', '']:
                    #     content += f" | 测试点：{testpoint_name}"

                    content = f"测试点：{testpoint_name}"
                    if testpoint_category and testpoint_category.lower() not in ['nan', 'none', '']:
                        content += f" | 测试点路径：{testpoint_category}"

                    # content = f"{testpoint_name} | {testpoint_category}"
                    
                    # testpoint构建元数据
                    metadata = {
                        "point_name": testpoint_name,
                        "demand_list_title": testpoint_category,
                        "created_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "updated_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "source": file_path,
                        "row_id": idx,
                        "source_type": "testpoint"
                    }
                    
                    # 创建文档
                    doc = Document(
                        page_content=content,
                        metadata=metadata
                    )
                    documents.append(doc)
                
                except Exception as e:
                    self.logger.warning(f"处理第 {idx} 行时出错: {e}")
                    continue
            
            self.logger.info(f"从Excel文件 {file_path} 加载了 {len(documents)} 个文档")
            return documents
            
        except Exception as e:
            # self.logger.error(f"读取Excel文件失败 {file_path}: {e}")
            self.logger.warning(f"读取Excel文件失败 {file_path}: {e}")
            return []
    
    def _load_testcase_excel_documents(self, file_path: str) -> List[Document]:
        """加载测试用例Excel文档，处理测试用例和测试步骤数据"""
        try:
            import pandas as pd
            
            # 读取Excel文件，尝试所有工作表
            excel_file = pd.ExcelFile(file_path)
            all_documents = []
            
            for sheet_name in excel_file.sheet_names:
                self.logger.info(f"处理工作表: {sheet_name}")
                
                # 读取工作表
                df = pd.read_excel(
                    file_path, 
                    sheet_name=sheet_name,
                    dtype=str,  # 强制所有列为字符串类型
                    keep_default_na=False
                )
                
                if df.empty:
                    self.logger.warning(f"工作表 {sheet_name} 为空，跳过")
                    continue
                
                # 检查是否包含测试用例相关列
                # testcase_columns = ['测试点', '用例名称', '用例类型']
                testcase_columns = ['测试点', '用例名称', '用例类型', '步骤名称', '步骤描述', '预期结果', '用例路径']
                
                has_testcase = all(col in df.columns for col in testcase_columns)

                if not has_testcase:
                    self.logger.warning(f"工作表 {sheet_name} 不包含测试用例列 {testcase_columns}，跳过")
                    continue
                
                self.logger.info(f"工作表 {sheet_name} - 测试用例列: {has_testcase}")
                self.logger.info(f"数据行数: {len(df)}")
                
                # 处理每一行数据
                for idx in range(len(df)):
                    try:
                        row = df.iloc[idx]
                        
                        # 处理测试用例数据 - 只要有用例相关列就处理
                        if has_testcase:
                            testcase_doc = self._create_testcase_document(row, file_path, sheet_name, idx)
                            if testcase_doc:
                                all_documents.append(testcase_doc)
                        
                    
                    except Exception as e:
                        self.logger.warning(f"处理工作表 {sheet_name} 第 {idx} 行时出错: {e}")
                        continue
            
            self.logger.info(f"从测试用例Excel文件 {file_path} 加载了 {len(all_documents)} 个文档")
            return all_documents
            
        except Exception as e:
            # self.logger.error(f"读取测试用例Excel文件失败 {file_path}: {e}")
            self.logger.warning(f"读取测试用例Excel文件失败 {file_path}: {e}")
            return []
    
    def _create_testcase_document(self, row: pd.Series, file_path: str, sheet_name: str, row_idx: int) -> Document:
        """创建测试用例文档"""
        try:
            # 获取测试用例字段
            testpoint_name = str(row.get("测试点", "")).strip()
            case_name = str(row.get("用例名称", "")).strip()
            case_type = str(row.get("用例类型", "")).strip()
            step_name = str(row.get("步骤名称", "")).strip()
            step_description = str(row.get("步骤描述", "")).strip()
            expected_result = str(row.get("预期结果", "")).strip()
            case_path = str(row.get("用例路径", "")).strip()
            # 跳过空行
            if not case_name or case_name.lower() in ['nan', 'none', '']:
                return None
            
            # 构建拼接的文档内容
            content_parts = []
            if testpoint_name:
                content_parts.append(f"测试点名称：{testpoint_name}")
            if case_name:
                content_parts.append(f"用例名称：{case_name}")
            if case_type:
                content_parts.append(f"用例类型：{case_type}")
            if step_name:
                content_parts.append(f"步骤名称：{step_name}")
            if step_description:
                content_parts.append(f"步骤描述：{step_description}")
            if expected_result:
                content_parts.append(f"预期结果：{expected_result}")
            if case_path:
                content_parts.append(f"用例路径：{case_path}")
            
            content = " \n ".join(content_parts)
            
            # 构建元数据
            metadata = {
                "case_name": case_name, #测试用例名称
                "step_name": step_name, #测试步骤名称
                "case_type": case_type, #测试用例类型
                "step_description": step_description, #测试步骤描述
                "step_result": expected_result, #测试步骤预期结果
                "case_path": case_path, #测试用例路径
                # "LABEL": "标签",
                "point_name": testpoint_name,
                "created_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "updatad_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "source": file_path,
                "row_id": row_idx,
                "source_type": "testcase" #标记
            }
            
            # 创建文档
            doc = Document(
                page_content=content,
                metadata=metadata
            )
            
            return doc
            
        except Exception as e:
            self.logger.warning(f"创建测试用例文档失败: {e}")
            return None
    
    def _load_demand_chunks_documents(self, file_path: str) -> List[Document]:
        """加载demand_chunks.json文档"""
        try:
            import json
            
            # 读取JSON文件
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            self.logger.info(f"从demand_chunks.json文件加载了 {len(data)} 个文档块")
            
            documents = []
            
            # 处理每个文档块
            for item in data:
                try:
                    # 提取必要字段
                    chunk_text = (item.get("chunk_text") or "").strip()
                    chunk_type = str(item.get("type") or "").strip().lower()
                    demand_list_id = item.get("demand_list_id", "")
                    demand_name = item.get("demand_name", "")
                    name_path = item.get("name_path", "")
                    data_id = item.get("data_id", "")
                    img_title = item.get("img_title", "")
                    
                    # 跳过空内容
                    if not chunk_text:
                        continue
                    
                    # 将 name_path 作为前缀与 chunk_text / 图片描述 拼接
                    if chunk_type == "image":
                        content = (
                            f"功能模块/功能点：{name_path} | 图片描述：{chunk_text}"
                            if name_path
                            else chunk_text
                        )
                        source_type = "demand_images"
                    else:
                        content = (
                            f"功能模块/功能点：{name_path} | 功能描述：{chunk_text}"
                            if name_path
                            else chunk_text
                        )
                        source_type = "demand_chunks"

                    # 构建元数据（按类型只保留一份正文字段）
                    if chunk_type == "image":
                        metadata = {
                            "chunk_text": "",  # 图片不再重复存一份描述
                            "image_description": chunk_text,  # 图片描述
                            "img_title": img_title,  # 图片标题
                            "created_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "updated_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "source": file_path,
                            "data_id": data_id,
                            "demand_list_id": demand_list_id,
                            "demand_name": demand_name,
                            "name_path": name_path,
                            "source_type": source_type,
                        }
                    else:
                        metadata = {
                            "chunk_text": chunk_text,  # 文本/表格原始分块
                            "image_description": "",
                            "created_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "updated_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "source": file_path,
                            "data_id": data_id,
                            "demand_list_id": demand_list_id,
                            "demand_name": demand_name,
                            "name_path": name_path,
                            "source_type": source_type,
                        }
                    
                    # 创建文档
                    doc = Document(
                        page_content=content,
                        metadata=metadata
                    )
                    documents.append(doc)
                
                except Exception as e:
                    self.logger.warning(f"处理demand_chunks.json中的项目时出错: {e}")
                    continue
            
            self.logger.info(f"从demand_chunks.json文件 {file_path} 成功加载了 {len(documents)} 个文档")
            return documents
            
        except Exception as e:
            self.logger.error(f"读取demand_chunks.json文件失败 {file_path}: {e}")
            return []
    
    def _load_demand_images_documents(self, file_path: str) -> List[Document]:
        """加载demand_images.json文档"""
        try:
            import json
            
            # 读取JSON文件
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            self.logger.info(f"从demand_images.json文件加载了 {len(data)} 个图片文档")
            
            documents = []
            
            # 处理每个图片文档
            for item in data:
                try:
                    # 提取必要字段
                    image_description = item.get("image_description", "").strip()
                    demand_list_id = item.get("demand_list_id", "")
                    demand_name = item.get("demand_name", "")
                    name_path = item.get("name_path", "")
                    data_id = item.get("data_id", "")
                    
                    # 跳过空内容
                    if not image_description:
                        continue
                    
                    # 将 name_path 作为前缀与图片描述拼接
                    content = f"功能模块/功能点：{name_path} | 图片描述：{image_description}" if name_path else image_description
                    
                    # 构建元数据
                    metadata = {
                        "image_description": image_description,     # 图片描述
                        "created_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "updated_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "source": file_path,                        # 标识数据来源
                        "data_id": data_id,                         # 数据ID
                        "demand_list_id": demand_list_id,           # 需求列表ID
                        "demand_name": demand_name,                 # 需求名称
                        "name_path": name_path,                     # 路径
                        "source_type": "demand_images"              # 标识数据类型
                    }
                    
                    # 创建文档
                    doc = Document(
                        page_content=content,
                        metadata=metadata
                    )
                    documents.append(doc)
                
                except Exception as e:
                    self.logger.warning(f"处理demand_images.json中的项目时出错: {e}")
                    continue
            
            self.logger.info(f"从demand_images.json文件 {file_path} 成功加载了 {len(documents)} 个文档")
            return documents
            
        except Exception as e:
            self.logger.error(f"读取demand_images.json文件失败 {file_path}: {e}")
            return []
    
    def _setup_retriever(self):
        """设置检索器"""
        if self.vectorstore is not None:
            self.retriever = self.vectorstore.as_retriever(
                search_kwargs={"k": RETRIEVAL_CONFIG["top_k"]}
            )
            self.logger.info("初始化检索器")
        else:
            self.logger.info("跳过检索器初始化（使用自定义搜索方法）")
            self.retriever = None
    
    def _setup_rerank_model(self):
        """
        加载Rerank重排序模型
        
        如果RERANK_AVAILABLE为True且配置中启用了rerank功能，
        则加载指定的rerank模型和tokenizer。
        """
        svc_url = (local_embed_service_config.get("url") or "").strip()
        if svc_url and RERANK_CONFIG.get("enabled", False):
            self.rerank_service = LocalEmbeddingServiceClient(
                base_url=svc_url,
                rerank_path=local_embed_service_config.get("rerank_path"),
                use_gpu=bool(local_embed_service_config.get("use_gpu", True)),
                batch_size=local_embed_service_config.get("rerank_batch_size"),
                max_length=local_embed_service_config.get("rerank_max_length"),
            )
            self.use_rerank_service = True
            self.rerank_tokenizer = None
            self.rerank_model = "service"
            self.rerank_device = "service"
            self.logger.info(
                f"Rerank使用本地统一服务: url={svc_url}, rerank_path={local_embed_service_config.get('rerank_path')}"
            )
            return
        if not self.rerank_available:
            self.logger.info("Rerank功能不可用，跳过模型加载")
            # 输出依赖检查信息
            deps_info = check_rerank_dependencies()
            if deps_info["missing_packages"]:
                self.logger.warning("缺失依赖包:")
                for pkg in deps_info["missing_packages"]:
                    self.logger.warning(f"  - {pkg}")
                self.logger.warning("安装命令:")
                for cmd in deps_info["install_commands"]:
                    self.logger.warning(f"  {cmd}")
            return
        
        if not RERANK_CONFIG.get("enabled", False):
            self.logger.info("Rerank功能未启用，跳过模型加载")
            return
        
        # 仅在使用本地模型时加载 transformers/torch 依赖
        global AutoTokenizer, AutoModelForSequenceClassification, torch, RERANK_AVAILABLE, RERANK_IMPORT_ERROR
        if AutoTokenizer is None or AutoModelForSequenceClassification is None or torch is None:
            try:
                from transformers import AutoTokenizer as _AutoTokenizer, AutoModelForSequenceClassification as _AutoModelForSequenceClassification
                import torch as _torch
                AutoTokenizer = _AutoTokenizer
                AutoModelForSequenceClassification = _AutoModelForSequenceClassification
                torch = _torch
                RERANK_AVAILABLE = True
                RERANK_IMPORT_ERROR = None
            except ImportError as e:
                RERANK_AVAILABLE = False
                RERANK_IMPORT_ERROR = str(e)
                self.rerank_available = False
                self.logger.warning(f"本地Rerank依赖不可用，跳过本地模型加载: {e}")
                return
        
        # 验证配置
        validation_result = validate_rerank_config()
        if not validation_result["is_valid"]:
            self.logger.error("Rerank配置验证失败:")
            for error in validation_result["errors"]:
                self.logger.error(f"  错误: {error}")
            for warning in validation_result["warnings"]:
                self.logger.warning(f"  警告: {warning}")
            self.logger.error("请修复配置错误后重试")
            return
        
        # 输出配置建议
        if validation_result["suggestions"]:
            self.logger.info("Rerank配置建议:")
            for suggestion in validation_result["suggestions"]:
                self.logger.info(f"  建议: {suggestion}")
        
        try:
            model_path = RERANK_CONFIG["model_path"]
            self.logger.info(f"开始加载Rerank模型: {model_path}")
            
            # 准备模型加载参数
            model_kwargs = {
                "cache_dir": RERANK_CONFIG.get("model_cache_dir"),
                "trust_remote_code": RERANK_CONFIG.get("trust_remote_code", False),
                "local_files_only": RERANK_CONFIG.get("local_files_only", False)
            }
            # 移除None值
            model_kwargs = {k: v for k, v in model_kwargs.items() if v is not None}
            
            # 加载tokenizer和model
            self.logger.info("加载tokenizer...")
            self.rerank_tokenizer = AutoTokenizer.from_pretrained(model_path, **model_kwargs)
            
            self.logger.info("加载模型...")
            self.rerank_model = AutoModelForSequenceClassification.from_pretrained(
                model_path, **model_kwargs
            )
            
            # GPU优化
            if RERANK_CONFIG.get("use_gpu", True) and torch is not None and torch.cuda.is_available():
                self.logger.info("检测到GPU，将模型移至GPU")
                self.rerank_model = self.rerank_model.cuda()
                self.rerank_device = "cuda"
            else:
                self.logger.info("使用CPU进行推理")
                self.rerank_device = "cpu"
            
            # 设置为评估模式
            self.rerank_model.eval()
            
            # 模型信息
            param_count = sum(p.numel() for p in self.rerank_model.parameters())
            self.logger.info(f"Rerank模型加载成功: {model_path}")
            self.logger.info(f"模型参数数量: {param_count:,}")
            self.logger.info(f"使用设备: {self.rerank_device}")
            self.logger.info(f"批处理大小: {RERANK_CONFIG.get('batch_size', 8)}")
            
            # 添加明显的成功提示
            logger.info(f"✅ Rerank模型加载成功！")
        except FileNotFoundError as e:
            self.logger.error(f"Rerank模型文件未找到: {e}")
            self.logger.error(f"请确认模型路径是否正确: {RERANK_CONFIG.get('model_path', '')}")
            self.logger.error("建议检查:")
            self.logger.error("  1. 模型是否已下载到指定路径")
            self.logger.error("  2. 路径配置是否正确")
            self.logger.error("  3. 是否有文件访问权限")
            # 重置为None，避免后续使用
            self.rerank_tokenizer = None
            self.rerank_model = None
            self.rerank_device = "cpu"
        except Exception as e:
            self.logger.error(f"Rerank模型加载失败: {e}")
            self.logger.error(f"错误类型: {type(e).__name__}")
            # 重置为None，避免后续使用
            self.rerank_tokenizer = None
            self.rerank_model = None
            self.rerank_device = "cpu"
    
    def _apply_rerank(self, query: str, candidates: List[tuple], rerank_query: str | None = None) -> List[tuple]:
        """
        对候选文档进行rerank重排序
        
        Args:
            query: 查询文本
            candidates: 候选文档列表，格式为[(Document, similarity_score), ...]
            
        Returns:
            重排序后的候选文档列表
        """
        logger.info(f"🎯 _apply_rerank被调用，查询: '{query}'，候选数量: {len(candidates)}")
        
        if not candidates:
            logger.info("⚠️ 无候选文档，直接返回")
            return candidates
        
        try:
            import time
            start_time = time.time()
            logger.info(f"⏱️ 开始rerank处理，时间: {start_time}")
            
            # 在循环外部构建增强后的query，若调用方提供rerank_query则优先使用
            enhanced_query = rerank_query or query
            
            logger.info(f"增强后的query: {enhanced_query}")
            
            # 准备查询-文档对
            pairs = []
            docs_for_service = []
            for doc, _ in candidates:
                # 从metadata提取原始字段拼接（无标签），用于rerank
                metadata = doc.metadata
                source_type = metadata.get("source_type", "")
                
                # 根据不同类型提取原始字段
                if source_type == "demand_chunks":
                    # 需求文档：提取chunk_text和name_path（无标签）
                    chunk_text = metadata.get("chunk_text", "")
                    name_path = metadata.get("name_path", "")
                    raw_content = f"{name_path} | {chunk_text}".strip() if name_path else chunk_text
                elif source_type == "demand_images":
                    # 需求图片：提取image_description和name_path（无标签）
                    image_description = metadata.get("image_description", "")
                    name_path = metadata.get("name_path", "")
                    raw_content = f"{name_path} | {image_description}".strip() if name_path else image_description
                elif source_type == "testcase":
                    # 测试步骤：拼接原始字段值
                    parts = [
                        metadata.get("point_name", ""), 
                        metadata.get("case_name", ""), 
                        metadata.get("step_name", ""), 
                        metadata.get("step_description", ""), 
                        metadata.get("step_result", "")
                    ]
                    raw_content = f"{metadata.get('point_name', '')} | {metadata.get('case_name', '')} | {metadata.get('step_name', '')} | {metadata.get('step_description', '')} | {metadata.get('step_result', '')}"
                elif source_type == "testpoint":
                    # 测试点等其他类型：提取point_name和demand_list_title
                    parts = [metadata.get("point_name", ""), metadata.get("demand_list_title", "")]
                    raw_content = f"{metadata.get('point_name', '')} | {metadata.get('demand_list_title', '')}"
                else:
                    # 如果提取失败，使用page_content作为兜底
                    raw_content = doc.page_content
                
                # 构建查询-文档对，使用增强后的query（格式为"查询 [SEP] 文档内容"）
                pair_text = f"{enhanced_query} [SEP] {raw_content}"
                pairs.append(pair_text)
                docs_for_service.append(raw_content)
            
            # 获取配置参数
            batch_size = RERANK_CONFIG.get("batch_size", 8)
            max_length = RERANK_CONFIG.get("max_length", 512)
            top_k_after_rerank = RERANK_CONFIG.get("top_k_after_rerank", 5)
            rerank_threshold = RERANK_CONFIG.get("rerank_threshold", -2.0)
            
            self.logger.debug(f"Rerank输入: {len(pairs)}个候选，批大小: {batch_size}")
            rerank_scores = []
            if self.use_rerank_service and self.rerank_service:
                self.logger.info("使用本地Rerank服务评分候选项")
                rerank_scores = self.rerank_service.rerank(enhanced_query, docs_for_service)
            else:
                if torch is None:
                    return candidates[:RERANK_CONFIG.get("top_k_after_rerank", 5)]
                batch_count = (len(pairs) + batch_size - 1) // batch_size
                
                for i in range(0, len(pairs), batch_size):
                    batch_start = time.time()
                    batch_pairs = pairs[i:i + batch_size]
                    batch_num = i // batch_size + 1
                    
                    # 编码输入
                    inputs = self.rerank_tokenizer(
                        batch_pairs,
                        padding=True,
                        truncation=True,
                        max_length=max_length,
                        return_tensors="pt"
                    )
                    
                    # 将输入移至正确的设备
                    if hasattr(self, 'rerank_device') and self.rerank_device == "cuda":
                        inputs = {k: v.cuda() for k, v in inputs.items()}
                    
                    # 推理
                    with torch.no_grad():
                        outputs = self.rerank_model(**inputs)
                        scores = outputs.logits.view(-1).cpu().numpy()
                        rerank_scores.extend(scores)
                    
                    batch_time = time.time() - batch_start
                    self.logger.debug(f"批次 {batch_num}/{batch_count} 完成，耗时: {batch_time:.3f}s")
            
            # 将rerank分数与原始候选组合
            reranked_candidates = []
            for i, (doc, original_score) in enumerate(candidates):
                rerank_score = rerank_scores[i] if i < len(rerank_scores) else -999.0
                reranked_candidates.append((doc, original_score, rerank_score))
            
            # 按rerank分数排序（降序）
            reranked_candidates.sort(key=lambda x: x[2], reverse=True)
            
            # 应用阈值过滤
            filtered_candidates = []
            for doc, original_score, rerank_score in reranked_candidates:
                if rerank_score >= rerank_threshold:
                    # 保留rerank分数信息，用于后续排序
                    filtered_candidates.append((doc, original_score, rerank_score))
                else:
                    self.logger.debug(f"文档被阈值过滤，rerank分数: {rerank_score:.4f}")
            
            # 如果过滤后结果太少，使用原始排序的前几个
            if len(filtered_candidates) < top_k_after_rerank // 2:
                self.logger.warning(f"阈值过滤后结果过少({len(filtered_candidates)})，使用原始排序")
                # 按原始相似度分数排序
                candidates_sorted = sorted(candidates, key=lambda x: x[1], reverse=True)
                filtered_candidates = [(doc, score, -999.0) for doc, score in candidates_sorted[:top_k_after_rerank]]
            else:
                # 截取指定数量（已经按rerank分数排序）
                filtered_candidates = filtered_candidates[:top_k_after_rerank]
            
            # 确保最终结果按rerank分数排序（如果有rerank分数）
            if filtered_candidates and len(filtered_candidates[0]) == 3:
                # 按rerank分数重新排序
                filtered_candidates.sort(key=lambda x: x[2], reverse=True)
                logger.info(f"📊 最终排序 - Rerank分数: {[f'{x[2]:.4f}' for x in filtered_candidates]}")
            elif filtered_candidates:
                # 按原始相似度分数排序
                filtered_candidates.sort(key=lambda x: x[1], reverse=True)
                logger.info(f"📊 最终排序 - 原始分数: {[f'{x[1]:.4f}' for x in filtered_candidates]}")
            
            # 性能统计
            total_time = time.time() - start_time
            avg_time_per_candidate = total_time / len(candidates) if candidates else 0
            
            self.logger.info(f"Rerank完成: 原始{len(candidates)}个 -> 过滤后{len(filtered_candidates)}个")
            self.logger.info(f"Rerank总耗时: {total_time:.3f}s, 平均每候选: {avg_time_per_candidate:.3f}s")
            self.logger.info(f"使用设备: {getattr(self, 'rerank_device', 'cpu')}")
            
            if filtered_candidates:
                rerank_scores_final = [score for _, _, score in reranked_candidates[:len(filtered_candidates)]]
                self.logger.info(f"Rerank分数范围: {min(rerank_scores_final):.4f} - {max(rerank_scores_final):.4f}")
            
            logger.info(f"🎯 _apply_rerank完成，返回{len(filtered_candidates)}个结果，耗时{total_time:.3f}秒")
            return filtered_candidates
            
        except Exception as e:
            self.logger.error(f"Rerank重排序失败: {e}")
            # 返回原始候选的前k个
            return candidates[:RERANK_CONFIG.get("top_k_after_rerank", 5)]

    # def search_knowledge(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    def search_knowledge(
        self,
        query: str,
        top_k: int = 5,
        collection_names: List[str] | None = None,
        filter_expr: str | None = None,
        partition_names: List[str] | None = None,
        use_rerank: bool | None = None,
        rerank_query: str | None = None,
    ) -> List[Dict[str, Any]]:
        """搜索知识库（使用统一的自定义搜索方法）"""
        if not self._initialized:
            raise ValueError("RAG系统未初始化")
        
        try:
            # 使用自定义搜索方法，避免LangChain的metadata处理问题
            # search_results = self._custom_similarity_search(query, k=top_k)
            search_results = self._custom_similarity_search(
                query,
                k=top_k,
                collection_names=collection_names,
                filter_expr=filter_expr,
                partition_names=partition_names,
                use_rerank=use_rerank,
                rerank_query=rerank_query,
            )
            
            results = []
            for result_tuple in search_results:
                # 处理可能包含rerank分数的结果
                if len(result_tuple) == 3:
                    doc, original_score, rerank_score = result_tuple
                    result = {
                        "content": doc.page_content,
                        "metadata": doc.metadata,
                        "similarity_score": original_score,
                        "rerank_score": rerank_score
                    }
                else:
                    doc, original_score = result_tuple
                    result = {
                        "content": doc.page_content,
                        "metadata": doc.metadata,
                        "similarity_score": original_score,
                        "rerank_score": None
                    }
                results.append(result)
            
            # 记录搜索结果
            if results:
                scores = [r["similarity_score"] for r in results]
                rerank_scores = [r["rerank_score"] for r in results if r["rerank_score"] is not None]
                self.logger.info(f"知识库搜索完成，返回{len(results)}个结果，相似度范围: {min(scores):.4f} - {max(scores):.4f}")
                if rerank_scores:
                    self.logger.info(f"Rerank分数范围: {min(rerank_scores):.4f} - {max(rerank_scores):.4f}")
            else:
                self.logger.info("知识库搜索完成，无匹配结果")
            
            return results
            
        except Exception as e:
            self.logger.error(f"知识库搜索失败: {e}")
            return []
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        if not self._initialized:
            return {"status": "未初始化"}
        
        try:
            # 获取向量库状态
            existing_status = self._check_existing_vectorstore()
            
            # 获取配置信息
            usage_config = KNOWLEDGE_BASE_USAGE.copy()
            
            # 构建基础统计信息
            knowledge_config = get_knowledge_base_config()
            stats = {
                "status": "已初始化",
                "collection_name": self._get_primary_collection(),
                "embedding_model": embed_model,
                "num_entities": existing_status["entity_count"],
                "retrieval_top_k": RETRIEVAL_CONFIG["top_k"],
                "vectorstore_status": existing_status,
                "usage_config": usage_config,
                "data_sources": knowledge_config["sources"],
                "needs_rebuild": self._needs_rebuild,
                "field_mapping": {
                    "primary_field": self._primary_field,
                    "vector_field": self._vector_field
                }
            }
            
            # 添加rerank相关信息
            deps_info = check_rerank_dependencies()
            validation_result = validate_rerank_config()
            
            if self.rerank_available:
                rerank_info = {
                    "available": True,
                    "enabled": RERANK_CONFIG.get("enabled", False),
                    "model_loaded": self.rerank_model is not None,
                    "model_path": RERANK_CONFIG.get("model_path", ""),
                    "device": getattr(self, 'rerank_device', 'cpu'),
                    "config": RERANK_CONFIG.copy(),
                    "dependencies": deps_info,
                    "validation": validation_result
                }
                
                # 添加模型信息（如果已加载且为本地模型）
                if self.rerank_model is not None and hasattr(self.rerank_model, "parameters"):
                    param_count = sum(p.numel() for p in self.rerank_model.parameters())
                    rerank_info["model_info"] = {
                        "parameter_count": param_count,
                        "device": getattr(self, 'rerank_device', 'cpu'),
                        "gpu_available": torch.cuda.is_available() if torch is not None else False
                    }
                
                stats["rerank"] = rerank_info
            else:
                stats["rerank"] = {
                    "available": False,
                    "enabled": False,
                    "model_loaded": False,
                    "dependencies": deps_info,
                    "validation": validation_result,
                    "troubleshooting": {
                        "missing_packages": deps_info.get("missing_packages", []),
                        "install_commands": deps_info.get("install_commands", []),
                        "suggestions": deps_info.get("suggestions", [])
                    }
                }
            
            return stats
            
        except Exception as e:
            self.logger.error(f"获取统计信息失败: {e}")
            return {"status": "错误", "error": str(e)}
    
    def search_hybrid_with_bm25_text(
        self,
        collection_name,
        query_text=None,
        dense_vectors=None,
        limit=10,
        output_fields=None,
        dense_field="vector",
        dense_params=None,
        filter_expr: str | None = None,
        partition_names: List[str] | None = None,
    ):
        """
        使用 BM25 Function 的混合检索（支持直接传入文本）
        
        Args:
            collection_name: 集合名称
            query_text: 查询文本（用于 BM25）
            dense_vectors: 稠密向量（用于语义检索）
            limit: 返回结果数量
            output_fields: 输出字段
            dense_field: 稠密向量字段名
            dense_params: 稠密向量检索参数
        
        Returns:
            (error_code, error_message, results)
        """
        if not collection_name:
            return 1, f"Missing Params collection_name.", None
        if not query_text and not dense_vectors:
            return 1, f"Provide at least one of query_text or dense_vectors.", None
        
        try:
            reqs = []
            
            # BM25 文本检索请求
            if query_text:
                reqs.append(
                    AnnSearchRequest(
                        data=[query_text],  # 直接传入文本，BM25 Function 自动处理
                        anns_field="sparse",  # 使用 BM25 Function 生成的 sparse 字段
                        param={"metric_type": "BM25"},  # BM25 Function 必须使用 BM25 metric
                        limit=limit,
                    )
                )
            
            # 稠密向量检索请求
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
            
            # RRF 融合排序
            ranker = RRFRanker(k=60)
            
            try:
                # 记录混合检索参数，便于确认过滤是否生效
                self.logger.info(
                    "HybridSearch 调用: collection=%s, partition_names=%s, filter=%s, limit=%s, req_count=%s",
                    collection_name,
                    partition_names or "None",
                    filter_expr or "None",
                    limit,
                    len(reqs),
                )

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

                # 追加集合schema/索引/加载状态调试信息，便于定位过滤未生效问题
                try:
                    schema_info = None
                    if hasattr(self.milvus_ops.client, "describe_collection"):
                        schema_info = self.milvus_ops.client.describe_collection(collection_name=collection_name)
                    index_info = None
                    # if hasattr(self.milvus_ops.client, "describe_index"):
                    #     try:
                    #         # 兼容部分客户端需要 index_name 位置参数
                    #         index_info = self.milvus_ops.client.describe_index(
                    #             collection_name=collection_name,
                    #             index_name=None,
                    #         )
                    #     except TypeError:
                    #         # 回退：尝试不带index_name
                    #         index_info = self.milvus_ops.client.describe_index
                    #         (collection_name=collection_name)
                    if hasattr(self.milvus_ops.client, "list_indexes"):
                        index_info = self.milvus_ops.client.list_indexes(collection_name=collection_name)
                    load_state = None
                    if hasattr(self.milvus_ops.client, "get_load_state"):
                        load_state = self.milvus_ops.client.get_load_state(collection_name=collection_name)
                    self.logger.info(
                        "HybridSearch 集合状态: schema=%s, index=%s, load_state=%s",
                        schema_info if schema_info is not None else "N/A",
                        index_info if index_info is not None else "N/A",
                        load_state if load_state is not None else "N/A",
                    )
                except Exception as e:
                    self.logger.warning("HybridSearch 集合状态获取失败: %s", e)

                results = self.milvus_ops.client.hybrid_search(**hs_kwargs)
            except TypeError as e:
                raise e
            # 原兜底逻辑（已按要求注释）：hybrid_search 不支持 filter 时回退
            # except TypeError:
            #     self.logger.warning(
            #         "HybridSearch 不支持 filter 参数，过滤条件将被忽略；collection=%s, filter=%s",
            #         collection_name,
            #         filter_expr or "None",
            #     )
            #     results = self.milvus_ops.client.hybrid_search(
            #         collection_name=collection_name,
            #         reqs=reqs,
            #         ranker=ranker,
            #         limit=limit,
            #         output_fields=output_fields or [],
            #     )
            
            return 0, None, results
        except Exception as e:
            return 1, f"Hybrid search with BM25 text failed with error: {str(e)}", None

    def cleanup(self):
        """清理资源"""
        try:
            if self._milvus_alias in connections.list_connections():
                connections.disconnect(self._milvus_alias)
                self.logger.info("断开Milvus连接")
        except Exception as e:
            self.logger.warning(f"清理资源时出错: {e}")

# ========================================
# 全局实例管理和便捷函数
# ========================================

# 全局RAG核心服务实例（单例模式）
_rag_core_instance = None

def get_rag_core_instance() -> RAGCoreService:
    """
    获取RAG核心服务实例（单例模式）
    
    Returns:
        RAGCoreService: RAG核心服务实例
    """
    global _rag_core_instance
    if _rag_core_instance is None:
        _rag_core_instance = RAGCoreService()
    return _rag_core_instance

def initialize_rag_core_service(force_rebuild: bool = False) -> Dict[str, Any]:
    """
    初始化RAG核心服务的便捷函数
    
    Args:
        force_rebuild (bool): 是否强制重建知识库，默认False
        
    Returns:
        Dict[str, Any]: 初始化结果
    """
    try:
        # 获取RAG核心服务实例并初始化
        rag_core = get_rag_core_instance()
        rag_core.initialize(force_rebuild=force_rebuild)
        
        # 获取系统统计信息
        stats = rag_core.get_stats()
        
        # 返回成功结果
        return {
            "status": "成功",
            "message": "RAG核心服务初始化完成",
            "stats": stats
        }
        
    except Exception as e:
        # 使用根logger记录全局错误
        logger = LogManager.get_logger("RAG_Global")
        logger.error(f"RAG核心服务初始化失败: {e}")
        # 返回失败结果
        return {
            "status": "失败",
            "error": str(e)
        }

