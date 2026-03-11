"""
RAG测试用例生成模块
"""

import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
import yaml
import os
import re
from openai import OpenAI
from langchain.schema import Document

# 导入RAG核心服务
from src.rag_service.rag_langchain import get_rag_core_instance, initialize_rag_core_service
from .generate_testcase import ItemCase, generate_testcase as original_generate_testcase

from .utils.config_loader import get_LLM_config

# 项目日志管理器
from src.log_set import LogManager
logger = LogManager.get_logger(__name__)

# 获取LLM配置（统一由配置加载器读取）
llm_config = get_LLM_config()
API_KEY = llm_config.get('api_key', '')
MODEL_GENERATE_TESTCASE = llm_config.get('model_name', '')
URL_TESTCASE = llm_config.get('url', '') + '/chat/completions'

# 导入配置文件
from src.config.generate_rag_config import (
    RERANK_CONFIG,
    validate_rerank_config,
    TESTCASE_KNOWLEDGE_BASE_CONFIG,
    TESTCASE_GENERATION_CONFIG,
)

from src.prompts.testcase_rag_prompt import (
    TESTCASE_RAG_PROMPT_TEMPLATE,
    TESTCASE_RAG_FALLBACK_TEMPLATE,
    TESTCASE_SYSTEM_PROMPT,
    TESTCASE_FEWSHOT_MESSAGES,
    TESTCASE_RAG_PROMPT_REGENERATE_TEMPLATE,
    TESTCASE_RAG_FALLBACK_REGENERATE_TEMPLATE,
    TESTCASE_FEWSHOT_MESSAGES_REGENERATE,
    make_testcase_schema
)

def safe_parse_llm_json(text: str) -> Dict[str, Any]:
    if not isinstance(text, str):
        raise ValueError("LLM返回内容不是字符串")
    candidate = text
    block = re.search(r"```json(.*?)```", candidate, re.DOTALL | re.IGNORECASE)
    if block:
        candidate = block.group(1).strip()
    else:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start:end + 1].strip()
        else:
            candidate = candidate.strip()
    candidate = candidate.replace("True", "true").replace("False", "false").replace("None", "null")
    return json.loads(candidate)


def _generate_specific_error_message(error: Exception) -> str:
    return str(error) if error is not None else "未知错误"


class ItemCaseRAG(BaseModel):
    """RAG增强的测试用例参数模型"""
    test_point_id: Optional[str] = ""
    demand_list_id: Optional[str] = ""
    demand_list_description: Optional[str] = ""
    sys_name: Optional[str] = ""
    func_module: Optional[str] = ""
    func_module_desc: Optional[str] = ""
    prompt: str = Field(
        # default="测试点：票据类型为【截留支票】时，支取方式选择现金，输入正确的票据号码、16位支付密码、付款人账号和付款人名称，交易成功。",
        # description="测试点描述", 
        max_length=500
    )
    testcase_max_number: Optional[int] = Field(default=10, description="生成测试用例数量")
    use_rag: bool = Field(True, description="是否使用RAG增强")
    use_memory: Optional[bool] = Field(default=True, description="是否使用记忆模块")
    dialog_id: Optional[str] = Field(default="", description="会话主键ID，use_memory为true时必须")
    dialog_list: Optional[list] = Field(
        default=[], 
        description="最近对话列表，use_memory为true时必须，每个元素包含role和content字段",
        example=[
            {"role": "user", "content": "用户输入"}, 
            {"role": "assistant", "content": "助手回复"}
        ]
    )
    mode: Optional[int] = Field(default=0, description="是否重新生成：0=初始生成，1=部分生成，2=全部重新生成")
    last_test_case_name: Optional[str] = Field(default="", description="上次测试用例名称")


