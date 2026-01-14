"""
Guide Assistant API接口
提供与self-chatchat兼容的kb_chat接口
"""

from __future__ import annotations

import asyncio
import json
from typing import List, Optional, Literal, Dict, Any
from fastapi import APIRouter, Body, Request
from sse_starlette.sse import EventSourceResponse

from .kb_chat_full import kb_chat, History

# 创建API路由
chat_router = APIRouter(prefix="/chat", tags=["chat"])

@chat_router.post("/kb_chat", summary="知识库对话")
async def search_docs_for_yc(
    query: str = Body(..., description="用户输入", examples=["你好"]),
    mode: Literal["local_kb", "temp_kb", "search_engine"] = Body("local_kb", description="知识来源"),
    kb_name: str = Body("", description="mode=local_kb时为知识库名称；temp_kb时为临时知识库ID，search_engine时为搜索引擎名称", examples=["测试03"]),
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
            {"role": "user",
            "content": "我们介绍一下自己吧"},
            {"role": "assistant",
            "content": "我是一个算法工程师"}]]
    ),
    stream: bool = Body(True, description="流式输出"),
    model: str = Body("default", description="LLM 模型名称。"),
    temperature: float = Body(0.7, description="LLM 采样温度", ge=0.0, le=2.0),
    max_tokens: Optional[int] = Body(
        2048,
        description="限制LLM生成Token数量，默认None代表模型最大值"
    ),
    prompt_name: str = Body(
        "default",
        description="使用的prompt模板名称(在prompt_settings.yaml中配置)"
    ),
    return_direct: bool = Body(False, description="直接返回检索结果，不送入 LLM"),
    request: Request = None,
):
    """
    知识库对话接口，完全兼容self-chatchat的kb_chat接口
    """
    # 调用完全复现的kb_chat函数
    result = await kb_chat(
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
        request=request
    )
    
    return result