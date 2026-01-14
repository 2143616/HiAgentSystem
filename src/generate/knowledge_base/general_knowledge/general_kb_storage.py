"""
通用知识向量库存储

负责将通用知识文档向量化并存储到Milvus向量库
使用独立的collection，避免与业务特定的知识混合
"""

from typing import List, Dict, Any, Optional
from datetime import datetime
import uuid

from langchain.schema import Document
from langchain_milvus import Milvus

import sys
import os

from src.log_set import LogManager
import logging

 

from ...utils.config_loader import get_database_config, get_local_embed_config
# 导入路径配置
from src.generate.utils.path_utils import GENERAL_KNOWLEDGE_DIR

from src.generate.utils.local_embedding_client import HttpEmbeddingClient


class GeneralKnowledgeStorage:
    """
    通用知识向量库存储
    
    主要功能：
    1. 创建独立的通用知识collection
    2. 文档向量化和存储
    3. 支持批量插入和更新
    4. 提供基础的检索接口
    """
    
    def __init__(
        self,
        collection_name: str = "TestKnowledge",
        rebuild: bool = False
    ):
        """
        初始化存储器
        
        Args:
            collection_name: 向量库collection名称
            rebuild: 是否重建collection
        """
        self.collection_name = collection_name
        
        # 加载配置
        self.db_config = get_database_config()
        self.embed_config = get_local_embed_config() or {}
        
        # 初始化向量库连接
        self.milvus_ops = None
        self.embeddings = None
        self.vector_store = None

        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("GeneralKnowledgeStorage 模块初始化...")
        
        try:
            self._init_components()
            if rebuild:
                self._rebuild_collection()
        except Exception as e:
            logging.error(f"初始化向量库组件失败: {e}")
            raise
    
    def _init_components(self):
        """初始化向量库组件"""
        # 初始化Milvus操作器 - 与rag_langchain.py保持一致的连接方式
        try:
            # 导入database的milvus操作类
            from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation
            # 创建配置化的数据库操作实例（复用rag_langchain.py的monkey patching技术）
            self.milvus_ops = self._create_milvus_ops()
            
            # 确保collection存在
            self._ensure_collection_exists()
            
            # 初始化embedding和向量存储
            self._init_embeddings_and_vectorstore()
            
            logging.info(f"Milvus连接成功")
        except Exception as e:
            logging.error(f"Milvus连接失败: {str(e)}")
            raise
    
    def _ensure_collection_exists(self):
        """确保collection存在，如果不存在则创建"""
        try:
            # 检查集合是否存在
            if not self.milvus_ops.client.has_collection(self.collection_name):
                logging.info(f"集合 {self.collection_name} 不存在，创建新集合")
                self._create_collection()
            else:
                logging.info(f"集合 {self.collection_name} 已存在")
        except Exception as e:
            logging.error(f"检查/创建集合失败: {e}")
            raise
    
    def _create_collection(self):
        """创建通用知识库集合"""
        try:
            # 定义字段结构（与create_collections.py中TestKnowledge_testpoint_eval3保持一致）
            field_list = [
                {"name": "id", "isPrimary": True},
                {"name": "vector", "isPrimary": False, "dim": 1024},
                {"name": "text", "isPrimary": False},            # BM25 文本字段
                {"name": "sparse", "isPrimary": False},          # 稀疏向量字段
                {"name": "status", "isPrimary": False},
                {"name": "meta_data", "isPrimary": False}
            ]
            
            # 调用milvus_ops创建集合
            error_code, error_msg = self.milvus_ops.create_collection(
                self.collection_name, 
                field_list
            )
            
            if error_code == 0:
                logging.info(f"成功创建集合: {self.collection_name}")
                return True
            else:
                raise Exception(f"创建集合失败: {error_msg}")
                
        except Exception as e:
            logging.error(f"创建集合失败: {e}")
            raise
    
    def _create_milvus_ops(self):
        """
        创建配置化的数据库操作实例 - 复用rag_langchain.py的实现
        """
        from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation
        
        # 保存原始的初始化方法
        original_init = Milvus_Collection_Opreation.__init__
        
        def patched_init(self_ops):
            try:
                from pymilvus import MilvusClient
                from src.log_set import LogManager
                
                # 初始化logger（修复"object has no attribute 'logger'"错误）
                self_ops.logger = LogManager.get_logger(self_ops.__class__.__name__)
                
                # 构建连接参数（使用与rag_langchain.py相同的方式）
                uri = f"http://{self.db_config['url']}"
                token = f"{self.db_config['token']}"
                db_name = self.db_config.get('db_name') 
                if db_name:
                    self_ops.client = MilvusClient(uri=uri, token=token, db_name=db_name)
                else:
                    self_ops.client = MilvusClient(uri=uri, token=token)
                
                self_ops.logger.info(f"milvus_ops连接成功: {uri}")
                
            except Exception as e:
                # 如果logger还未初始化，则使用print输出错误
                if hasattr(self_ops, 'logger'):
                    self_ops.logger.error(f"milvus_ops连接失败: {str(e)}")
                else:
                    print(f"milvus_ops连接失败: {str(e)}")
                raise
        
        # 执行monkey patching
        Milvus_Collection_Opreation.__init__ = patched_init
        ops = Milvus_Collection_Opreation()
        Milvus_Collection_Opreation.__init__ = original_init
        
        return ops
        
    def _init_embeddings_and_vectorstore(self):
        """初始化embedding和向量存储组件"""        
        cfg = self.embed_config or {}
        service_url = str(cfg.get("url") or "").strip()
        if not service_url:
            raise RuntimeError("配置缺失: local_embedding.url")
        self.embeddings = HttpEmbeddingClient(service_url)
        logging.info("使用embedding服务: %s", service_url)
        
        # 跳过 LangChain Milvus 向量库初始化，避免额外连接尝试；仅使用 milvus_ops 进行入库
        self.vector_store = None
        logging.info(f"已初始化embedding服务，跳过LangChain Milvus初始化（使用 MilvusClient 直连） - Collection: {self.collection_name}")
    
    def _rebuild_collection(self):
        """重建collection"""
        try:
            # 删除现有collection
            if self.milvus_ops.client.has_collection(self.collection_name):
                self.milvus_ops.client.drop_collection(self.collection_name)
                logging.info(f"已删除现有collection: {self.collection_name}")
            
            # 创建新collection将在第一次插入数据时自动完成
            logging.info(f"已准备重建collection: {self.collection_name}")
            
        except Exception as e:
            logging.error(f"重建collection失败: {e}")
            raise
    
    def store_documents(self, documents: List[Document]) -> Dict[str, Any]:
        """
        存储文档到向量库
        
        Args:
            documents: 文档列表
            
        Returns:
            Dict[str, Any]: 存储结果统计
        """
        if not documents:
            logging.warning("文档列表为空，跳过存储")
            return {"status": "skipped", "count": 0}
        
        try:
            # 直接复用rag_langchain.py的插入方法
            logging.info("复用rag_langchain.py的插入方法...")
            inserted_count = self._insert_documents_using_rag_method(documents)
            
            result = {
                "status": "success",
                "count": inserted_count,
                "requested_count": len(documents),
                "collection_name": self.collection_name,
                "timestamp": datetime.now().isoformat()
            }
            
            logging.info(f"成功存储 {inserted_count}/{len(documents)} 个文档到 {self.collection_name}")
            return result
            
        except Exception as e:
            logging.error(f"存储文档失败: {e}")
            result = {
                "status": "error",
                "count": 0,
                "error": str(e),
                "collection_name": self.collection_name,
                "timestamp": datetime.now().isoformat()
            }
            return result
    
    def _insert_documents_using_rag_method(self, documents: List[Document]) -> int:
        """
        使用rag_langchain.py的插入方法 - 直接复用而不是重写
        
        Args:
            documents: 文档列表
        """
        try:
            # 直接复用当前实例（已初始化 embeddings 与 milvus_ops）
            rag_instance = self
            
            # 为通用知识构建简单的metadata - 参考rag_langchain.py模式
            for doc in documents:
                # 从source路径提取文档名称
                source_path = doc.metadata.get("source_file", "")
                if source_path:
                    # 提取文件名（不含路径和扩展名）
                    import os
                    knowledge_name = os.path.splitext(os.path.basename(source_path))[0]
                else:
                    knowledge_name = "未知文档"
                
                # 简单的metadata结构，参考rag_langchain.py的testpoint模式
                doc.metadata = {
                    "knowledge_name": knowledge_name,  # 自动填写：文档名称
                    "knowledge_type": "通用知识",  # 默认类别，可以根据需要修改
                    "content": doc.page_content,  # 知识内容
                    "created_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "updated_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "source": source_path,
                    "source_type": "general_knowledge"
                }
            
            # 复用rag_langchain.py的插入逻辑，但需要适配通用知识的字段结构
            inserted_count = self._insert_general_knowledge_documents(rag_instance, documents)
            return inserted_count
        except Exception as e:
            logging.error(f"复用RAG插入方法失败: {e}")
            raise
    
    def _insert_general_knowledge_documents(self, rag_instance, documents: List[Document]) -> int:
        """
        适配通用知识的插入逻辑 - 复用RAG的核心方法但简化字段结构
        
        Args:
            rag_instance: TestPointRAG实例
            documents: 文档列表
        """
        try:
            logging.info(f"准备插入 {len(documents)} 个文档到集合 {self.collection_name}")
                        
            # 复用去重逻辑
            filtered_docs = self._filter_duplicate_documents_via_rag(rag_instance, documents)
            if not filtered_docs:
                logging.info(f"集合 {self.collection_name} 中所有文档都已存在，跳过插入")
                return 0
            
            logging.info(f"集合 {self.collection_name} 去重后需要插入 {len(filtered_docs)} 个文档")
            
            # 准备插入数据 - 使用通用知识的字段结构
            entities = []
            for i, doc in enumerate(filtered_docs):
                # 生成embedding向量
                vector = rag_instance.embeddings.embed_query(doc.page_content)

                entity = {
                    "id": uuid.uuid4().hex,
                    "vector": vector,
                    "text": doc.page_content,  # 添加文本字段
                    "sparse": {},  # 添加稀疏向量字段（可以为空）
                    "status": True,  # 默认激活状态
                    "meta_data": doc.metadata  # 原始metadata作为JSON存储
                }
                entities.append(entity)
            
            # 使用milvus_ops批量插入 - 与rag_langchain.py完全相同的方式
            error_code, error_msg = rag_instance.milvus_ops.create_entity(self.collection_name, entities)
            
            if error_code != 0:
                raise Exception(f"milvus插入到集合{self.collection_name}失败: {error_msg}")
            
            logging.info(f"成功插入{len(entities)}个实体到集合{self.collection_name}")
            return len(entities)
            
            # 说明：不再混用 ORM 风格的 Collection.flush()，以避免与 MilvusClient 释放顺序冲突
            
        except Exception as e:
            logging.error(f"插入通用知识文档失败: {e}")
            raise
    
    def _collection_has_sufficient_data_via_rag(self, rag_instance) -> bool:
        """
        通过RAG实例检查集合数据充足性 - 复用RAG的逻辑
        """
        try:
            # 直接调用RAG实例的私有方法，传入我们的collection名称
            return rag_instance._collection_has_sufficient_data(self.collection_name)
        except Exception as e:
            logging.warning(f"检查集合 {self.collection_name} 数据量失败: {e}")
            return False
    
    def _filter_duplicate_documents_via_rag(self, rag_instance, documents: List[Document]) -> List[Document]:
        """
        通过RAG实例进行文档去重 - 复用RAG的逻辑但适配通用知识
        """
        try:
            # 检查集合是否存在
            if not rag_instance.milvus_ops.client.has_collection(self.collection_name):
                logging.info(f"集合 {self.collection_name} 不存在，无需去重")
                return documents
            
            # 获取现有数据的标识符（简化版 - 只使用source）
            existing_identifiers = set()
            
            try:
                # 查询现有数据
                results = rag_instance.milvus_ops.client.query(
                    collection_name=self.collection_name,
                    filter_="meta_data.source_type == 'general_knowledge'",
                    output_fields=["meta_data"],
                    limit=10000
                )
            
                for result in results:
                    meta_data = result.get("meta_data", {})
                    source = meta_data.get("source", "")
                    if source:
                        existing_identifiers.add(source)
                
                logging.info(f"集合 {self.collection_name} 中发现 {len(existing_identifiers)} 个现有数据标识符")
                
            except Exception as e:
                logging.warning(f"查询集合 {self.collection_name} 现有数据失败: {e}")
                return documents
            
            # 过滤重复文档（简化版 - 只使用source）
            filtered_docs = []
            for doc in documents:
                source = doc.metadata.get("source", "")
                
                if source not in existing_identifiers:
                    filtered_docs.append(doc)
                else:
                    logging.debug(f"跳过重复文档: {source}")
            
            logging.info(f"集合 {self.collection_name} 去重结果: 原始 {len(documents)} 个 -> 过滤后 {len(filtered_docs)} 个")
            return filtered_docs
            
        except Exception as e:
            logging.error(f"文档去重失败: {e}")
            return documents
    
    def search_similar_documents(
        self, 
        query: str, 
        k: int = 5,
        score_threshold: float = 0.5
    ) -> List[Document]:
        """
        搜索相似文档
        
        Args:
            query: 查询文本
            k: 返回文档数量
            score_threshold: 相似度阈值
            
        Returns:
            List[Document]: 相似文档列表
        """
        try:
            # 使用向量存储的相似性搜索
            docs = self.vector_store.similarity_search_with_score(
                query=query,
                k=k
            )
            
            # 过滤低于阈值的结果
            filtered_docs = [
                doc for doc, score in docs 
                if score >= score_threshold
            ]
            
            logging.info(f"搜索完成，返回 {len(filtered_docs)} 个相关文档")
            return filtered_docs
            
        except Exception as e:
            logging.error(f"搜索失败: {e}")
            return []
    
    def get_collection_stats(self) -> Dict[str, Any]:
        """
        获取collection统计信息
        
        Returns:
            Dict[str, Any]: 统计信息
        """
        try:
            if not self.milvus_ops.client.has_collection(self.collection_name):
                return {"status": "not_found", "collection_name": self.collection_name}
            
            try:
                # 真实返回行数
                stats_raw = self.milvus_ops.client.get_collection_stats(self.collection_name)
                row_count = stats_raw.get('row_count', 'unknown')
            except Exception as e:
                logging.warning(f"获取集合行数失败: {e}")
                row_count = 'unknown'
            try:
                collection_info = self.milvus_ops.client.describe_collection(self.collection_name)
                description = collection_info.get('description', '通用知识库')
            except Exception:
                description = '通用知识库'
            stats = {
                "status": "exists",
                "collection_name": self.collection_name,
                "num_entities": row_count,
                "description": description,
                "uri": f"http://{self.db_config['url']}",
                "db_name": self.db_config.get('db_name')
            }
            return stats
            
        except Exception as e:
            logging.error(f"获取collection统计信息失败: {e}")
            return {"status": "error", "error": str(e)}
    
    def delete_collection(self) -> bool:
        """
        删除collection
        
        Returns:
            bool: 删除是否成功
        """
        try:
            if self.milvus_ops.client.has_collection(self.collection_name):
                self.milvus_ops.client.drop_collection(self.collection_name)
                logging.info(f"成功删除collection: {self.collection_name}")
                return True
            else:
                logging.warning(f"Collection不存在: {self.collection_name}")
                return True
                
        except Exception as e:
            logging.error(f"删除collection失败: {e}")
            return False

    def close(self) -> None:
        """
        显式释放底层资源，避免 Python 退出阶段的原生库析构导致段错误。
        """
        try:
            # langchain_milvus 的 Milvus 向量库不需要显式 close，这里置空以便 GC
            self.vector_store = None
        except Exception:
            pass
        try:
            # milvus_ops.client 由 pymilvus.MilvusClient 提供，显式关闭
            client = getattr(self.milvus_ops, 'client', None)
            if client is not None:
                # MilvusClient 在 2.3+ 支持 close()
                close_fn = getattr(client, 'close', None)
                if callable(close_fn):
                    close_fn()
        except Exception as e:
            logging.warning(f"关闭 MilvusClient 失败: {e}")


