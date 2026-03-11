"""
RAG增强的测试点生成模块 - 使用RAG核心服务
"""

import json
import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from datetime import datetime
from langchain.schema import Document
from openai import OpenAI

# 导入RAG核心服务
from src.rag_service.rag_langchain import get_rag_core_instance, initialize_rag_core_service
from .generate_testpoint import ItemPoint, generate_testpoint as original_generate_testpoint
from src.generate.parse_testpoint_query import parse_testpoint_query as _parse_query

from .utils.config_loader import get_LLM_config

# 获取LLM配置（统一由配置加载器读取）
llm_config = get_LLM_config()
API_KEY = llm_config.get('api_key', '')
MODEL_GENERATE_TESTPOINT = llm_config.get('model_name', '')
URL_TESTPOINT = llm_config.get('url', '') + '/chat/completions'
BASE_URL = llm_config.get('url', '')

# 获取检索配置
from src.config.generate_rag_config import RETRIEVAL_CONFIG, TESTPOINT_KNOWLEDGE_BASE_CONFIG

# 获取提示词模板
from src.prompts.testpoint_rag_prompt import (
    TESTPOINT_FEWSHOT_MESSAGES_REGENERATE,
    TESTPOINT_SYSTEM_PROMPT,
    RAG_PROMPT_TEMPLATE,
    RAG_FALLBACK_TEMPLATE,
    RAG_PROMPT_REGENERATE_TEMPLATE,
    RAG_FALLBACK_REGENERATE_TEMPLATE,
    make_testpoint_schema
)


class DialogItem(BaseModel):
    role: str = Field(description="对话角色")
    content: str = Field(description="对话内容")

class ItemPointRAG(BaseModel):
    """RAG增强的测试点参数模型"""
    demand_list_id: Optional[str] = ""
    demand_list_description: str = Field(
        # default='编写2条数据申请-新增申请的功能的测试点', description="需求描述", 
        max_length=200)
    sys_name: Optional[str] = ""
    func_module: Optional[str] = ""
    func_module_desc: Optional[str] = ""
    # func_module_path: Optional[str] = ""
    testpoint_max_number: int = Field(10, ge=1, le=10, description="生成测试点数量")
    # testpoint_max_number: int = Field(10, le=10, description="生成测试点数量")
    # testpoint_format: str = "[\"\",\"\",\"\"]"
    # message: Optional[list] = []
    use_rag: bool = Field(True, description="是否使用RAG增强")
    # rag_fallback: bool = Field(True, description="RAG失败时是否降级到原始方法")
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
    last_test_point_name: Optional[str] = Field(default="", description="上次测试点名称")


def generate_testpoint_rag(itempoint: ItemPointRAG) -> dict:
    """使用RAG增强生成测试点"""
    try:
        print("[GenerateTestpointRAG] 入参:", itempoint.dict())
        # 如果不使用RAG，直接使用原始方法
        if not itempoint.use_rag:
            logging.info("用户选择不使用RAG，使用原始方法生成测试点")
            print("[GenerateTestpointRAG] use_rag 为 False，走原始方法")
            return _use_original_method(itempoint)
        
        # 获取RAG核心服务实例
        rag_core = get_rag_core_instance()
        
        # 检查是否已初始化
        if not rag_core._initialized:
            logging.warning("RAG核心服务未初始化，尝试初始化...")
            print("[GenerateTestpointRAG] RAG核心未初始化，尝试初始化...")
            try:
                rag_core.initialize(force_rebuild=False)
            except Exception as e:
                logging.error(f"RAG核心服务初始化失败: {e}")
                if getattr(itempoint, "rag_fallback", True):
                    logging.info("降级到原始方法")
                    print("[GenerateTestpointRAG] 初始化失败，降级到原始方法")
                    return _use_original_method(itempoint)
                else:
                    raise
        
        logging.info("使用RAG增强方法生成测试点")
        print("[GenerateTestpointRAG] 使用RAG增强方法生成测试点")
        rag_result = generate_testpoints(
            sys_name=getattr(itempoint, "sys_name", "") or "",
            func_module=getattr(itempoint, "func_module", "") or "",
            func_module_desc=getattr(itempoint, "func_module_desc", "") or "",
            prompt=getattr(itempoint, "demand_list_description", "") or "",
            testpoint_max_number=getattr(itempoint, "testpoint_max_number", 10) or 10,
            mode=int(getattr(itempoint, "mode", 0) or 0),
            last_test_point_name=str(getattr(itempoint, "last_test_point_name", "") or ""),
        )
        
        logging.info("RAG增强测试点生成成功")
        print("[GenerateTestpointRAG] RAG增强测试点生成成功")
        
        # 如果需要兼容原来的字符串返回格式，只返回data字段
        # 如果需要完整的结构化数据，返回整个rag_result
        if isinstance(rag_result, dict) and rag_result.get("code") == "000000":
            return rag_result  # 返回完整的结构化数据，包含召回内容
        else:
            # 兼容错误情况
            return rag_result.get("data", "") if isinstance(rag_result, dict) else str(rag_result)
        
    except Exception as e:
        logging.error(f"RAG增强测试点生成失败: {e}")
        
        # 根据设置决定是否降级
        if getattr(itempoint, "rag_fallback", True):
            logging.info("降级到原始测试点生成方法")
            return _use_original_method(itempoint)
        else:
            raise


