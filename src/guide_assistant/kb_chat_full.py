"""
复现 self-chatchat 的 kb_chat 接口（入参/出参保持兼容）
"""

from __future__ import annotations

import os
import re
import asyncio
import json
import uuid
import logging
import sys
from pathlib import Path
from typing import AsyncIterable, List, Optional, Literal, Dict, Any, Union, Tuple
import yaml

import requests
from fastapi import Request
from sse_starlette.sse import EventSourceResponse

# 确保项目根目录在 PYTHONPATH（与 generate_service.py / chat_service.py 保持一致）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# 直接使用项目内统一的 RAG Core 服务
from src.rag_service.rag_langchain import get_rag_core_instance
# 导入日志配置
from src.log_set import LogManager

# 使用项目统一日志配置
logger = LogManager.get_logger("GuideKBChat")

# ---- 配置加载 ----
def _find_config_yml() -> Optional[str]:
    # 统一从项目根目录读取 config.yml
    p = _PROJECT_ROOT / "config.yml"
    return str(p) if p.is_file() else None


def _load_config() -> Dict[str, Any]:
    path = _find_config_yml()
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        logger.warning(f"读取配置失败: {e}")
        return {}


def _get_llm_config() -> Dict[str, Any]:
    cfg = _load_config()
    llm = cfg.get("LLM", {}) if isinstance(cfg, dict) else {}
    return llm if isinstance(llm, dict) else {}


class History:
    role: str
    content: str

    def __init__(self, role: str, content: str):
        self.role = role
        self.content = content

    @classmethod
    def from_data(cls, h: Union[List, Tuple, Dict[str, Any]]):
        if isinstance(h, (list, tuple)) and len(h) >= 2:
            return cls(role=h[0], content=h[1])
        if isinstance(h, dict):
            return cls(role=h.get("role", "user"), content=h.get("content", ""))
        raise ValueError("Invalid history item")

    def to_message(self) -> Dict[str, str]:
        role = "assistant" if self.role in ("assistant", "ai") else "user"
        return {"role": role, "content": self.content}


class BaseResponse:
    def __init__(self, code: int = 200, msg: str = "success", data: Any = None):
        self.code = code
        self.msg = msg
        self.data = data


class OpenAIChatOutput:
    def __init__(self, id: str = None, content: str = None, model: str = None,
                 object: str = "chat.completion.chunk", role: str = "assistant",
                 finish_reason: str = None, docs: List[str] = None,
                 module: str = "", route: str = ""):
        self.id = id or f"chat{uuid.uuid4()}"
        self.content = content
        self.model = model
        self.object = object
        self.role = role
        self.finish_reason = finish_reason
        self.docs = docs or []
        self.module = module
        self.route = route

    def model_dump(self) -> dict:
        result = {
            "code": "000000",
            "message": "success",
            "moreInfo": "",
        }

        if self.object == "chat.completion.chunk":
            result["choices"] = [{
                "delta": {"content": self.content, "tool_calls": []},
                "role": self.role,
                "module": self.module,
                "route": self.route,
            }]
        elif self.object == "chat.completion":
            result["choices"] = [{
                "message": {"content": self.content, "module": self.module, "route": self.route}
            }]
        if self.docs:
            result["docs"] = self.docs
        return result

    def model_dump_json(self) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False)

