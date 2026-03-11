# coding:utf-8
import os
# 设定GPU
os.environ['CUDA_VISIBLE_DEVICES'] = '6'
import json
import logging
import shutil
import inspect
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Body, FastAPI, Request
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse, Response
from typing import List, Optional, Literal, Dict, Any
from fastapi.middleware.cors import CORSMiddleware

# 确保项目根目录在 PYTHONPATH（与 generate_service.py 保持一致）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.log_set import LogManager
# guide_assistant 相关模块
from src.guide_assistant.kb_chat_full import kb_chat as ga_kb_chat, History as GAHistory
# YC Guide 集合名（与入库保持一致）
from src.config.generate_rag_config import YC_GUIDE_COLLECTION_NAME
# 基础对话
from src.guide_assistant.basic_chat import (
    ChatRequest as BasicChatRequest,
    basic_chat as basic_chat_func,
    simple_chat as simple_chat_func,
)
# from src.basic_chat_fixed_v2 import basic_chat, simple_chat, ChatRequest  # 注释：暂时下线基础对话相关

router = APIRouter()

logger = LogManager.get_logger("ChatService")
logger_kb_chat = logger.getChild("kb_chat")
logger_basic_chat = logger.getChild("basic_chat")
# logger_simple_chat = logger.getChild("simple_chat")  # 接口下线
logger_kb_manage = logger.getChild("knowledge_base")

# 降噪：不输出 urllib3 的 DEBUG 请求日志
logging.getLogger("urllib3").setLevel(logging.WARNING)

# 无需 self-chatchat 依赖


def _get_yc_guide_source_dir() -> str:
    import yaml  # type: ignore
    cfg_path = str(_PROJECT_ROOT / "config.yml")
    with open(cfg_path, "r", encoding="utf-8") as _f:
        _cfg_all = yaml.safe_load(_f) or {}
    source_dir = (_cfg_all.get("YC_GUIDE_SOURCE_DIR") or "").strip() if isinstance(_cfg_all, dict) else ""
    return source_dir


def _get_collection_entity_count(rag_core, collection_name: str) -> int:
    try:
        stats = rag_core.milvus_ops.client.get_collection_stats(collection_name=collection_name) or {}
    except Exception as e:
        if "ConnectionNotExist" in str(e) or "should create connection first" in str(e):
            rag_core.milvus_ops = rag_core._create_milvus_ops()
            stats = rag_core.milvus_ops.client.get_collection_stats(collection_name=collection_name) or {}
        else:
            raise
    if isinstance(stats, dict) and "row_count" in stats:
        return int(stats["row_count"])
    return 0


def _has_collection(rag_core, collection_name: str) -> bool:
    try:
        return bool(rag_core.milvus_ops.client.has_collection(collection_name))
    except Exception as e:
        if "ConnectionNotExist" in str(e) or "should create connection first" in str(e):
            rag_core.milvus_ops = rag_core._create_milvus_ops()
            return bool(rag_core.milvus_ops.client.has_collection(collection_name))
        raise


