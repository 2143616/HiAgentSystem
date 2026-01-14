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
from typing import AsyncIterable, List, Optional, Literal, Dict, Any, Union, Tuple
import yaml

import requests
from fastapi import Request
from sse_starlette.sse import EventSourceResponse

from src.rag_service.rag_langchain import get_rag_core_instance
# 导入日志配置
from src.log_set import LogManager

# 使用项目统一日志配置
logger = LogManager.get_logger("GuideKBChat")

# ---- 配置加载 ----
def _find_config_yml() -> Optional[str]:
    base = os.path.dirname(os.path.abspath(__file__))
    # 向上查找直到根目录
    cur = base
    tried = set()
    while True:
        if cur in tried:
            break
        tried.add(cur)
        p = os.path.join(cur, "..", "..", "config.yml")
        p = os.path.abspath(p)
        if os.path.isfile(p):
            return p
        parent = os.path.abspath(os.path.join(cur, ".."))
        if parent == cur:
            break
        cur = parent
    # 兜底：尝试项目根目录下的 config.yml（假定当前文件位于 src/...）
    p2 = os.path.abspath(os.path.join(base, "..", "..", "..", "config.yml"))
    return p2 if os.path.isfile(p2) else None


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
    # 使用 RAGCoreService 方式进行检索：仅确保 embeddings 和 milvus_ops 就绪
    try:
        rag = get_rag_core_instance()

        # 只加载 embedding 和数据库连接，不触发重建检查
        if getattr(rag, "embeddings", None) is None:
            logger.info("加载Embedding模型...")
            rag._setup_embeddings()
        if not hasattr(rag, "milvus_ops") or getattr(rag, "milvus_ops", None) is None:
            logger.info("建立Milvus连接...")
            rag.milvus_ops = rag._create_milvus_ops()
        
        # 加载 Rerank
        if getattr(rag, "rerank_available", False) and getattr(rag, "rerank_model", None) is None:
            try:
                logger.info("加载Rerank模型...")
                rag._setup_rerank_model()
                logger.info("Rerank模型已加载")
            except Exception as e:
                logger.warning(f"加载Rerank模型失败: {e}")
      

        # 集合名优先来自 kb_name，否则从 config.yml；如仍为空则使用项目默认常量
        collection_name = kb_name
        if not collection_name:
            try:
                cfg = _load_config() or {}
                ga = cfg.get("GUIDE_ASSISTANT", {}) if isinstance(cfg, dict) else {}
                collection_name = ga.get("collection_name") or ""
            except Exception:
                collection_name = ""
        if not collection_name:
            try:
                from src.config.rag_config import YC_GUIDE_COLLECTION_NAME
                collection_name = YC_GUIDE_COLLECTION_NAME
            except Exception:
                collection_name = "yc_guidebook"

        logger.info(f"开始Milvus检索: collection={collection_name}, top_k={top_k}")
        raw_results = rag._custom_similarity_search(query, k=top_k, collection_names=[collection_name]) or []
        logger.info(f"Milvus检索完成，返回候选数: {len(raw_results)}")

        # 结果转换
        docs: List[Dict[str, str]] = []
        refs: List[str] = []
        for item in raw_results:
            try:
                if len(item) == 3:
                    doc, sim, _ = item
                else:
                    doc, sim = item
                content = getattr(doc, "page_content", "")
                meta = getattr(doc, "metadata", {}) if hasattr(doc, "metadata") else {}
                docs.append({
                    "content": content,
                    "source": meta.get("source", collection_name)
                })
                src_coll = meta.get("source_collection", collection_name)
                refs.append(f"集合: {src_coll} | 相似度: {sim}\n{content[:300]}")
            except Exception:
                continue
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


async def kb_chat(
    query: str,
    mode: Literal["local_kb", "temp_kb", "search_engine"] = "local_kb",
    kb_name: str = "",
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

    llm_cfg = _get_llm_config()
    api_base = llm_cfg.get("url", "").rstrip("/")
    api_key = llm_cfg.get("api_key", "")
    model = llm_cfg.get("model_name", "")

    url = f"{api_base}/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}

    async def knowledge_base_chat_iterator() -> AsyncIterable[str]:
        try:
            source_documents: List[str] = []
            docs: List[Dict[str, str]] = []

            if mode == "local_kb" and kb_name:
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
                            "route": route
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

            # 模块/路由提取（尽量兼容原逻辑）
            module, route = '', ''
            refer_doc = docs[0]["content"] if docs else ""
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
            logger.info(f"LLM响应: {resp.json()}")

            if stream:
                # 先吐出 docs
                first = OpenAIChatOutput(
                    id=f"chat{uuid.uuid4()}", object="chat.completion.chunk", content="",
                    role="assistant", model=model, docs=(source_documents or ["<span style='color:red'>未找到相关文档,该回答为大模型自身能力解答！</span>"] if not docs else source_documents)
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
                if not source_documents:
                    source_documents = ["<span style='color:red'>未找到相关文档,该回答为大模型自身能力解答！</span>"]
                payload = ret.model_dump()
                payload["docs"] = source_documents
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