def _use_original_method(itempoint: ItemPointRAG) -> dict:
    """使用原始方法生成测试点，返回统一格式"""
    try:
        print("[GenerateTestpointRAG] 进入原始方法生成测试点")
        # 调用1：问询解析/规范化（使用LLM，失败则回退原值）
        norm = _parse_query(
            prompt=getattr(itempoint, "demand_list_description", "") or "",
            sys_name=getattr(itempoint, "sys_name", "") or "",
            func_module=getattr(itempoint, "func_module", "") or "",
            func_module_desc=getattr(itempoint, "func_module_desc", "") or "",
            testpoint_max_number=getattr(itempoint, "testpoint_max_number", 10) or 10,
            use_llm=True,
        ) or {}

        sys_name_val = (norm.get("sys_name") or getattr(itempoint, "sys_name", "") or "").strip()
        func_module_val = (norm.get("func_module") or getattr(itempoint, "func_module", "") or "").strip()
        # 优先使用解析出的路径作为描述，其次使用解析出的描述，最后用原值
        func_module_desc_val = (
            norm.get("func_module_path")
            or norm.get("func_module_desc")
            or getattr(itempoint, "func_module_desc", "")
            or ""
        ).strip()
        prompt_val = (norm.get("prompt") or getattr(itempoint, "demand_list_description", "") or "").strip()
        try:
            tpn_in = norm.get("testpoint_max_number", getattr(itempoint, "testpoint_max_number", 10))
            testpoint_max_number_val = max(1, min(int(tpn_in), 10))
        except Exception:
            testpoint_max_number_val = getattr(itempoint, "testpoint_max_number", 10) or 10

        original_itempoint = ItemPoint(
            sys_name=sys_name_val,
            func_module=func_module_val,
            func_module_desc=func_module_desc_val,
            prompt=prompt_val,
            testpoint_max_number=testpoint_max_number_val,
            testpoint_format=getattr(itempoint, "testpoint_format", "[\"\",\"\",\"\"]") or "[\"\",\"\",\"\"]",
            message=getattr(itempoint, "message", []) or []
        )
        
        # 调用原始方法生成测试点
        result = original_generate_testpoint(original_itempoint)
        print("[GenerateTestpointRAG] 原始方法生成完成")
        
        # 返回统一格式的JSON
        return {
            "code": "000000",
            "data": result,
            "method": "原始方法",
            "message": "success",
            "query": getattr(itempoint, "demand_list_description", ""),
            "retrieved_count": 0,
            "retrieved_docs": []
        }
        
    except Exception as e:
        logging.error(f"原始方法生成测试点失败: {e}")
        return {
            "code": "000011",
            "data": "",
            "method": "原始方法",
                "message": f"原始方法失败: {str(e)}",
                "query": getattr(itempoint, "demand_list_description", ""),
            "retrieved_count": 0,
            "retrieved_docs": []
        }


def get_rag_knowledge_stats() -> dict:
    """获取RAG知识库统计信息"""
    try:
        rag_core = get_rag_core_instance()
        stats = rag_core.get_stats()
        return {
            "status": "成功",
            "stats": stats
        }
    except Exception as e:
        return {"status": "错误", "error": str(e)}