def _search_kb(query: str, kb_name: str, top_k: int) -> Tuple[List[Dict[str, str]], List[str]]:
    # 使用 RAG Core Service 进行检索：仅确保 embeddings 和 milvus_ops 就绪
    try:
        rag_core = get_rag_core_instance()

        # 只加载 embedding 和数据库连接，不触发重建检查
        if getattr(rag_core, "embeddings", None) is None:
            logger.info("加载Embedding模型...")
            rag_core._setup_embeddings()
        if not hasattr(rag_core, "milvus_ops") or getattr(rag_core, "milvus_ops", None) is None:
            logger.info("建立Milvus连接...")
            rag_core.milvus_ops = rag_core._create_milvus_ops()
        
        # 加载 Rerank
        if getattr(rag_core, "rerank_available", False) and getattr(rag_core, "rerank_model", None) is None:
            try:
                logger.info("加载Rerank模型...")
                rag_core._setup_rerank_model()
                logger.info("Rerank模型已加载")
            except Exception as e:
                logger.warning(f"加载Rerank模型失败: {e}")
      

        # 集合名必须显式传入
        collection_name = kb_name
        if not collection_name:
            raise ValueError("缺少必填参数 kb_name")

        # 集合存在性检查：不存在则直接按“空检索”处理
        try:
            try:
                exists = rag_core.milvus_ops.client.has_collection(collection_name)
            except Exception as _e:
                if "ConnectionNotExist" in str(_e) or "should create connection first" in str(_e):
                    rag_core.milvus_ops = rag_core._create_milvus_ops()
                    exists = rag_core.milvus_ops.client.has_collection(collection_name)
                else:
                    raise

            if not exists:
                logger.info(f"集合不存在，跳过检索: {collection_name}")
                return [], []
        except Exception as e:
            logger.warning(f"检查集合是否存在失败({collection_name}): {e}")
            return [], []

        logger.info(f"开始Milvus检索: collection={collection_name}, top_k={top_k}")
        # 按指定集合执行检索（避免默认集合），直接使用 milvus_ops HTTP 客户端
        query_vector = rag_core.embeddings.embed_query(query)
        search_params = {
            "metric_type": "COSINE",
            "params": {"nprobe": 10}
        }
        output_fields = ["text", "meta_data"]
        try:
            search_results = rag_core.milvus_ops.client.search(
                collection_name=collection_name,
                data=[query_vector],
                anns_field="vector",
                search_params=search_params,
                limit=top_k,
                output_fields=output_fields
            ) or []
        except Exception as _e:
            if "ConnectionNotExist" in str(_e) or "should create connection first" in str(_e):
                rag_core.milvus_ops = rag_core._create_milvus_ops()
                search_results = rag_core.milvus_ops.client.search(
                    collection_name=collection_name,
                    data=[query_vector],
                    anns_field="vector",
                    search_params=search_params,
                    limit=top_k,
                    output_fields=output_fields
                ) or []
            else:
                raise
        logger.info(f"Milvus检索完成，返回候选数: {len(search_results[0]) if search_results else 0}")

        # 结果转换
        docs: List[Dict[str, str]] = []
        refs: List[str] = []
        for hits in search_results:
            for hit in hits:
                try:
                    text = hit.entity.get("text", "")
                    meta = hit.entity.get("meta_data", {}) or {}
                    score = hit.distance
                except Exception:
                    continue
                docs.append({
                    "content": text,
                    "source": meta.get("source", collection_name),
                    # 尝试透传模块/路由，供后续优先使用
                    "module": (meta.get("module") or "").strip() if isinstance(meta, dict) else "",
                    "route": (meta.get("route") or "").strip() if isinstance(meta, dict) else "",
                })
                src_coll = meta.get("source_collection", collection_name)
                refs.append(f"集合: {src_coll} | 相似度: {score}\n{text[:300]}")
        if refs:
            try:
                logger.info(f"参考文档示例: {refs[0][:200]}")
            except Exception:
                pass
        return docs, refs
    except Exception as e:
        logger.warning(f"Milvus 检索失败，回退为空: {e}")
        return [], []


# --- Prompt 模板加载（从 self-chatchat/prompt_settings.yaml） ---
_PROMPT_CACHE: Dict[str, Any] = {}


def _load_prompt_settings() -> Dict[str, Any]:
    global _PROMPT_CACHE
    if _PROMPT_CACHE:
        return _PROMPT_CACHE
    yaml_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "prompt_settings.yaml"))
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            _PROMPT_CACHE = yaml.safe_load(f) or {}
    except Exception as e:
        logger.warning(f"加载提示词配置失败: {e}")
        _PROMPT_CACHE = {}
    return _PROMPT_CACHE


def get_prompt_template(prompt_type: str, name: str) -> Optional[str]:
    cfg = _load_prompt_settings()
    group = cfg.get(prompt_type) or {}
    if not isinstance(group, dict):
        return None
    tpl = group.get(name)
    if isinstance(tpl, str):
        return tpl
    return None


def _render_jinja_like(template: str, variables: Dict[str, str]) -> str:
    result = template
    for k, v in variables.items():
        # 支持 {{context}} / {{ context }} 等空白变体
        pattern = r"{{\s*" + re.escape(k) + r"\s*}}"
        result = re.sub(pattern, v, result)
    return result


module_list = ['[publicService]', '[publicService, CltUserList]',
               '[publicService, CltOrgList]', '[publicService, CltRoleList]',
               '[appProject]', '[appProject, CpDemandList]', '[appManualTest]',
               '[appManualTest, MtTestPointList]', '[appManualTest, MtCaseDesignInfoList]']


