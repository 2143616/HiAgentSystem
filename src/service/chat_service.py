# coding:utf-8
import warnings
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)

import os
import sys
import asyncio
from pathlib import Path

from fastapi import FastAPI, Body, Request
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional, Literal, Dict, Any


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

 

# 导入本项目的 RAG 核心服务用于知识库搜索
from src.rag_service.rag_langchain import get_rag_core_instance
from src.guide_assistant.kb_chat_full import kb_chat as ga_kb_chat, History as GAHistory  # type: ignore
from src.guide_assistant.basic_chat import ChatRequest as BasicChatRequest  # type: ignore
from src.guide_assistant.basic_chat import basic_chat as basic_chat_func  # type: ignore
from src.guide_assistant.basic_chat import simple_chat as simple_chat_func  # type: ignore
from src.config.rag_config import YC_GUIDE_COLLECTION_NAME

# 日志
from src.log_set import LogManager
logger = LogManager.get_logger("ChatService")
logger_kb_chat = logger.getChild("kb_chat")
logger_basic_chat = logger.getChild("basic_chat")

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

def _load_root_config() -> dict:
    try:
        import yaml  # type: ignore
    except Exception:
        return {}
    cfg_file = Path(__file__).resolve().parents[2] / "config.yml"
    if not cfg_file.exists():
        return {}
    try:
        with open(cfg_file, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}


def _yc_guide_collection_status() -> dict:
    try:
        from pymilvus import MilvusClient  # type: ignore
    except Exception:
        return {"exists": False, "row_count": None}

    cfg = _load_root_config() or {}
    db = (cfg.get("Database") or {}) if isinstance(cfg, dict) else {}
    url = str(db.get("url", "") or "").strip()
    token = str(db.get("token", "") or "").strip()
    db_name = db.get("db_name")
    if not url:
        return {"exists": False, "row_count": None}

    uri = url if url.startswith("http") else f"http://{url}"
    try:
        client = MilvusClient(uri=uri, token=token, db_name=db_name) if db_name else MilvusClient(uri=uri, token=token)
    except Exception:
        return {"exists": False, "row_count": None}

    try:
        try:
            exists = bool(client.has_collection(YC_GUIDE_COLLECTION_NAME))
        except Exception:
            exists = False
        if not exists:
            return {"exists": False, "row_count": 0}
        stats = client.get_collection_stats(YC_GUIDE_COLLECTION_NAME) or {}
        row_count_raw = stats.get("row_count", 0)
        try:
            row_count = int(row_count_raw)
        except Exception:
            row_count = 0
        return {"exists": True, "row_count": row_count}
    finally:
        try:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                close_fn()
        except Exception:
            pass


def _yc_guide_collection_has_data() -> bool:
    st = _yc_guide_collection_status() or {}
    try:
        return bool(st.get("exists")) and int(st.get("row_count") or 0) > 0
    except Exception:
        return False


@app.on_event("startup")
async def _startup_load_yc_guide_kb():
    try:
        cfg = _load_root_config() or {}
        source_dir = str((cfg.get("YC_GUIDE_SOURCE_DIR", "") if isinstance(cfg, dict) else "") or "").strip()
        if not source_dir:
            return

        def _job():
            try:
                st = _yc_guide_collection_status() or {}
                if st.get("exists"):
                    try:
                        logger.info("集合 %s 已存在", YC_GUIDE_COLLECTION_NAME)
                    except Exception:
                        pass
                if bool(st.get("exists")) and int(st.get("row_count") or 0) > 0:
                    try:
                        logger.info("集合 %s 数据已存在(row_count=%s)，跳过插入", YC_GUIDE_COLLECTION_NAME, st.get("row_count"))
                    except Exception:
                        pass
                    return
                try:
                    logger.info("开始加载 YC Guide 文档入库: source_dir=%s, collection=%s", source_dir, YC_GUIDE_COLLECTION_NAME)
                except Exception:
                    pass
                from src.guide_assistant.kb_storage.para_chunk import build_paragraph_documents
                from src.guide_assistant.kb_storage.kb_storage import YcGuideStorage

                documents = build_paragraph_documents(source_dir=source_dir)
                storage = YcGuideStorage(rebuild=False)
                try:
                    storage.store_documents(documents)
                finally:
                    try:
                        storage.close()
                    except Exception:
                        pass
            except Exception as e:
                try:
                    logger.error("startup load yc guide kb failed: %s", str(e))
                except Exception:
                    pass

        loop = asyncio.get_running_loop()
        loop.run_in_executor(None, _job)
    except Exception as e:
        try:
            logger.error("startup load yc guide kb failed: %s", str(e))
        except Exception:
            pass

# request models
class KBChatRequest(BaseModel):
    query: str = Field(..., description="用户输入", examples=["AI生成测试点"])
    kb_name: str = Field(default=YC_GUIDE_COLLECTION_NAME, description="知识库名称")
    top_k: int = Field(default=5, description="匹配向量数")

# === 迁移的 /test_agent/v1/kb_chat 接口（与 src/guide_assistant/api.py 入参与行为保持一致） ===
@app.post("/test_agent/v1/kb_chat", summary="知识库对话")
async def guide_assistant_kb_chat(
    body: KBChatRequest = Body(...),
    request: Request = None,
):
    try:
        query = (body.query or "").strip()
        if not query:
            return JSONResponse({'code': '000001', 'success': False, 'message': '查询内容不能为空', 'data': []})
        kb_name = body.kb_name or YC_GUIDE_COLLECTION_NAME
        top_k = int(body.top_k or 5)
        return await ga_kb_chat(
            query=query,
            mode="local_kb",
            kb_name=kb_name,
            top_k=top_k,
            score_threshold=0.5,
            history=[],
            stream=False,
            model="default",
            temperature=0.7,
            max_tokens=2048,
            prompt_name="default",
            return_direct=False,
            request=request,
        )
    except Exception as e:
        try:
            logger_kb_chat.error("/test_agent/v1/kb_chat 错误: %s", str(e))
        except Exception:
            pass
        return JSONResponse({'code': '000011', 'success': False, 'message': str(e), 'data': []})