def _load_yc_guide_kb_if_needed(rag_core):
    source_dir = _get_yc_guide_source_dir()
    if not source_dir:
        raise ValueError("config.yml 未配置 YC_GUIDE_SOURCE_DIR")

    collection_name = YC_GUIDE_COLLECTION_NAME
    logger_kb_manage.info("YC Guide 入库检查: collection=%s", collection_name)

    exists = _has_collection(rag_core, collection_name)

    if not exists:
        logger_kb_manage.info("集合不存在，创建: %s", collection_name)
        from src.guide_assistant.kb_storage.kb_storage import YcGuideStorage
        storage = YcGuideStorage(rebuild=False)
        storage.close()
        logger_kb_manage.info("集合创建完成: %s", collection_name)

    if _has_collection(rag_core, collection_name):
        entity_count = _get_collection_entity_count(rag_core, collection_name)
        if entity_count > 0:
            logger_kb_manage.info("集合已有数据，跳过入库: %s (%s)", collection_name, entity_count)
            return

    logger_kb_manage.info("集合无数据，开始入库: source_dir=%s", source_dir)

    from src.guide_assistant.kb_storage.paragraph_splitter import build_docs_by_paragraph
    from src.guide_assistant.kb_storage.kb_storage import YcGuideStorage
    documents = build_docs_by_paragraph(source_dir=source_dir)
    logger_kb_manage.info("分块完成: %s", len(documents))
    if not documents:
        raise ValueError(f"YC_GUIDE_SOURCE_DIR 目录下无可入库数据: {source_dir}")
    storage = YcGuideStorage(rebuild=False)
    try:
        storage_result = storage.store_documents(documents)
        logger_kb_manage.info("入库完成: %s", storage_result)
    finally:
        storage.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动阶段打印与日志（与 generate_service 对齐）
    print("🚀 启动 ChatService...", flush=True)
    try:
        logger.info("ChatService 初始化开始")
    except Exception:
        pass
    # 轻量化的 RAG 初始化（仅加载依赖与连接，不做重建/全量检查；失败不阻断）
    try:
        print("🚀 启动期初始化RAG系统...", flush=True)
        try:
            logger.info("ChatService 启动期初始化 RAG/Embedding 开始")
        except Exception:
            pass
        from src.rag_service.rag_langchain import get_rag_core_instance  # type: ignore
        rag_core = get_rag_core_instance()
        # 轻量路径：避免触发 should_rebuild 及大规模数据加载
        rag_core._setup_embeddings()
        rag_core.milvus_ops = rag_core._create_milvus_ops()
        rag_core._setup_collection_simple()
        rag_core._setup_vectorstore()
        _ = rag_core._check_existing_vectorstore()
        rag_core._setup_retriever()
        rag_core._setup_rerank_model()
        rag_core._initialized = True
        try:
            _load_yc_guide_kb_if_needed(rag_core)
        except Exception as _kb_err:
            logger_kb_manage.warning("启动期入库失败: %s", str(_kb_err))
        print("✅ RAG系统初始化完成", flush=True)
        try:
            logger.info("ChatService 启动期初始化完成（轻量）")
        except Exception:
            pass
    except Exception as _init_err:
        try:
            logger.warning("ChatService RAG 初始化失败: %s", str(_init_err))
        except Exception:
            pass
    print("✅ ChatService 启动准备完成", flush=True)
    yield

@router.get("/healthCheck")
def health_check():
    return "OK"


@router.post("/test_agent/v1/basic_chat", summary="基础对话", include_in_schema=False)
async def basic_chat_api(
    body: Dict[str, Any] = Body(
        default={
            "user_input": "你好",
            "summary_user_input": True,
            "stream": False,
            "model": "deepseek-r1:7b",
        }
    )
) -> Response:
    try:
        # 根据入参选择模型（以 config.yml 的 LLM_78 段为准）
        try:
            import yaml  # type: ignore
            cfg_path = str(_PROJECT_ROOT / "config.yml")
            with open(cfg_path, "r", encoding="utf-8") as _f:
                _cfg_all = yaml.safe_load(_f) or {}
            llm78 = _cfg_all.get("LLM_78", {}) if isinstance(_cfg_all, dict) else {}
            model_chat = (llm78.get("model_chat") or "").strip()
            model_name = (llm78.get("model_name") or "").strip()
            req_model = (body or {}).get("model", "deepseek-r1:7b")
            if req_model == "deepseek-r1:7b" and model_chat:
                body["model"] = model_chat
            elif req_model == "qwen2.5:14b-instruct" and model_name:
                body["model"] = model_name
        except Exception:
            pass
        try:
            req = BasicChatRequest(**(body or {}))
        except Exception as e:
            return JSONResponse({'code': '000011', 'success': False, 'message': f'入参错误: {e}', 'data': {}})
        result = basic_chat_func(req)
        return JSONResponse(result)
    except Exception as e:
        try:
            logger_basic_chat.error("/test_agent/basic_chat 错误: %s", str(e))
        except Exception:
            pass
        return JSONResponse({'code': '000011', 'success': False, 'message': str(e), 'data': {}})