def search_rag_knowledge(query: str, top_k: int = 5) -> dict:
    """搜索RAG知识库"""
    try:
        rag_core = get_rag_core_instance()
        if not rag_core._initialized:
            return {"status": "未初始化", "message": "RAG系统尚未初始化"}
        
        results = rag_core.search_knowledge(query, top_k)
        logging.info("[GenerateTestpointRAG] 召回结果示例: %s", (results[0].get('content','') if results else '')[:200])
        
        return {
            "status": "成功",
            "query": query,
            "results_count": len(results),
            "results": results
        }
    except Exception as e:
        return {"status": "错误", "error": str(e)}


def compare_generation_methods(itempoint: ItemPointRAG) -> dict:
    """比较RAG增强方法和原始方法的生成结果"""
    try:
        # 使用原始方法生成
        original_result = _use_original_method(itempoint)
        
        # 使用RAG方法生成（禁用fallback以确保使用RAG）
        rag_itempoint = ItemPointRAG(**itempoint.dict())
        rag_itempoint.rag_fallback = False
        
        try:
            rag_result = generate_testpoint_rag(rag_itempoint)
            rag_success = True
            rag_error = None
        except Exception as e:
            rag_result = None
            rag_success = False
            rag_error = str(e)
        
        return {
            "original_method": {
                "result": original_result,
                "success": True
            },
            "rag_method": {
                "result": rag_result,
                "success": rag_success,
                "error": rag_error
            },
            "comparison_available": rag_success
        }
        
    except Exception as e:
        return {
            "error": f"比较过程失败: {e}"
        }


def _build_enhanced_query_for_testpoint(query: str) -> str:
    """
    为测试点生成构建增强查询
    
    Args:
        query: 原始查询
        
    Returns:
        str: 增强后的查询
    """
    return f"{query} 你可以根据召回文本的功能描述或参考召回的相关测试点，生成测试点。"