class TestCaseRAG:
    """
    测试用例RAG服务类
    提供测试用例生成的RAG增强功能
    """
    
    def __init__(self):
        """初始化测试用例RAG服务"""
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self._initialized = False
        self.logger.info("初始化TestCaseRAG")
    
    def _build_enhanced_query_for_testcase(self, query: str) -> str:
        """
        为测试用例生成构建增强查询
        
        Args:
            query: 原始查询
            
        Returns:
            str: 增强后的查询
        """
        return f"{query} 你可以根据召回文本的功能描述或参考召回的相关测试用例，生成测试用例。"
    
    def initialize(self):
        """初始化服务"""
        try:
            self.logger.info("开始初始化测试用例RAG服务...")
            
            # 获取RAG核心服务实例
            self.rag_core = get_rag_core_instance()
            
            # 检查RAG核心服务是否已初始化
            if not self.rag_core._initialized:
                self.logger.warning("RAG核心服务未初始化，尝试初始化...")
                self.rag_core.initialize()
            
            self._initialized = True
            self.logger.info("测试用例RAG服务初始化完成")
            
        except Exception as e:
            self.logger.error(f"测试用例RAG服务初始化失败: {e}", exc_info=True)
            raise
    
    def generate_testcase(self, itemcase: ItemCaseRAG) -> Dict[str, Any]:
        """
        生成测试用例的核心方法
        
        执行完整的RAG流程：检索 -> 增强 -> 生成
        """
        if not self._initialized:
            raise ValueError("TestCaseRAG未初始化")
        
        try:
            # 构建语义查询
            query = f"{itemcase.prompt}"
            
            # 使用RAG核心服务执行语义检索
            retrieved_docs = []
            search_results = []
            demand_list_id_str = ""
            
            try:
                # 从配置中获取测试用例生成的集合名称
                collection_names = TESTCASE_KNOWLEDGE_BASE_CONFIG["collections"]
                top_k = TESTCASE_KNOWLEDGE_BASE_CONFIG["retrieval_config"]["top_k"]
                demand_list_id_val = getattr(itemcase, "demand_list_id", None)
                demand_list_id_str = str(demand_list_id_val).strip() if demand_list_id_val is not None else ""
                demand_name_path = None

                if demand_list_id_str:
                    demand_collections: List[str] = []
                    other_collections: List[str] = []
                    for collection in (collection_names or []):
                        source_type = None
                        try:
                            sample = self.rag_core.milvus_ops.client.query(
                                collection_name=collection,
                                filter_="",
                                output_fields=["meta_data"],
                                limit=1
                            )
                            if sample:
                                meta = sample[0].get("meta_data") or {}
                                if isinstance(meta, str):
                                    try:
                                        meta = json.loads(meta)
                                    except Exception:
                                        meta = {}
                                if isinstance(meta, dict):
                                    source_type = meta.get("source_type")
                        except Exception:
                            source_type = None
                        if source_type == "demand_chunks":
                            demand_collections.append(collection)
                        else:
                            other_collections.append(collection)

                    search_results = []
                    if demand_collections:
                        demand_hits = self._search_demand_by_id(
                            demand_list_id=demand_list_id_str,
                            collection_names=demand_collections,
                            top_k=top_k
                        )
                        search_results.extend(demand_hits)
                        for _doc in demand_hits:
                            meta_tmp = _doc.get("metadata") or {}
                            if isinstance(meta_tmp, dict) and str(meta_tmp.get("demand_list_id", "")).strip() == demand_list_id_str:
                                demand_name_path = meta_tmp.get("name_path")
                                if demand_name_path:
                                    break

                    if other_collections:
                        _orig_rerank_enabled = bool(RERANK_CONFIG.get("enabled", False))
                        RERANK_CONFIG["enabled"] = False
                        try:
                            search_results.extend(
                                self.rag_core.search_knowledge(
                                    query,
                                    top_k=top_k,
                                    collection_names=other_collections,
                                )
                            )
                        finally:
                            RERANK_CONFIG["enabled"] = _orig_rerank_enabled

                    rerank_enabled = (
                        bool(getattr(self.rag_core, "rerank_available", False))
                        and bool(RERANK_CONFIG.get("enabled", False))
                        and (
                            getattr(self.rag_core, "rerank_model", None) is not None
                            or (bool(getattr(self.rag_core, "use_rerank_service", False)) and getattr(self.rag_core, "rerank_service", None))
                        )
                    )
                    if rerank_enabled and search_results:
                        candidates: List[tuple] = []
                        for r in search_results:
                            meta = r.get("metadata") or {}
                            if isinstance(meta, str):
                                try:
                                    meta = json.loads(meta)
                                except Exception:
                                    meta = {}
                            doc = Document(
                                page_content=r.get("content", "") or "",
                                metadata=meta if isinstance(meta, dict) else {},
                            )
                            candidates.append((doc, float(r.get("similarity_score", 0.0) or 0.0)))

                        if demand_name_path:
                            rerank_query = f"检索{demand_name_path}的功能描述、该功能相关的测试案例作为参考示例。{query}"
                        else:
                            rerank_query = f"检索下列测试点相关的功能描述、测试案例作为参考示例。{query}"

                        reranked = self.rag_core._apply_rerank(query, candidates, rerank_query=rerank_query)
                        search_results = []
                        for item in reranked:
                            if len(item) == 3:
                                doc_obj, sim_score, rr_score = item
                            else:
                                doc_obj, sim_score = item
                                rr_score = None
                            search_results.append({
                                "content": getattr(doc_obj, "page_content", "") or "",
                                "metadata": getattr(doc_obj, "metadata", {}) or {},
                                "similarity_score": sim_score,
                                "rerank_score": rr_score,
                            })
                else:
                    rerank_query = self._build_enhanced_query_for_testcase(query)
                    search_results = self.rag_core.search_knowledge(
                        query,
                        top_k=top_k,
                        collection_names=collection_names,
                        rerank_query=rerank_query,
                    )
                
                # 转换搜索结果格式
                for result in search_results:
                    retrieved_docs.append({
                        "content": result["content"],
                        "metadata": result["metadata"],
                        "similarity_score": result.get("similarity_score", 0),
                        "rerank_score": result.get("rerank_score")
                    })
                
                # 打印调试信息
                self.logger.info(f"[GenerateTestcaseRAG] 测试用例召回查询: {query}")
                self.logger.info(f"[GenerateTestcaseRAG] 测试用例召回文档数量: {len(retrieved_docs)}")
                
                for i, doc in enumerate(retrieved_docs):
                    similarity_score = doc.get("similarity_score", 0)
                    rerank_score = doc.get("rerank_score", None)
                    content = doc.get("content", "")
                    if rerank_score is not None:
                        self.logger.info(f"[GenerateTestcaseRAG] 召回文档{i+1} [相似度: {similarity_score:.4f}, Rerank: {rerank_score:.4f}]: {content[:200]}...")
                    else:
                        self.logger.info(f"[GenerateTestcaseRAG] 召回文档{i+1} [相似度: {similarity_score:.4f}]: {content[:200]}...")
                
            except Exception as e:
                self.logger.warning(f"知识库搜索失败: {e}", exc_info=True)
                search_results = []
            
            # 对召回结果进行去重：按 (data_id, name_path, content 片段) 作为唯一键
            try:
                before_cnt = len(retrieved_docs)
                seen_keys = set()
                unique_docs = []
                for doc in retrieved_docs or []:
                    content = (doc.get("content") or "") if isinstance(doc, dict) else ""
                    # 仅基于内容进行去重：对 content 做简单规范化（压缩空白）
                    norm_content = " ".join(str(content).split())
                    key = norm_content
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    unique_docs.append(doc)
                if len(unique_docs) < before_cnt:
                    self.logger.info("[GenerateTestcaseRAG] 召回去重: %d -> %d", before_cnt, len(unique_docs))
                retrieved_docs = unique_docs
            except Exception as e:
                self.logger.warning("召回结果去重失败: %s", str(e), exc_info=True)
            
            # 评估检索质量
            has_context = len(retrieved_docs) > 0
            
            # 选择生成策略和构建提示
            mode_val = int(getattr(itemcase, "mode", 0) or 0)
            last_name = str(getattr(itemcase, "last_test_case_name", "") or "")
            use_regenerate = bool(mode_val in (1, 2) and last_name.strip())
            method_used = ""
            if has_context:
                # 有高质量的知识库内容，使用RAG增强模式
                context = "\n".join([f"---条目{i+1}---\n{doc['content']}" for i, doc in enumerate(retrieved_docs)])

                full_prompt = self._update_prompt_testcase_rag(
                    sys_name=(getattr(itemcase, "sys_name", "") or ""),
                    func_module=(getattr(itemcase, "func_module", "") or ""),
                    func_module_desc=(getattr(itemcase, "func_module_desc", "") or ""),
                    demand_list_description=(getattr(itemcase, "demand_list_description", "") or ""),
                    prompt=(getattr(itemcase, "prompt", "") or ""),
                    testcase_format="",  # 简化处理
                    template=(TESTCASE_RAG_PROMPT_REGENERATE_TEMPLATE if use_regenerate else TESTCASE_RAG_PROMPT_TEMPLATE),
                    context=context
                )
                if use_regenerate:
                    full_prompt = full_prompt.replace("{6}", last_name)
                method_used = "RAG增强"
                self.logger.info(f"使用RAG增强模式，检索到{len(retrieved_docs)}个相关文档")
            else:
                # 没有有效的知识库内容，使用示例模式
                full_prompt = self._update_prompt_testcase_rag(
                    sys_name=(getattr(itemcase, "sys_name", "") or ""),
                    func_module=(getattr(itemcase, "func_module", "") or ""),
                    func_module_desc=(getattr(itemcase, "func_module_desc", "") or ""),
                    demand_list_description=(getattr(itemcase, "demand_list_description", "") or ""),
                    prompt=(getattr(itemcase, "prompt", "") or ""),
                    testcase_format="",  # 简化处理
                    template=(TESTCASE_RAG_FALLBACK_REGENERATE_TEMPLATE if use_regenerate else TESTCASE_RAG_FALLBACK_TEMPLATE)
                )
                if use_regenerate:
                    full_prompt = full_prompt.replace("{6}", last_name)
                method_used = "示例模式"
                self.logger.info("知识库无相关内容，使用示例模式生成")
            
            # 调用LLM生成测试用例
            test_case_name, test_case_type, test_case_precondition, test_case_steps = self._call_llm(full_prompt, use_regenerate_fewshot=use_regenerate)
            if use_regenerate and test_case_name and test_case_name.strip() == last_name.strip():
                test_case_name, test_case_type, test_case_precondition, test_case_steps = self._call_llm(
                    full_prompt + "\n请确保 testCaseName 与上次不同。",
                    use_regenerate_fewshot=True
                )
            
            # 构建返回结果
            sanitized_retrieved_docs = []
            for doc in retrieved_docs:
                if isinstance(doc, dict):
                    doc_copy = dict(doc)
                    doc_copy.pop("rerank_score", None)  # 隐藏rerank分数
                    sanitized_retrieved_docs.append(doc_copy)
                else:
                    sanitized_retrieved_docs.append(doc)
            
            result = {
                "code": "000000",
                "success": True,
                "message": "success",
                "time_stamp": datetime.now().isoformat(timespec='seconds'),
                "data": {
                    "test_point_id": itemcase.test_point_id,
                    "demand_list_id": itemcase.demand_list_id,
                    "test_case_name": test_case_name,
                    "precondition": test_case_precondition,
                    "test_case_type": test_case_type,
                    "test_case_steps": test_case_steps,
                    "retrieved_count": len(retrieved_docs),
                    "retrieved_docs": sanitized_retrieved_docs
                }
            }
            
            return result
            
        except Exception as e:
            self.logger.error(f"生成测试用例失败: {e}", exc_info=True)
            error_message = _generate_specific_error_message(e)
            return {
                "code": "100001",
                "success": False,
                "data": "",
                "method": "错误",
                "message": error_message,
                "query": itemcase.prompt,
                "retrieved_count": 0,
                "retrieved_docs": []
            }
    
    def _search_demand_by_id(self, demand_list_id: str, collection_names: list, top_k: int) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        if not demand_list_id:
            return results

        demand_image_collections = TESTCASE_KNOWLEDGE_BASE_CONFIG.get("collection_image", []) or []
        merged_collections = []
        seen = set()
        for c in (collection_names or []) + demand_image_collections:
            if c and c not in seen:
                merged_collections.append(c)
                seen.add(c)

        for collection in merged_collections:
            try:
                query_filter = f"demand_list_id == '{demand_list_id}'"
                raw = self.rag_core.milvus_ops.client.query(
                    collection_name=collection,
                    filter=query_filter,
                    output_fields=["text", "meta_data", "demand_list_id"],
                    limit=top_k
                )
            except Exception:
                continue

            for hit in raw or []:
                meta = hit.get("meta_data", {}) or {}
                results.append({
                    "content": hit.get("text", "") or "",
                    "metadata": meta if isinstance(meta, dict) else {},
                    "similarity_score": 1.0,
                    "rerank_score": None
                })
        return results[:top_k]

    def _update_prompt_testcase_rag(self, sys_name: str, func_module: str, func_module_desc: str,
                                   demand_list_description: str, prompt: str, testcase_format: str, template: str, context: str = None) -> str:
        """构建测试用例RAG提示词"""
        parts = []
        if demand_list_description:
            parts.append(f"需求描述或功能路径如下：{demand_list_description}。可以作为编写用例步骤的路径参考。")
        if func_module_desc:
            parts.append(f"功能模块描述如下：{func_module_desc}")
        desc_part = "\n".join([p for p in parts if p]).strip()
        
        # 替换模板参数
        prompts_new = template.replace('{0}', sys_name or "") \
            .replace('{1}', func_module or "") \
            .replace('{2}', desc_part) \
            .replace('{3}', str(testcase_format)) \
            .replace('{4}', prompt)
        
        # 如果是RAG模式，替换context
        if context is not None:
            prompts_new = prompts_new.replace('{context}', context)
        
        return prompts_new
    
    def _call_llm(self, prompt: str, use_regenerate_fewshot: bool = False) -> tuple:
        """调用LLM生成测试用例"""
        # 使用配置文件中的历史消息作为few-shot示例?
        # messages = (TESTCASE_FEWSHOT_MESSAGES_REGENERATE if use_regenerate_fewshot else TESTCASE_FEWSHOT_MESSAGES).copy()
        messages=TESTCASE_SYSTEM_PROMPT.copy()
        messages.append({'role': 'user', 'content': prompt})

        base_url = (llm_config or {}).get('url', '')
        print(f"[GenerateTestcaseRAG] 发送LLM请求: url={base_url}, model={MODEL_GENERATE_TESTCASE}")
        self.logger.info("[GenerateTestcaseRAG] 发送LLM请求: url=%s, model=%s", base_url, MODEL_GENERATE_TESTCASE)
        try:
            client = OpenAI(api_key=API_KEY, base_url=base_url)
            completion = client.chat.completions.create(
                model=MODEL_GENERATE_TESTCASE,
                temperature=0.0,
                max_tokens=4096,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "TestCase",
                        "schema": make_testcase_schema()
                    }
                },
                messages=messages
            )
            print(f"[GenerateTestcaseRAG] 请求提示词: {messages}")
            self.logger.info(f"[GenerateTestcaseRAG] 请求提示词: {messages}")
            rst = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
            print(f"[GenerateTestcaseRAG] 响应结果: {completion.model_dump_json()}")
            self.logger.info(f"[GenerateTestcaseRAG] model back: {rst}")
        except Exception as e:
            self.logger.error("[GenerateTestcaseRAG] LLM调用失败: %s", str(e), exc_info=True)
            raise

        try:
            ll = safe_parse_llm_json(rst)
        except Exception:
            ll = json.loads(rst)
        
        # 归一化字段与步骤键名为: test_case_name/precondition/test_case_type/test_case_steps(step_name/idx/step_description/step_result)
        norm_steps = []
        steps_data = ll.get('test_case_steps', []) or ll.get('steps', []) or []
        for s in steps_data:
            if isinstance(s, dict):
                norm_steps.append({
                    "step_name": s.get("step_name") or s.get("stepName") or s.get("name") or s.get("title") or "",
                    "idx": s.get("idx") or s.get("stepIndex") or s.get("index") or s.get("step_index") or 0,
                    "step_description": s.get("stepDescription") or s.get("step_description") or s.get("desc") or s.get("description") or "",
                    "step_result": s.get("step_result") or s.get("expectedResult") or s.get("expected") or "",
                })
        precondition = ll.get("precondition") or ll.get("preCondition") or ll.get("testCasePrecondition") or ll.get("test_case_precondition") or ""
        return (
            ll.get('test_case_name') or ll.get('testCaseName') or '',
            ll.get('test_case_type') or ll.get('testCaseType') or '',
            precondition,
            norm_steps
        )


