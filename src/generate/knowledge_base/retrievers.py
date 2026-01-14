"""
检索器抽象层
基于self-chatchat的设计，提供多种检索策略
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Union
from pathlib import Path

from langchain.schema import Document

from src.log_set import LogManager
import logging


class BaseRetriever(ABC):
    """检索器基类"""
    
    def __init__(self, **kwargs):
        """初始化检索器"""
        self.config = kwargs
        # 初始化日志系统
        self.logger = LogManager.get_logger(self.__class__.__name__)
        
    @abstractmethod
    def search(self, query: str, top_k: int = 5, **kwargs) -> List[Document]:
        """
        检索相关文档
        
        Args:
            query: 查询文本
            top_k: 返回结果数量
            **kwargs: 其他参数
            
        Returns:
            List[Document]: 检索到的文档列表
        """
        pass
    
    @abstractmethod
    def add_documents(self, documents: List[Document], **kwargs) -> bool:
        """
        添加文档到检索器
        
        Args:
            documents: 文档列表
            **kwargs: 其他参数
            
        Returns:
            bool: 是否成功
        """
        pass
    
    @abstractmethod
    def delete_documents(self, document_ids: List[str], **kwargs) -> bool:
        """
        删除文档
        
        Args:
            document_ids: 文档ID列表
            **kwargs: 其他参数
            
        Returns:
            bool: 是否成功
        """
        pass


class MilvusRetriever(BaseRetriever):
    """Milvus向量检索器"""
    
    def __init__(self, collection_name: str, embeddings, milvus_ops, **kwargs):
        """
        初始化Milvus检索器
        
        Args:
            collection_name: 集合名称
            embeddings: Embedding模型
            milvus_ops: Milvus操作类实例
            **kwargs: 其他配置
        """
        super().__init__(**kwargs)
        self.collection_name = collection_name
        self.embeddings = embeddings
        self.milvus_ops = milvus_ops
        self.search_params = kwargs.get("search_params", {
            "metric_type": "COSINE",
            "params": {"nprobe": 10}
        })
        
        logging.info(f"初始化Milvus检索器，集合: {collection_name}")
    
    def search(self, query: str, top_k: int = 5, **kwargs) -> List[Document]:
        """
        使用Milvus进行向量检索
        
        Args:
            query: 查询文本
            top_k: 返回结果数量
            **kwargs: 其他参数
            
        Returns:
            List[Document]: 检索到的文档列表
        """
        try:
            # 生成查询向量
            query_vector = self.embeddings.embed_query(query)
            
            # 执行向量搜索
            search_results = self.milvus_ops.client.search(
                collection_name=self.collection_name,
                data=[query_vector],
                anns_field="vector",
                search_params=self.search_params,
                limit=top_k,
                output_fields=["meta_data"]
            )
            
            # 转换搜索结果
            documents = []
            for hits in search_results:
                for hit in hits:
                    meta_data = hit.entity.get("meta_data", {})
                    
                    # 重构文档内容
                    content = self._reconstruct_content(meta_data)
                    
                    # 添加检索分数
                    meta_data["retrieval_score"] = hit.distance
                    meta_data["retrieval_method"] = "milvus_vector"
                    
                    doc = Document(page_content=content, metadata=meta_data)
                    documents.append(doc)
            
            logging.info(f"Milvus检索完成，查询: {query[:50]}..., 结果数: {len(documents)}")
            return documents
            
        except Exception as e:
            logging.error(f"Milvus检索失败: {e}")
            return []
    
    def add_documents(self, documents: List[Document], **kwargs) -> bool:
        """
        添加文档到Milvus集合
        
        Args:
            documents: 文档列表
            **kwargs: 其他参数
            
        Returns:
            bool: 是否成功
        """
        try:
            if not documents:
                return True
            
            # 准备插入数据
            entities = []
            for doc in documents:
                # 生成向量
                vector = self.embeddings.embed_query(doc.page_content)
                
                # 构建实体
                entity = {
                    "vector": vector,
                    "status": True,
                    "demand_list_id": doc.metadata.get("demand_list_id", ""),
                    "meta_data": doc.metadata
                }
                entities.append(entity)
            
            # 批量插入
            error_code, error_msg = self.milvus_ops.create_entity(self.collection_name, entities)
            
            if error_code == 0:
                logging.info(f"成功添加 {len(documents)} 个文档到集合 {self.collection_name}")
                return True
            else:
                logging.error(f"添加文档失败: {error_msg}")
                return False
                
        except Exception as e:
            logging.error(f"添加文档到Milvus失败: {e}")
            return False
    
    def delete_documents(self, document_ids: List[str], **kwargs) -> bool:
        """
        从Milvus集合删除文档
        
        Args:
            document_ids: 文档ID列表
            **kwargs: 其他参数
            
        Returns:
            bool: 是否成功
        """
        try:
            # 构建删除条件
            filter_expr = f'id in {document_ids}'
            
            # 执行删除
            self.milvus_ops.client.delete(
                collection_name=self.collection_name,
                filter=filter_expr
            )
            
            logging.info(f"成功删除 {len(document_ids)} 个文档")
            return True
            
        except Exception as e:
            logging.error(f"删除文档失败: {e}")
            return False
    
    def _reconstruct_content(self, meta_data: Dict[str, Any]) -> str:
        """
        根据元数据重构文档内容
        
        Args:
            meta_data: 元数据字典
            
        Returns:
            str: 重构的文档内容
        """
        try:
            source_type = meta_data.get("source_type", "")
            
            if source_type == "general_knowledge":
                # 通用知识文档：尝试从元数据中提取有意义的内容
                content_parts = []
                
                # 提取标题类信息
                title_fields = ["title", "name", "file_name", "document_title"]
                for field in title_fields:
                    if field in meta_data and meta_data[field]:
                        content_parts.append(f"标题: {meta_data[field]}")
                        break
                
                # 提取分类信息
                category_fields = ["category", "domain", "classification"]
                for field in category_fields:
                    if field in meta_data and meta_data[field]:
                        content_parts.append(f"分类: {meta_data[field]}")
                        break
                
                # 提取内容摘要
                content_fields = ["content", "summary", "description", "abstract"]
                for field in content_fields:
                    if field in meta_data and meta_data[field]:
                        content_parts.append(f"内容: {meta_data[field]}")
                        break
                
                return " | ".join(content_parts) if content_parts else "通用知识文档"
            
            else:
                # 其他类型文档：使用原有逻辑
                content_parts = []
                
                # 根据不同类型重构内容
                if "point_name" in meta_data:
                    content_parts.append(f"测试点: {meta_data['point_name']}")
                if "case_name" in meta_data:
                    content_parts.append(f"用例: {meta_data['case_name']}")
                if "content" in meta_data:
                    content_parts.append(f"内容: {meta_data['content']}")
                
                return " | ".join(content_parts) if content_parts else "文档内容"
            
        except Exception as e:
            logging.warning(f"重构文档内容失败: {e}")
            return "文档内容重构失败"


class MultiCollectionRetriever(BaseRetriever):
    """多集合检索器"""
    
    def __init__(self, retrievers: List[BaseRetriever], **kwargs):
        """
        初始化多集合检索器
        
        Args:
            retrievers: 检索器列表
            **kwargs: 其他配置
        """
        super().__init__(**kwargs)
        self.retrievers = retrievers
        self.merge_strategy = kwargs.get("merge_strategy", "score_weighted")
        
        logging.info(f"初始化多集合检索器，包含 {len(retrievers)} 个检索器")
    
    def search(self, query: str, top_k: int = 5, **kwargs) -> List[Document]:
        """
        在多个集合中并行检索
        
        Args:
            query: 查询文本
            top_k: 总返回结果数量
            **kwargs: 其他参数
            
        Returns:
            List[Document]: 合并后的检索结果
        """
        try:
            all_results = []
            
            # 计算每个检索器的检索数量
            per_retriever_k = max(1, top_k // len(self.retrievers))
            
            # 并行检索所有集合
            for retriever in self.retrievers:
                try:
                    results = retriever.search(query, per_retriever_k * 2, **kwargs)  # 获取更多候选
                    all_results.extend(results)
                except Exception as e:
                    logging.warning(f"检索器 {type(retriever).__name__} 检索失败: {e}")
                    continue
            
            # 合并和排序结果
            merged_results = self._merge_results(all_results, top_k)
            
            logging.info(f"多集合检索完成，查询: {query[:50]}..., 结果数: {len(merged_results)}")
            return merged_results
            
        except Exception as e:
            logging.error(f"多集合检索失败: {e}")
            return []
    
    def add_documents(self, documents: List[Document], **kwargs) -> bool:
        """
        将文档添加到相应的检索器
        
        Args:
            documents: 文档列表
            **kwargs: 其他参数
            
        Returns:
            bool: 是否成功
        """
        try:
            # 根据文档类型分组
            grouped_docs = self._group_documents_by_type(documents)
            
            success_count = 0
            for retriever in self.retrievers:
                retriever_type = type(retriever).__name__
                if retriever_type in grouped_docs:
                    if retriever.add_documents(grouped_docs[retriever_type], **kwargs):
                        success_count += 1
            
            return success_count > 0
            
        except Exception as e:
            logging.error(f"添加文档到多集合失败: {e}")
            return False
    
    def delete_documents(self, document_ids: List[str], **kwargs) -> bool:
        """
        从所有检索器删除文档
        
        Args:
            document_ids: 文档ID列表
            **kwargs: 其他参数
            
        Returns:
            bool: 是否成功
        """
        try:
            success_count = 0
            for retriever in self.retrievers:
                try:
                    if retriever.delete_documents(document_ids, **kwargs):
                        success_count += 1
                except Exception as e:
                    logging.warning(f"检索器删除文档失败: {e}")
                    continue
            
            return success_count > 0
            
        except Exception as e:
            logging.error(f"从多集合删除文档失败: {e}")
            return False
    
    def _merge_results(self, results: List[Document], top_k: int) -> List[Document]:
        """
        合并多个检索器的结果
        
        Args:
            results: 所有检索结果
            top_k: 最终返回数量
            
        Returns:
            List[Document]: 合并后的结果
        """
        try:
            if self.merge_strategy == "score_weighted":
                # 按检索分数排序
                scored_results = []
                for doc in results:
                    score = doc.metadata.get("retrieval_score", 0.0)
                    scored_results.append((doc, score))
                
                # 按分数降序排序
                scored_results.sort(key=lambda x: x[1], reverse=True)
                
                # 去重（基于内容相似度）
                unique_results = []
                seen_contents = set()
                
                for doc, score in scored_results:
                    content_hash = hash(doc.page_content[:100])  # 使用前100字符作为去重依据
                    if content_hash not in seen_contents:
                        seen_contents.add(content_hash)
                        unique_results.append(doc)
                        if len(unique_results) >= top_k:
                            break
                
                return unique_results
            
            else:
                # 简单截取
                return results[:top_k]
            
        except Exception as e:
            logging.warning(f"合并检索结果失败: {e}")
            return results[:top_k]
    
    def _group_documents_by_type(self, documents: List[Document]) -> Dict[str, List[Document]]:
        """
        按文档类型分组
        
        Args:
            documents: 文档列表
            
        Returns:
            Dict[str, List[Document]]: 分组后的文档
        """
        grouped = {}
        
        for doc in documents:
            doc_type = doc.metadata.get("source_type", "unknown")
            retriever_type = self._get_retriever_type_for_doc(doc_type)
            
            if retriever_type not in grouped:
                grouped[retriever_type] = []
            grouped[retriever_type].append(doc)
        
        return grouped
    
    def _get_retriever_type_for_doc(self, doc_type: str) -> str:
        """
        根据文档类型确定检索器类型
        
        Args:
            doc_type: 文档类型
            
        Returns:
            str: 检索器类型
        """
        # 这里可以根据实际情况调整映射规则
        type_mapping = {
            "general_knowledge": "MilvusRetriever",
            "testpoint": "MilvusRetriever",
            "testcase": "MilvusRetriever",
            "demand": "MilvusRetriever"
        }
        
        return type_mapping.get(doc_type, "MilvusRetriever")


class EnsembleRetriever(BaseRetriever):
    """集成检索器，支持多种检索策略的组合"""
    
    def __init__(self, retrievers: List[BaseRetriever], weights: Optional[List[float]] = None, **kwargs):
        """
        初始化集成检索器
        
        Args:
            retrievers: 检索器列表
            weights: 权重列表，用于加权合并结果
            **kwargs: 其他配置
        """
        super().__init__(**kwargs)
        self.retrievers = retrievers
        self.weights = weights or [1.0] * len(retrievers)
        
        if len(self.weights) != len(self.retrievers):
            logging.warning("权重数量与检索器数量不匹配，使用默认权重")
            self.weights = [1.0] * len(retrievers)
        
        logging.info(f"初始化集成检索器，包含 {len(retrievers)} 个检索器")
    
    def search(self, query: str, top_k: int = 5, **kwargs) -> List[Document]:
        """
        使用多种策略检索并集成结果
        
        Args:
            query: 查询文本
            top_k: 返回结果数量
            **kwargs: 其他参数
            
        Returns:
            List[Document]: 集成后的检索结果
        """
        try:
            all_results = []
            
            # 使用每个检索器进行检索
            for i, retriever in enumerate(self.retrievers):
                try:
                    results = retriever.search(query, top_k * 2, **kwargs)  # 获取更多候选
                    
                    # 应用权重
                    weight = self.weights[i]
                    for doc in results:
                        original_score = doc.metadata.get("retrieval_score", 0.0)
                        doc.metadata["retrieval_score"] = original_score * weight
                        doc.metadata["retriever_type"] = type(retriever).__name__
                    
                    all_results.extend(results)
                    
                except Exception as e:
                    logging.warning(f"检索器 {type(retriever).__name__} 检索失败: {e}")
                    continue
            
            # 集成和排序结果
            final_results = self._ensemble_results(all_results, top_k)
            
            logging.info(f"集成检索完成，查询: {query[:50]}..., 结果数: {len(final_results)}")
            return final_results
            
        except Exception as e:
            logging.error(f"集成检索失败: {e}")
            return []
    
    def add_documents(self, documents: List[Document], **kwargs) -> bool:
        """添加文档到所有检索器"""
        success_count = 0
        for retriever in self.retrievers:
            try:
                if retriever.add_documents(documents, **kwargs):
                    success_count += 1
            except Exception as e:
                logging.warning(f"检索器添加文档失败: {e}")
                continue
        
        return success_count > 0
    
    def delete_documents(self, document_ids: List[str], **kwargs) -> bool:
        """从所有检索器删除文档"""
        success_count = 0
        for retriever in self.retrievers:
            try:
                if retriever.delete_documents(document_ids, **kwargs):
                    success_count += 1
            except Exception as e:
                logging.warning(f"检索器删除文档失败: {e}")
                continue
        
        return success_count > 0
    
    def _ensemble_results(self, results: List[Document], top_k: int) -> List[Document]:
        """
        集成多个检索器的结果
        
        Args:
            results: 所有检索结果
            top_k: 最终返回数量
            
        Returns:
            List[Document]: 集成后的结果
        """
        try:
            # 按检索分数排序
            scored_results = []
            for doc in results:
                score = doc.metadata.get("retrieval_score", 0.0)
                scored_results.append((doc, score))
            
            # 按分数降序排序
            scored_results.sort(key=lambda x: x[1], reverse=True)
            
            # 去重和选择最佳结果
            final_results = []
            seen_contents = set()
            
            for doc, score in scored_results:
                # 简单的内容去重
                content_signature = hash(doc.page_content[:200])
                if content_signature not in seen_contents:
                    seen_contents.add(content_signature)
                    final_results.append(doc)
                    if len(final_results) >= top_k:
                        break
            
            return final_results
            
        except Exception as e:
            logging.warning(f"集成检索结果失败: {e}")
            return results[:top_k]