def generate_testpoints(
    sys_name: str,
    func_module: str,
    func_module_desc: str,
    prompt: str,
    testpoint_max_number: int = 5,
    mode: int = 0,
    last_test_point_name: str = "",
) -> Dict[str, Any]:
    """
    生成测试点的核心方法
    
    这是RAG系统的主要对外接口，执行完整的RAG流程：
    检索 -> 增强 -> 生成，并返回详细的结果信息。
    
    处理流程：
    1. 构建语义查询
    2. 从向量库检索相关文档
    3. 判断检索质量
    4. 选择合适的提示模板
    5. 调用LLM生成测试点
    6. 返回结构化结果
    
    Args:
        sys_name (str): 系统名称
        func_module (str): 功能模块名称
        func_module_desc (str): 功能模块描述
        prompt (str): 用户需求描述
        testpoint_max_number (int): 最大生成测试点数量，默认5
        
    Returns:
        Dict[str, Any]: 包含以下字段的结构化结果：
            - code: 状态码（"000000"表示成功）
            - data: 生成的测试点内容
            - method: 使用的生成方法（"RAG增强"或"示例模式"）
            - message: 状态消息
            - query: 构建的查询语句
            - retrieved_count: 检索到的文档数量
            - retrieved_docs: 检索到的文档详情
    """
    try:
        print("[GenerateTestpointRAG] generate_testpoints 入参",
              {"sys_name": sys_name, "func_module": func_module, "func_module_desc": func_module_desc,
               "prompt": prompt, "testpoint_max_number": testpoint_max_number})
        # 获取RAG核心服务实例
        rag_core = get_rag_core_instance()
        
        # 检查是否已初始化
        if not rag_core._initialized:
            logging.warning("RAG核心服务未初始化，尝试初始化...")
            print("[GenerateTestpointRAG] generate_testpoints RAG核心未初始化，尝试初始化...")
            rag_core.initialize(force_rebuild=False)
        
        # ========================================
        # 第1步：构建语义查询
        # ========================================
        query = f"{prompt}"
        logging.debug(f"问询: {query}")
        print("[GenerateTestpointRAG] 语义查询:", query)
        
        # ========================================
        # 第2步：执行语义检索（使用统一的milvus_80方法）
        # ========================================
        retrieved_docs = []
        search_results = []
        try:
            # 使用自定义搜索方法，避免LangChain的metadata处理问题
            # 从rag_config.py中获取测试点生成的集合名称
            collection_names = TESTPOINT_KNOWLEDGE_BASE_CONFIG['collection_names']
            search_results = rag_core._custom_similarity_search(query, RETRIEVAL_CONFIG["top_k"], collection_names)
            
            # 打印调试信息（检索结果）
            logging.info(f"[GenerateTestpointRAG] 召回查询: {query}")
            logging.info(f"[GenerateTestpointRAG] 召回文档数量: {len(search_results)}")
            print(f"[GenerateTestpointRAG] 召回文档数量: {len(search_results)}")
            for i, result_tuple in enumerate(search_results):
                # 处理可能包含rerank分数的结果
                if len(result_tuple) == 3:
                    doc, original_score, rerank_score = result_tuple
                    logging.info(f"[GenerateTestpointRAG] 召回文档{i+1} [相似度: {original_score:.4f}, Rerank: {rerank_score:.4f}]: {doc.page_content[:200]}...")
                    logging.info(f"[GenerateTestpointRAG] 文档元数据{i+1}: {doc.metadata}")
                    print(f"[GenerateTestpointRAG] 召回文档{i+1} 相似度={original_score:.4f} Rerank={rerank_score:.4f}")
                    
                    # 收集召回文档信息
                    retrieved_docs.append({
                        "content": doc.page_content,
                        "metadata": doc.metadata,
                        "similarity_score": float(original_score),
                        "rerank_score": float(rerank_score)
                    })
                else:
                    doc, original_score = result_tuple
                    logging.info(f"[GenerateTestpointRAG] 召回文档{i+1} [相似度: {original_score:.4f}]: {doc.page_content[:200]}...")
                    logging.info(f"[GenerateTestpointRAG] 文档元数据{i+1}: {doc.metadata}")
                    print(f"[GenerateTestpointRAG] 召回文档{i+1} 相似度={original_score:.4f}")
                    
                    # 收集召回文档信息
                    retrieved_docs.append({
                        "content": doc.page_content,
                        "metadata": doc.metadata,
                        "similarity_score": float(original_score),
                        "rerank_score": None
                    })
                
        except Exception as e:
            logging.warning(f"自定义搜索失败: {e}")
            # 如果自定义搜索失败，使用LangChain基础搜索（不获取分数）
            try:
                relevant_docs = rag_core.vectorstore.similarity_search(query, k=rag_core.RETRIEVAL_CONFIG["top_k"])
                logging.info(f"[GenerateTestpointRAG] 回退到基础搜索，召回文档数量: {len(relevant_docs)}")
                for i, doc in enumerate(relevant_docs):
                    logging.info(f"[GenerateTestpointRAG] 召回文档{i+1} [无分数]: {doc.page_content[:200]}...")
                    retrieved_docs.append({
                        "content": doc.page_content,
                        "metadata": getattr(doc, 'metadata', {}),
                        "similarity_score": None
                    })
                # 为了保持一致性，转换为元组格式
                search_results = [(doc, None) for doc in relevant_docs]
            except Exception as fallback_e:
                logging.warning(f"基础搜索也失败: {fallback_e}")
                search_results = []
        
        # === 检索结果按 content 去重（仅作用于 search_results/context），随后用其重建 retrieved_docs ===
        try:
            before_cnt_sr = len(search_results)
            _seen_sr = set()
            _unique_sr = []
            for _rt in search_results or []:
                try:
                    if len(_rt) == 3:
                        _doc, _os, _rs = _rt
                    else:
                        _doc, _os = _rt
                    _c = getattr(_doc, "page_content", "")
                    _norm = " ".join(str(_c).split())
                    if _norm in _seen_sr:
                        continue
                    _seen_sr.add(_norm)
                    _unique_sr.append(_rt)
                except Exception:
                    _unique_sr.append(_rt)
            if len(_unique_sr) < before_cnt_sr:
                logging.info("[GenerateTestpointRAG] 召回去重(search_results/context): %d -> %d", before_cnt_sr, len(_unique_sr))
            search_results = _unique_sr
        except Exception as _e_dedup_sr:
            logging.warning("[GenerateTestpointRAG] 召回去重(search_results)失败: %s", str(_e_dedup_sr))

        # 用去重后的 search_results 重建 retrieved_docs，确保与用于上下文的文档完全一致
        try:
            rebuilt_docs = []
            for _rt in search_results or []:
                if len(_rt) == 3:
                    _doc, _os, _rs = _rt
                    rebuilt_docs.append({
                        "content": getattr(_doc, "page_content", ""),
                        "metadata": getattr(_doc, "metadata", {}),
                        "similarity_score": (float(_os) if _os is not None else None),
                        "rerank_score": (float(_rs) if _rs is not None else None),
                    })
                else:
                    _doc, _os = _rt
                    rebuilt_docs.append({
                        "content": getattr(_doc, "page_content", ""),
                        "metadata": getattr(_doc, "metadata", {}),
                        "similarity_score": (float(_os) if _os is not None else None),
                        "rerank_score": None,
                    })
            retrieved_docs = rebuilt_docs
        except Exception as _e_rebuild:
            logging.warning("[GenerateTestpointRAG] 重建 retrieved_docs 失败: %s", str(_e_rebuild))

        # ========================================
        # 第3步：评估检索质量
        # ========================================
        # 处理可能包含rerank分数的结果
        relevant_docs = []
        for result_tuple in search_results:
            if len(result_tuple) == 3:
                doc, original_score, rerank_score = result_tuple
            else:
                doc, original_score = result_tuple
            relevant_docs.append(doc)
        
        has_context = _has_valid_context(relevant_docs)
        print(f"[GenerateTestpointRAG] has_context={has_context} 文档数={len(relevant_docs)}")
        
        regenerate_list_text = ""
        regenerate_n = None
        try:
            if int(mode or 0) in (1, 2) and str(last_test_point_name or "").strip():
                parsed = json.loads(last_test_point_name)
                if isinstance(parsed, list) and parsed:
                    regenerate_list_text = str(last_test_point_name)
                    regenerate_n = len(parsed)
        except Exception:
            regenerate_list_text = ""
            regenerate_n = None

        # ========================================
        # 第4步：选择生成策略和构建提示（使用与原版一致的格式）
        # ========================================
        method_used = ""
        if has_context:
            # 有高质量的知识库内容，使用RAG增强模式
            context = _format_context(relevant_docs)
            if regenerate_n is not None:
                full_prompt = _update_prompt_rag(
                    sys_name=sys_name or "",
                    func_module=func_module or "",
                    func_module_desc=func_module_desc or "",
                    prompt=prompt,
                    testpoint_max_number=int(regenerate_n),
                    template=RAG_PROMPT_REGENERATE_TEMPLATE,
                    context=context
                ).replace("{6}", regenerate_list_text)
            else:
                full_prompt = _update_prompt_rag(
                    sys_name=sys_name or "",
                    func_module=func_module or "", 
                    func_module_desc=func_module_desc or "",
                    prompt=prompt,
                    testpoint_max_number=testpoint_max_number,
                    template= RAG_PROMPT_TEMPLATE,
                    context=context
                )
            method_used = "RAG增强"
            logging.info(f"使用RAG增强模式，检索到{len(relevant_docs)}个相关文档")
            print(f"[GenerateTestpointRAG] 使用RAG增强模式，召回文档数={len(relevant_docs)}")
        else:
            # 没有有效的知识库内容，使用示例模式（与原版完全一致）
            if regenerate_n is not None:
                full_prompt = _update_prompt_rag(
                    sys_name=sys_name or "",
                    func_module=func_module or "",
                    func_module_desc=func_module_desc or "",
                    prompt=prompt,
                    testpoint_max_number=int(regenerate_n),
                    template=RAG_FALLBACK_REGENERATE_TEMPLATE
                ).replace("{6}", regenerate_list_text)
            else:
                full_prompt = _update_prompt_rag(
                    sys_name=sys_name or "",
                    func_module=func_module or "", 
                    func_module_desc=func_module_desc or "",
                    prompt=prompt,
                    testpoint_max_number=testpoint_max_number,
                    template=RAG_FALLBACK_TEMPLATE
                )
            method_used = "示例模式"
            logging.info("知识库无相关内容，使用示例模式生成")
            print("[GenerateTestpointRAG] 知识库无相关内容，使用示例模式生成")
        
        # ========================================
        # 第5步：调用LLM生成测试点
        # ========================================
        print("[GenerateTestpointRAG] 调用LLM生成测试点，method=", method_used)
        testpoints_result = _call_llm(
            full_prompt,
            rag_core,
            exact_count=(int(regenerate_n) if regenerate_n is not None else None),
            use_regenerate_fewshot=bool(regenerate_n is not None),
        )
        
        # ========================================
        # 第6步：构建返回结果（前端期望结构）
        # ========================================
        # 仅对返回做字段脱敏：隐藏 rerank_score，但不影响内部逻辑
        sanitized_retrieved_docs = []
        for doc in retrieved_docs:
            if isinstance(doc, dict):
                doc_copy = dict(doc)
                doc_copy.pop("rerank_score", None)
                sanitized_retrieved_docs.append(doc_copy)
            else:
                sanitized_retrieved_docs.append(doc)

        result = {
            "code": "000000",
            "success": True,
            "message": "success",
            "time_stamp": datetime.now().isoformat(timespec='seconds'),
            "data": [{
                "test_point": testpoints_result,
                "retrieved_count": len(retrieved_docs),
                "retrieved_docs": sanitized_retrieved_docs
            }]
        }
        print("[GenerateTestpointRAG] 生成成功，返回条目数=", len(result.get("data", [])))
        
        return result
        
    except Exception as e:
        logging.error(f"生成测试点失败: {e}")
        print("[GenerateTestpointRAG] 生成测试点失败:", e)
        # 返回错误结果
        return {
            "code": "100001",
            "data": "",
            "method": "错误",
            "message": f"生成失败: {str(e)}",
            "query": "",
            "retrieved_count": 0,
            "retrieved_docs": []
        }