# ========================================
# 全局实例管理
# ========================================

_testcase_rag_service_instance = None

def get_testcase_rag_service() -> TestCaseRAG:
    """获取测试用例RAG服务实例（单例模式）"""
    global _testcase_rag_service_instance
    if _testcase_rag_service_instance is None:
        _testcase_rag_service_instance = TestCaseRAG()
    return _testcase_rag_service_instance

def initialize_testcase_rag_service() -> Dict[str, Any]:
    """初始化测试用例RAG服务"""
    try:
        service = get_testcase_rag_service()
        service.initialize()
        
        return {
            "status": "成功",
            "message": "测试用例RAG服务初始化完成"
        }
        
    except Exception as e:
        logger.error(f"测试用例RAG服务初始化失败: {e}", exc_info=True)
        return {
            "status": "失败",
            "error": str(e)
        }


# ========================================
# 主要接口函数
# ========================================

def generate_testcase_rag(itemcase: ItemCaseRAG) -> dict:
    """使用RAG增强生成测试用例"""
    try:
        # 如果不使用RAG，直接使用原始方法
        if not getattr(itemcase, "use_rag", True):
            logger.info("用户选择不使用RAG，使用原始方法生成测试用例")
            return _use_original_testcase_method(itemcase)
        
        # 获取RAG服务实例
        service = get_testcase_rag_service()
        
        # 检查是否已初始化
        if not service._initialized:
            logger.warning("测试用例RAG服务未初始化，尝试初始化...")
            try:
                service.initialize()
            except Exception as e:
                logger.error(f"测试用例RAG服务初始化失败: {e}")
                if getattr(itemcase, "rag_fallback", True):
                    logger.info("降级到原始方法")
                    return _use_original_testcase_method(itemcase)
                else:
                    raise
        
        # 使用RAG服务生成测试用例
        logger.info("使用RAG服务生成测试用例")
        result = service.generate_testcase(itemcase)
        
        logger.info("RAG增强测试用例生成成功")
        return result
        
    except Exception as e:
        logger.error(f"RAG增强测试用例生成失败: {e}", exc_info=True)
        
        # 根据设置决定是否降级
        if getattr(itemcase, "rag_fallback", True):
            logger.info("降级到原始测试用例生成方法")
            return _use_original_testcase_method(itemcase)
        else:
            # 不降级时，返回具体的错误信息
            error_message = _generate_specific_error_message(e)
            return {
                "code": "000011",
                "success": False,
                "data": "",
                "method": "RAG方法",
                "message": error_message,
                "time_stamp": datetime.now().isoformat(timespec='seconds'),
                "retrieved_count": 0,
                "retrieved_docs": []
            }