# === 基础对话（basic_chat） ===
@app.post("/test_agent/v1/basic_chat", summary="基础对话", include_in_schema=False)
async def basic_chat_api(
    body: Dict[str, Any] = Body(
        default={
            "user_input": "你好",
            "summary_user_input": True,
            "stream": False,
        }
    )
):
    try:
        try:
            req = BasicChatRequest(**(body or {}))
        except Exception as e:
            return JSONResponse({'code': '000011', 'success': False, 'message': f'入参错误: {e}', 'data': {}})

        result = basic_chat_func(req)
        # result 已为 { code, data, message } 结构
        return JSONResponse(result)
    except Exception as e:
        try:
            logger_basic_chat.error("/test_agent/v1/basic_chat 错误: %s", str(e))
        except Exception:
            pass
        return JSONResponse({'code': '000011', 'success': False, 'message': str(e), 'data': {}})


@app.post("/test_agent/v1/simple_chat", summary="基础对话（简）", include_in_schema=False)
async def simple_chat_api(
    body: Dict[str, Any] = Body(default={"user_input": "你好"})
):
    try:
        user_input = (body or {}).get("user_input", "你好")
        answer = simple_chat_func(user_input)
        return JSONResponse({'code': '000000', 'success': True, 'message': 'success', 'data': {'answer': answer}})
    except Exception as e:
        try:
            logger_basic_chat.error("/test_agent/v1/simple_chat 错误: %s", str(e))
        except Exception:
            pass
        return JSONResponse({'code': '000011', 'success': False, 'message': str(e), 'data': {}})

@app.post("/test_agent/v1/kb_chat1", summary="搜索yc知识库（RAG）", include_in_schema=False)
async def kb_chat_bridge(
    body: dict = Body(
        ...,
        example={
            "query": "你好",
            "kb_name": YC_GUIDE_COLLECTION_NAME,
            "top_k": 5,
            "metadata": {}
        }
    )
) -> Response:
    try:
        query = (body or {}).get("query", "")
        top_k = int((body or {}).get("top_k", 5) or 5)
        if not (query or "").strip():
            return JSONResponse({'code': '000001', 'success': False, 'message': '查询内容不能为空', 'data': []})

        rag = get_rag_core_instance()
        if not getattr(rag, "_initialized", False):
            try:
                rag.initialize(force_rebuild=False)
            except Exception:
                pass

        results = rag.search_knowledge(query, top_k=top_k)
        return JSONResponse({'code': '000000', 'success': True, 'message': 'success', 'data': results})
    except Exception as e:
        try:
            logger_kb_chat.error("kb_chat 错误: %s", str(e))
        except Exception:
            pass
        return JSONResponse({'code': '000011', 'success': False, 'message': str(e), 'data': []})


class KBRequest(BaseModel):
    source_dir: str = Field(
        ..., description="知识助手源目录（必填）",
        example="/workspace/data/raw/documents/yc_guide/content",
    )


@app.post("/test_agent/v1/knowledge_base", summary="知识库：分块并入库 YC Guide 文档", include_in_schema=False)
async def build_yc_guide_kb(body: KBRequest):
    try:
        st = _yc_guide_collection_status() or {}
        if st.get("exists"):
            try:
                logger.info("集合 %s 已存在", YC_GUIDE_COLLECTION_NAME)
            except Exception:
                pass
        if bool(st.get("exists")) and int(st.get("row_count") or 0) > 0:
            try:
                logger.info("集合 %s 数据已存在(row_count=%s)，跳过插入", YC_GUIDE_COLLECTION_NAME, st.get("row_count"))
            except Exception:
                pass
            return JSONResponse({
                'code': '000000',
                'success': True,
                'message': 'skipped',
                'data': {
                    'processing': {
                        'documents_processed': 0,
                    },
                    'storage': {'status': 'skipped', 'reason': 'collection_has_data', 'collection_name': YC_GUIDE_COLLECTION_NAME},
                    'collection_stats': {'exists': bool(st.get('exists')), 'row_count': st.get('row_count')},
                }
            })
        from src.guide_assistant.kb_storage.para_chunk import build_paragraph_documents
        from src.guide_assistant.kb_storage.kb_storage import YcGuideStorage

        documents = build_paragraph_documents(source_dir=body.source_dir)

        storage = YcGuideStorage(rebuild=False)
        try:
            storage_result = storage.store_documents(documents)
            collection_stats = storage.get_collection_stats()
        finally:
            try:
                storage.close()
            except Exception:
                pass

        return JSONResponse({
            'code': '000000',
            'success': True,
            'message': 'success',
            'data': {
                'processing': {
                    'documents_processed': len(documents),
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


if __name__ == "__main__":
    import argparse
    import uvicorn
    
    # 加载配置
    _cfg = _load_root_config()
    
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    
    # 从配置文件读取默认端口
    default_port = _cfg.get("Port", {}).get("chat", 20400)
    parser.add_argument("--port", type=int, default=default_port)
    
    parser.add_argument("--log_level", type=str, default="debug")
    args = parser.parse_args()
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level=args.log_level,
    )