def _has_valid_context(documents: List[Document]) -> bool:
    """检查是否有有效的上下文"""
    if not documents:
        return False
    
    # 检查文档内容是否有意义（不只是空白或无意义的内容）
    for doc in documents:
        content = doc.page_content.strip()
        if content and len(content) > 10:  # 简单的长度检查
            return True
    
    return False


def _format_context(documents: List[Document]) -> str:
    """格式化上下文"""
    if not documents:
        return "未找到相关的测试点知识。"
    
    # 与前端返回的 retrieved_docs[i].content 保持一致：
    # 直接拼接每条文档的 page_content，不增加任何前缀/来源标识
     # 与前端返回的 retrieved_docs[i].content 保持一致：
    context = "\n".join([f"---条目{i+1}---\n{doc.page_content}" for i, doc in enumerate(documents)])
    return context


def _update_prompt_rag(sys_name: str, func_module: str, func_module_desc: str, 
                      prompt: str, testpoint_max_number: int, template: str, context: str = None) -> str:
    """
    构建RAG提示词，模仿generate_testpoint.py的update_prompt_point函数
    
    Args:
        sys_name: 系统名称
        func_module: 功能模块
        func_module_desc: 功能模块描述  
        prompt: 需求描述
        testpoint_max_number: 测试点最大数量
        template: 提示词模板
        context: 知识库上下文（RAG模式时使用）
        
    Returns:
        str: 构建好的提示词
    """
    # 处理功能模块描述格式
    func_desc_part = ""
    if func_module_desc:
        func_desc_part = f"功能模块描述如下：{func_module_desc}"
    
    # 测试点格式
    testpoint_format = '["","",""]'
    
    # 替换模板参数（与generate_testpoint.py一致）
    prompts_new = template.replace('{0}', sys_name or "") \
        .replace('{1}', func_module or "") \
        .replace('{2}', func_desc_part) \
        .replace('{3}', str(testpoint_max_number)) \
        .replace('{4}', testpoint_format) \
        .replace('{5}', prompt)
    
    # 如果是RAG模式，替换context
    if context is not None:
        prompts_new = prompts_new.replace('{context}', context)
        
    return prompts_new