def process_and_store_general_knowledge(
    chunk_size: int = 200,
    chunk_overlap: int = 20,
    collection_name: str = "TestKnowledge",
    rebuild: bool = False,
    general_knowledge_dir: Optional[str] = None,
    enable_desensitization: bool = False
) -> Dict[str, Any]:
    """
    处理并存储通用知识的完整流程
    
    Args:
        chunk_size: 文本块大小
        chunk_overlap: 文本块重叠大小
        collection_name: 向量库collection名称
        rebuild: 是否重建collection
        general_knowledge_dir: 通用知识目录路径，如果为None则使用默认配置路径
        enable_desensitization: 是否启用数据脱敏
        
    Returns:
        Dict[str, Any]: 处理结果
    """
    from general_kb_processor import GeneralKnowledgeProcessor
    
    try:
        # 1. 处理文档
        logging.info("开始处理通用知识文档...")
        processor = GeneralKnowledgeProcessor(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            enable_title_enhance=True,
            enable_desensitization=enable_desensitization  # 添加脱敏参数
        )
        documents = processor.process_general_knowledge_directory(general_knowledge_dir)
        
        # 2. 存储到向量库
        logging.info("开始存储到向量库...")
        storage = GeneralKnowledgeStorage(
            collection_name=collection_name,
            rebuild=rebuild
        )
        try:
            storage_result = storage.store_documents(documents)
            # 3. 获取最终统计
            collection_stats = storage.get_collection_stats()
        finally:
            # 显式关闭，避免退出阶段崩溃
            try:
                storage.close()
            except Exception:
                pass
        
        result = {
            "status": "success",
            "processing": {
                "documents_processed": len(documents),
                "chunk_size": chunk_size,
                "chunk_overlap": chunk_overlap,
                "desensitization_enabled": enable_desensitization  # 添加脱敏状态到结果
            },
            "storage": storage_result,
            "collection_stats": collection_stats,
            "timestamp": datetime.now().isoformat()
        }
        
        logging.info("通用知识处理和存储完成")
        return result
        
    except Exception as e:
        logging.error(f"通用知识处理失败: {e}")
        return {
            "status": "error",
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }


if __name__ == "__main__":
    """
    测试代码示例
    """
    # 配置日志
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    try:
        # 执行完整的处理和存储流程
        result = process_and_store_general_knowledge(
            chunk_size=200,
            chunk_overlap=20,
            collection_name="general_knowledge_test",
            rebuild=True
        )
        
        print("\n=== 处理结果 ===")
        print(f"状态: {result['status']}")
        if result['status'] == 'success':
            print(f"处理文档数: {result['processing']['documents_processed']}")
            print(f"存储文档数: {result['storage']['count']}")
            print(f"Collection: {result['collection_stats']['collection_name']}")
            print(f"实体数量: {result['collection_stats'].get('num_entities', 'N/A')}")
        else:
            print(f"错误: {result.get('error', 'Unknown error')}")
    
    except Exception as e:
        print(f"测试失败: {e}")