def _extract_llm_content(obj: Dict[str, Any]) -> str:
    """适配多种LLM返回结构，提取文本内容。"""
    try:
        # 1) 直接 message.content
        msg = obj.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            return msg.get("content", "")

        # 2) OpenAI 风格 choices[0].message.content
        choices = obj.get("choices")
        if isinstance(choices, list) and choices:
            ch0 = choices[0]
            if isinstance(ch0, dict):
                if isinstance(ch0.get("message"), dict) and isinstance(ch0["message"].get("content"), str):
                    return ch0["message"].get("content", "")
                # 流式 delta.content
                if isinstance(ch0.get("delta"), dict) and isinstance(ch0["delta"].get("content"), str):
                    return ch0["delta"].get("content", "")

        # 3) data.choices[*]
        data = obj.get("data")
        if isinstance(data, dict):
            d_choices = data.get("choices")
            if isinstance(d_choices, list) and d_choices:
                ch0 = d_choices[0]
                if isinstance(ch0, dict):
                    if isinstance(ch0.get("message"), dict) and isinstance(ch0["message"].get("content"), str):
                        return ch0["message"].get("content", "")
                    if isinstance(ch0.get("delta"), dict) and isinstance(ch0["delta"].get("content"), str):
                        return ch0["delta"].get("content", "")

        # 4) 其他常见字段
        for key in ("output", "text", "result"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val
    except Exception:
        pass
    return ""


def _generate_user_summary(user_input: str, model_summary: str, url: str, headers: Dict[str, str]) -> str:
    """
    生成用户输入的简要总结（与 basic_chat 的方法保持一致）。
    """
    try:
        summary_messages = [
            {
                "role": "system",
                "content": ("你是一个文本总结专家。请用简洁的语言总结用户的提问意图，不要解释问题本身，不要给出答案，只归纳用户想做什么，不超过20个字。"
                            "示例：\n"
                            "用户输入：请解释一下什么是人工智能\n"
                            "总结：人工智能定义\n"
                            "用户输入：天空为什么是蓝色的？\n"
                            "总结：天空颜色解释\n"
                            "用户输入：今天天气怎么样？\n"
                            "总结：今日天气询问\n")
            },
            {
                "role": "user",
                "content": f"请总结以下内容：{user_input}"
            }
        ]
        data = {
            "model": model_summary,
            "messages": summary_messages,
            "stream": False
        }
        logger.info(f"[KBChat] 开始生成用户输入总结: model={model_summary}, url={url}")
        resp = requests.post(url, headers=headers, json=data)
        if getattr(resp, "status_code", None) != 200:
            raise RuntimeError(f"llm http {getattr(resp, 'status_code', '')}")
        logger.info(f"[KBChat] 总结响应: status={resp.status_code}")
        try:
            resp_json = resp.json()
        except Exception:
            resp_json = {}
        result = _extract_llm_content(resp_json) or ""
        result = result.strip()
        # 若返回看似是JSON，尝试提取
        if result.startswith("{") and result.endswith("}"):
            try:
                obj = json.loads(result)
                result = (obj.get("summary") or result).strip()
            except Exception:
                pass
        return result
    except Exception as e:
        logger.error(f"[KBChat] 总结功能出错: {str(e)}")
        raise


def _simple_summary(user_input: str, max_len: int = 20) -> str:
    """
    本地快速生成 summary（不调用大模型），用于减少一次 LLM 调用。
    规则：去掉空白，截断到 max_len。
    """
    try:
        t = re.sub(r"\s+", "", str(user_input or "").strip())
        if not t:
            return ""
        return t if len(t) <= max_len else t[:max_len]
    except Exception:
        return ""


async def kb_chat(
    query: str,
    mode: Literal["local_kb", "temp_kb", "search_engine"] = "local_kb",
    kb_name: str = "",
    use_rag: bool = True,
    enable_thinking: bool = True,
    top_k: int = 5,
    score_threshold: float = 0.5,
    history: List[History] = None,
    stream: bool = False,
    model: str = None,
    temperature: float = 0.7,
    max_tokens: Optional[int] = 2048,
    prompt_name: str = "default",
    return_direct: bool = False,
    request: Request = None,
):
    history = history or []
    history = [History.from_data(h) if not isinstance(h, History) else h for h in history]

    # 统一使用 config.yml 的 LLM 段（OpenAI 兼容 /v1/chat/completions）。
    # 注意：enable_thinking 在此版本中不再影响模型选择（传 True/False/不传都一样）。
    llm_cfg = _get_llm_config() or {}
    api_base = str(llm_cfg.get("url", "") or "").rstrip("/")
    api_key = str(llm_cfg.get("api_key", "") or "").strip()
    cfg_model = str(llm_cfg.get("model_name", "") or "").strip()
    if not api_base:
        raise ValueError("配置缺少 LLM.url")
    if not cfg_model:
        raise ValueError("配置缺少 LLM.model_name")
    model = cfg_model

    # OpenAI 兼容接口
    url = f"{api_base}/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"} if api_key else {"Content-Type": "application/json"}

    async def knowledge_base_chat_iterator() -> AsyncIterable[str]:
        try:
            # summary 字段保持返回，但不再单独调用 LLM
            summary_text = _simple_summary(query) or ""

            source_documents: List[str] = []
            docs: List[Dict[str, str]] = []

            if use_rag and mode == "local_kb" and kb_name:
                docs, source_documents = _search_kb(query, kb_name, top_k)
            else:
                source_documents = []

            if return_direct:
                # 与 self-chatchat 行为对齐：返回 top_k 条 choices，每条一个 message.content
                choices: List[Dict[str, Any]] = []
                for d in docs[:top_k]:
                    content_text = d.get("content", "")
                    # 为每条content解析 module/route
                    module, route = '', ''
                    refer_doc = content_text
                    for i in module_list:
                        if str(i) in refer_doc:
                            if ',' in i:
                                module, route = i.split(',')
                                module = module.lstrip('[')
                                route = route.rstrip(']').strip()
                                break
                            else:
                                module = i.lstrip('[').rstrip(']')
                                break
                    choices.append({
                        "message": {
                            "content": content_text,
                            "module": module,
                            "route": route,
                            "summary": summary_text  # 始终包含
                        }
                    })
                payload = {
                    "code": "000000",
                    "message": "success",
                    "moreInfo": "",
                    "choices": choices
                }
                yield json.dumps(payload, ensure_ascii=False)
                return

            context = "\n\n".join([d.get("content", "") for d in docs])

            # 模块/路由提取（优先使用metadata，其次正则兜底，最后回退kb_name）
            module, route = '', ''
            # 1) 直接从第一条含有module/route的文档metadata取
            for d in docs or []:
                m_meta = (d.get("module") or "").strip()
                r_meta = (d.get("route") or "").strip()
                if m_meta or r_meta:
                    module = m_meta
                    route = r_meta
                    break
            # 2) 正则从上下文中提取如 [module, route] 或 [module]
            if not module and not route:
                try:
                    import re as _re
                    m = _re.search(r"\[([^\],]+)(?:,\s*([^\]]+))?\]", context or "")
                    if m:
                        module = (m.group(1) or "").strip()
                        if m.lastindex and m.lastindex >= 2 and m.group(2):
                            route = (m.group(2) or "").strip()
                except Exception:
                    pass
            # 3) 回退：至少保证 module 不为空（使用 kb_name）
            if not module:
                module = kb_name or ""

            # 提示词模板（来自本模块 prompt_settings.yaml 的 rag 组）
            effective_prompt_name = (prompt_name or "default") if docs else "empty"
            prompt_template = get_prompt_template("rag", effective_prompt_name) or "【已知信息】{{context}}\n\n【问题】{{question}}\n"
            final_user_content = _render_jinja_like(prompt_template, {"context": context, "question": query})
            try:
                logger.info(f"生成LLM提示词: 模板={effective_prompt_name}, 长度={len(final_user_content)}")
            except Exception:
                pass

            messages = []
            # 历史消息
            messages.extend([h.to_message() for h in history])
            # 当前问题
            messages.append({"role": "user", "content": final_user_content})
            
            logger.info(f"messages: {messages}")
            
            data = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "stream": bool(stream),
            }

            logger.info(f"发送LLM请求: url={url}, model={model}, stream={bool(stream)}")
            resp = requests.post(url, headers=headers, json=data, stream=bool(stream))
            logger.info(f"LLM响应: status={resp.status_code}")
            if getattr(resp, "status_code", None) != 200:
                raise RuntimeError(f"llm http {getattr(resp, 'status_code', '')}")
            if not stream:
                try:
                    logger.info(f"LLM响应: {resp.json()}")
                except Exception:
                    pass

            if stream:
                # 首包：若无检索结果，注入提示文案
                first_docs = source_documents if docs else ["未找到相关文档，该回答为大模型自身能力解答。"]
                first = OpenAIChatOutput(
                    id=f"chat{uuid.uuid4()}", object="chat.completion.chunk", content="",
                    role="assistant", model=model, docs=first_docs
                )
                yield first.model_dump_json()

                total_chars = 0
                for line in resp.iter_lines():
                    if not line:
                        continue
                    try:
                        line_str = line.decode("utf-8").strip()
                        if not line_str:
                            continue
                        if line_str.startswith("data:"):
                            line_str = line_str[len("data:"):].strip()
                        if line_str in ("[DONE]", "data: [DONE]"):
                            logger.info("LLM流式标记完成")
                            break
                        obj = json.loads(line_str)
                    except Exception:
                        continue
                    content = _extract_llm_content(obj)
                    if content:
                        total_chars += len(content)
                        yield OpenAIChatOutput(
                            id=f"chat{uuid.uuid4()}", object="chat.completion.chunk", content=content,
                            role="assistant", model=model
                        ).model_dump_json()
                    if obj.get("done") is True:
                        logger.info(f"LLM流式完成，累计输出字符数: {total_chars}")
                        break
                return
            else:
                try:
                    resp_json = resp.json()
                except Exception:
                    resp_text = resp.text
                    logger.warning(f"LLM返回非JSON，长度={len(resp_text)}，前500字符=\n{resp_text[:500]}")
                    resp_json = {}
                # 记录返回结构的顶层键，便于定位兼容问题
                try:
                    logger.info(f"LLM返回JSON顶层键: {list(resp_json.keys())}")
                except Exception:
                    pass
                result_text = _extract_llm_content(resp_json)
                answer = (result_text or "").strip()
                if not answer:
                    try:
                        dump_preview = json.dumps(resp_json, ensure_ascii=False)[:800]
                        logger.warning(f"未解析到LLM内容，返回体预览: {dump_preview}")
                    except Exception:
                        pass
                try:
                    _ans_preview = answer[:400]
                    logger.info(f"LLM非流式完成，输出长度={len(answer)}\n{_ans_preview}")
                except Exception:
                    pass
                ret = OpenAIChatOutput(
                    id=f"chat{uuid.uuid4()}", object="chat.completion", content=answer,
                    role="assistant", model=model, module=module, route=route
                )
                payload = ret.model_dump()
                # 非流：若无检索结果，注入提示文案
                payload["docs"] = source_documents if docs else ["未找到相关文档，该回答为大模型自身能力解答。"]
                # 将 summary 加入 choices[0].message 中，确保该字段存在
                try:
                    if isinstance(payload.get("choices"), list) and payload["choices"]:
                        msg = payload["choices"][0].get("message", {})
                        if isinstance(msg, dict):
                            msg["summary"] = summary_text
                        else:
                            payload["choices"][0]["message"] = {"content": answer, "module": module, "route": route, "summary": summary_text}
                    else:
                        payload["choices"] = [{"message": {"content": answer, "module": module, "route": route, "summary": summary_text}}]
                except Exception:
                    pass
                yield json.dumps(payload, ensure_ascii=False)
                return
        except Exception as e:
            logger.error(f"error in knowledge chat: {e}")
            yield json.dumps({"code": "000001", "message": "error", "moreInfo": str(e)})
            return

    if stream:
        return EventSourceResponse(knowledge_base_chat_iterator())
    else:
        return await knowledge_base_chat_iterator().__anext__()


def kb_chat_sync(
    query: str,
    mode: str = "local_kb",
    kb_name: str = "",
    use_rag: bool = True,
    enable_thinking: bool = True,
    top_k: int = 5,
    score_threshold: float = 0.5,
    history: List[Dict] = None,
    stream: bool = False,
    model: str = None,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    prompt_name: str = "default",
    return_direct: bool = False,
):
    history = history or []

    async def run_async():
        return await kb_chat(
            query=query,
            mode=mode,
            kb_name=kb_name,
            use_rag=use_rag,
            enable_thinking=enable_thinking,
            top_k=top_k,
            score_threshold=score_threshold,
            history=[History.from_data(h) for h in history],
            stream=stream,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            prompt_name=prompt_name,
            return_direct=return_direct,
        )

    if stream:
        return asyncio.run(run_async())
    else:
        return asyncio.run(run_async())