@router.post("/test_agent/v1/simple_chat", summary="基础对话（简）", include_in_schema=False)
async def simple_chat_api(
    body: Dict[str, Any] = Body(default={"user_input": "你好"})
) -> Response:
    try:
        user_input = (body or {}).get("user_input", "你好")
        answer = simple_chat_func(user_input)
        return JSONResponse({'code': '000000', 'success': True, 'message': 'success', 'data': {'answer': answer}})
    except Exception as e:
        try:
            logger_basic_chat.error("/test_agent/simple_chat 错误: %s", str(e))
        except Exception:
            pass
        return JSONResponse({'code': '000011', 'success': False, 'message': str(e), 'data': {}})


@router.post(
    "/test_agent/v1/kb_chat",
    summary="知识库对话",
    openapi_extra={
        "requestBody": {
            "content": {
                "application/json": {
                    "examples": {
                        "use_rag_true": {
                            "summary": "启用RAG检索（use_rag=true）",
                            "value": {
                                "query": "AI生成测试点",
                                "kb_name": "yc_guidebook",
                                "top_k": 3,
                                "use_rag": True
                            },
                        },
                        "use_rag_false": {
                            "summary": "关闭RAG检索（use_rag=false）",
                            "value": {
                                "query": "你是谁",
                                "use_rag": False
                            },
                        },
                    },
                }
            }
        }
    },
)
async def guide_assistant_kb_chat(
    query: str = Body(..., description="用户输入", examples=["AI生成测试点"]),
    mode: Literal["local_kb", "temp_kb", "search_engine"] = Body("local_kb", description="知识来源"),
    kb_name: str = Body(YC_GUIDE_COLLECTION_NAME, description="mode=local_kb时为知识库名称；temp_kb时为临时知识库ID，search_engine时为搜索引擎名称", examples=[YC_GUIDE_COLLECTION_NAME]),
    use_rag: bool = Body(..., description="是否启用RAG检索（必选，False时等同基础对话）"),
    enable_thinking: bool = Body(True, description="是否启用思考模型：True 用 LLM_78.model_chat（deepseek），False 用 LLM_78.model_name（qwen2.5）"),
    top_k: int = Body(5, description="匹配向量数"),
    score_threshold: float = Body(
        0.5,
        description="知识库匹配相关度阈值，取值范围在0-1之间，SCORE越小，相关度越高，取到1相当于不筛选，建议设置在0.5左右",
        ge=0,
        le=2,
    ),
    history: List[Dict] = Body(
        [],
        description="历史对话",
        examples=[[
            {"role": "user", "content": "我们介绍一下自己吧"},
            {"role": "assistant", "content": "我是一个算法工程师"}
        ]],
    ),
    stream: bool = Body(False, description="非流式输出"),
    model: str = Body("default", description="LLM 模型名称。"),
    temperature: float = Body(0.7, description="LLM 采样温度", ge=0.0, le=2.0),
    max_tokens: Optional[int] = Body(2048, description="限制LLM生成Token数量，默认None代表模型最大值"),
    prompt_name: str = Body("default", description="使用的prompt模板名称(在prompt_settings.yaml中配置)"),
    return_direct: bool = Body(False, description="直接返回检索结果，不送入 LLM"),
    request: Request = None,
):
    try:
        ga_history = [GAHistory.from_data(h) for h in (history or [])]
        # 条件必填校验：use_rag=True 时，kb_name 与 top_k 必须有效
        if use_rag:
            if not isinstance(kb_name, str) or not kb_name.strip():
                return JSONResponse({'code': '000011', 'success': False, 'message': 'use_rag 为 True 时必须提供有效的 kb_name', 'data': []})
            try:
                _tk = int(top_k)
                if _tk <= 0:
                    raise ValueError("top_k must be > 0")
            except Exception:
                return JSONResponse({'code': '000011', 'success': False, 'message': 'use_rag 为 True 时 top_k 必须为正整数', 'data': []})
        result = await ga_kb_chat(
            query=query,
            mode=mode,
            kb_name=kb_name,
            use_rag=use_rag,
            enable_thinking=enable_thinking,
            top_k=top_k,
            score_threshold=score_threshold,
            history=ga_history,
            stream=stream,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            prompt_name=prompt_name,
            return_direct=return_direct,
            request=request,
        )
        # 非流式：下游返回的是JSON字符串，这里包装为JSONResponse保持与其他接口一致
        if isinstance(result, str):
            try:
                return JSONResponse(json.loads(result))
            except Exception:
                # 若非合法JSON，按纯文本返回
                return Response(content=result, media_type="application/json")
        return result
    except Exception as e:
        try:
            logger_kb_chat.error("/test_agent/kb_chat 错误: %s", str(e))
        except Exception:
            pass
        return JSONResponse({'code': '000011', 'success': False, 'message': str(e), 'data': []})