def _use_original_testcase_method(itemcase: ItemCaseRAG) -> dict:
    """使用原始方法生成测试用例，返回统一格式"""
    try:
        # 使用RAG模式的提示词模板和格式要求，但不进行实际的RAG检索
        # 构建提示词，不使用上下文
        mode_val = int(getattr(itemcase, "mode", 0) or 0)
        last_name = str(getattr(itemcase, "last_test_case_name", "") or "")
        use_regenerate = bool(mode_val in (1, 2) and last_name.strip())
        full_prompt = TestCaseRAG()._update_prompt_testcase_rag(
            sys_name=(getattr(itemcase, "sys_name", "") or ""),
            func_module=(getattr(itemcase, "func_module", "") or ""),
            func_module_desc=(getattr(itemcase, "func_module_desc", "") or ""),
            demand_list_description=(getattr(itemcase, "demand_list_description", "") or ""),
            prompt=(getattr(itemcase, "prompt", "") or ""),
            testcase_format="",  # 简化处理
            template=(TESTCASE_RAG_FALLBACK_REGENERATE_TEMPLATE if use_regenerate else TESTCASE_RAG_FALLBACK_TEMPLATE)
        )
        if use_regenerate:
            full_prompt = full_prompt.replace("{6}", last_name)
        
        # 调用LLM生成测试用例，使用RAG模式的提示词模板和示例
        test_case_name, test_case_type, test_case_precondition, test_case_steps = TestCaseRAG()._call_llm(full_prompt, use_regenerate_fewshot=use_regenerate)
        if use_regenerate and test_case_name and test_case_name.strip() == last_name.strip():
            test_case_name, test_case_type, test_case_precondition, test_case_steps = TestCaseRAG()._call_llm(
                full_prompt + "\n请确保 testCaseName 与上次不同。",
                use_regenerate_fewshot=True
            )
        
        # 返回统一格式的JSON，与RAG模式保持一致
        return {
            "code": "000000",
            "success": True,
            "data": {
                "test_case_name": test_case_name,
                "precondition": test_case_precondition,
                "test_case_type": test_case_type,
                "test_case_steps": test_case_steps,
            },
            "method": "原始方法",
            "message": "success",
            "time_stamp": datetime.now().isoformat(timespec='seconds'),
            "retrieved_count": 0,
            "retrieved_docs": []
        }
        
    except Exception as e:
        logger.error(f"原始方法生成测试用例失败: {e}", exc_info=True)
        error_message = _generate_specific_error_message(e)
        return {
            "code": "000011",
            "success": False,
            "data": "",
            "method": "原始方法",
            "message": error_message,
            "time_stamp": datetime.now().isoformat(timespec='seconds'),
            "retrieved_count": 0,
            "retrieved_docs": []
        }