def _call_llm(
    prompt: str,
    rag_core,
    exact_count: Optional[int] = None,
    use_regenerate_fewshot: bool = False,
) -> str:
    """调用LLM生成结果"""
    import json
    
    # 使用配置文件中的提示词，然后添加当前请求
    messages = (TESTPOINT_FEWSHOT_MESSAGES_REGENERATE if use_regenerate_fewshot else TESTPOINT_SYSTEM_PROMPT).copy()
    messages.append({'role': 'user', 'content': prompt})
    
    try:
        logging.info("[GenerateTestpointRAG] 提示词最后一条: %s", json.dumps(messages[-1], ensure_ascii=False)[:500])
    except Exception:
        pass
    
    data = {
        "model": MODEL_GENERATE_TESTPOINT, 
        "messages": messages,
        "stream": False,
        "temperature": 0.0,
        "max_tokens": 4096,        
    }
    
    header = {'Content-Type': 'application/json',
              'Authorization': f'Bearer {API_KEY}'
            }
    
    logging.info("[GenerateTestpointRAG] 模型地址: %s", URL_TESTPOINT)
    logging.info("[GenerateTestpointRAG] 模型名称: %s", MODEL_GENERATE_TESTPOINT)
    try:
        client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
        completion = client.chat.completions.create(
            model=MODEL_GENERATE_TESTPOINT,
            temperature=0.0,
            max_tokens=4096,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "TestPoints", "schema": make_testpoint_schema()},
            },
            messages=messages,
        )
        print("====提示词====", messages)
        print("====测试点生成结果====", completion.model_dump_json())
        rst = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
    except Exception as e:
        logging.error("[GenerateTestpointRAG] LLM调用失败: %s", str(e))
        raise

    ll = json.loads(rst)
    if exact_count is not None and isinstance(ll, list) and len(ll) > int(exact_count):
        ll = ll[:int(exact_count)]
    try:
        logging.info("[GenerateTestpointRAG] 解析后的JSON长度=%d", len(rst))
    except Exception:
        pass
    return json.dumps(ll, ensure_ascii=False)