class KBRequest(BaseModel):
    source_dir: Optional[str] = Field(None, description="已废弃：忽略，使用 config.yml 的 YC_GUIDE_SOURCE_DIR")


@router.post("/test_agent/v1/knowledge_base", summary="知识库：分块并入库 YC Guide 文档", include_in_schema=False)
async def build_yc_guide_kb(body: KBRequest):
    # 分块并入库 YC Guide 文档
    try:
        # 临时加入 RAG_workspace_public_forEval 至 sys.path
        # 入库源目录（写死为 config.yml）
        source_dir = _get_yc_guide_source_dir()
        if not source_dir:
            return JSONResponse({'code': '000011', 'success': False, 'message': 'config.yml 未配置 YC_GUIDE_SOURCE_DIR', 'data': {}})
        if not os.path.exists(source_dir):
            return JSONResponse({'code': '000011', 'success': False, 'message': f'source_dir 不存在: {source_dir}', 'data': {}})
        if not os.path.isdir(source_dir):
            return JSONResponse({'code': '000011', 'success': False, 'message': f'source_dir 不是目录: {source_dir}', 'data': {}})
        if not os.access(source_dir, os.R_OK):
            return JSONResponse({'code': '000011', 'success': False, 'message': f'source_dir 不可读: {source_dir}', 'data': {}})

        from src.rag_service.rag_langchain import get_rag_core_instance  # type: ignore
        rag_core = get_rag_core_instance()
        if not hasattr(rag_core, "milvus_ops") or getattr(rag_core, "milvus_ops", None) is None:
            rag_core.milvus_ops = rag_core._create_milvus_ops()
        _load_yc_guide_kb_if_needed(rag_core)
        storage_result = {"status": "success"}
        collection_stats = rag_core.milvus_ops.client.get_collection_stats(collection_name=YC_GUIDE_COLLECTION_NAME) or {}

        return JSONResponse({
            'code': '000000',
            'success': True,
            'message': 'success',
            'data': {
                'processing': {
                    'documents_processed': 0,
                    'chunk_size': 200,
                    'chunk_overlap': 20,
                },
                'storage': storage_result,
                'collection_stats': collection_stats,
            }
        })
    except Exception as e:
        try:
            logger.error("knowledge_base 构建失败: %s", str(e))
        except Exception:
            pass
        return JSONResponse({
            'code': '000011',
            'success': False,
            'message': str(e),
            'data': {}
        })


app = FastAPI(lifespan=lifespan)
app.include_router(router)
# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=20400)
    args = parser.parse_args()

    uvicorn.run(app, host=args.host, port=args.port, log_level="debug")