def search_testcase_knowledge(query: str, top_k: int = 5) -> dict:
    """搜索测试用例知识库"""
    try:
        rag_core = get_rag_core_instance()
        if not rag_core._initialized:
            return {"status": "未初始化", "message": "RAG系统尚未初始化"}
        
        results = rag_core.search_knowledge(query, top_k)
        
        return {
            "status": "成功",
            "query": query,
            "results_count": len(results),
            "results": results
        }
    except Exception as e:
        return {"status": "错误", "error": str(e)}


def get_testcase_rag_stats() -> dict:
    """获取测试用例RAG系统统计信息"""
    try:
        rag_core = get_rag_core_instance()
        
        # 基础状态信息
        stats = rag_core.get_stats()
        
        return {
            "status": "成功",
            "stats": stats
        }
    except Exception as e:
        return {"status": "错误", "error": str(e)}


# ========================================
# 演示函数
# ========================================

def demo_testcase_rag_generation():
    """演示测试用例RAG生成"""
    print("=== 测试用例RAG增强生成演示 ===\n")
    
    # 1. 初始化RAG系统
    print("1. 初始化测试用例RAG服务...")
    init_result = initialize_testcase_rag_service()
    print(f"初始化结果: {init_result['status']}")
    
    if init_result['status'] != '成功':
        print(f"初始化失败: {init_result.get('error', '未知错误')}")
        return
    
    # 2. 创建测试用例生成请求
    print("\n2. 创建测试用例生成请求...")
    itemcase = ItemCaseRAG(
        sys_name="票据管理系统",
        prompt="测试点：票据类型为【截留支票】时，支取方式选择现金，输入正确的票据号码、16位支付密码、付款人账号和付款人名称，交易成功。",
        use_rag=True,
        rag_fallback=True
    )
    
    # 3. 生成测试用例
    print("\n3. 使用RAG增强方法生成测试用例...")
    try:
        result = generate_testcase_rag(itemcase)
        print("生成成功！")
        print(f"生成方法: {result.get('method', '未知')}")
        print(f"生成的测试用例: {result.get('data', {}).get('test_case', '')}")
        print(f"检索到的文档数量: {result.get('data', {}).get('retrieved_count', 0)}")
    except Exception as e:
        print(f"生成失败: {e}")
    
    # 4. 搜索相关知识
    print("\n4. 搜索测试用例相关知识...")
    search_result = search_testcase_knowledge("支票 支取 现金", top_k=3)
    if search_result['status'] == '成功':
        print(f"找到 {search_result['results_count']} 个相关知识点:")
        for i, result in enumerate(search_result['results'][:3]):
            print(f"  {i+1}. 内容: {result['content'][:100]}...")
            print(f"     相似度: {result.get('similarity_score', 0):.3f}")
    
    # 5. 获取统计信息
    print("\n5. 测试用例RAG统计信息...")
    stats = get_testcase_rag_stats()
    if stats['status'] == '成功':
        rag_stats = stats['stats']
        print(f"  - 系统状态: {rag_stats.get('status', '未知')}")


if __name__ == "__main__":
    # 设置日志级别
    logging.basicConfig(level=logging.INFO)
    
    # 运行演示
    demo_testcase_rag_generation()