# 示例使用函数
def demo_rag_testpoint_generation():
    """演示RAG增强的测试点生成"""
    print("=== RAG增强测试点生成演示 ===\n")
    
    # 1. 初始化RAG系统
    print("1. 初始化RAG系统...")
    init_result = initialize_rag_core_service(force_rebuild=False)
    print(f"初始化结果: {init_result['status']}")
    
    if init_result['status'] != '成功':
        print(f"初始化失败: {init_result.get('error', '未知错误')}")
        return
    
    # 2. 创建测试点生成请求
    print("\n2. 创建测试点生成请求...")
    itempoint = ItemPointRAG(
        sys_name="用户管理系统",
        func_module="登录模块",
        func_module_desc="负责用户身份验证和访问控制",
        demand_list_description="测试用户登录功能，包括用户名密码验证",
        testpoint_max_number=5,
        use_rag=True,
        rag_fallback=True
    )
    
    # 3. 生成测试点
    print("\n3. 使用RAG增强方法生成测试点...")
    try:
        result = generate_testpoint_rag(itempoint)
        print("生成成功！")
        print(f"生成的测试点: {result}")
    except Exception as e:
        print(f"生成失败: {e}")
    
    # 4. 搜索相关知识
    print("\n4. 搜索相关知识...")
    search_result = search_rag_knowledge("用户登录 密码验证", top_k=3)
    if search_result['status'] == '成功':
        print(f"找到 {search_result['results_count']} 个相关知识点:")
        for i, result in enumerate(search_result['results'][:3]):
            print(f"  {i+1}. {result['content'][:100]}... (相似度: {result['score']:.3f})")
    
    # 5. 获取统计信息
    print("\n5. 知识库统计信息...")
    stats = get_rag_knowledge_stats()
    if stats['status'] == '成功':
        kb_stats = stats['stats']
        print(f"  - 知识库条目数: {kb_stats.get('num_entities', '未知')}")
        print(f"  - 嵌入模型: {kb_stats.get('embedding_model', '未知')}")
        print(f"  - 向量维度: {kb_stats.get('embedding_dimension', '未知')}")


if __name__ == "__main__":
    # 设置日志级别
    logging.basicConfig(level=logging.INFO) 
    
    # 运行演示
    demo_rag_testpoint_generation()