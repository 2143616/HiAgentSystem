#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HiAgentSystem Web API Application
提供 Agent 流式执行和文件下载 API
"""
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel
import os
import sys

# 添加项目根目录到路径
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
sys.path.insert(0, ROOT_DIR)

from src.services import service


# 创建 FastAPI 应用
app = FastAPI(
    title="HiAgentSystem API",
    description="AI Agent System for Test Outline Generation",
    version="1.0.0"
)

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TaskRequest(BaseModel):
    requirement: str


@app.post("/api/agent/execute")
async def execute_agent(request: TaskRequest):
    """
    流式执行 Agent
    
    请求体:
        requirement: str - 测试需求描述
    
    返回:
        SSE 流式响应
    """
    if not request.requirement.strip():
        raise HTTPException(status_code=400, detail="requirement is required")
    
    return StreamingResponse(
        service.stream_execute(request.requirement),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@app.get("/api/agent/download/latest")
async def download_latest_xmind():
    """
    下载最新生成的 xmind 文件
    
    返回:
        xmind 文件流
    """
    file_path = service.get_latest_xmind_file()
    
    if not file_path or not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="No xmind file found")
    
    filename = os.path.basename(file_path)
    return FileResponse(
        file_path,
        media_type="application/x-xmind",
        filename=filename,
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Content-Length": str(os.path.getsize(file_path)),
        }
    )


@app.get("/api/agent/status")
async def get_status():
    """
    获取 Agent 状态
    
    返回:
        agent 初始化状态和最新文件信息
    """
    latest_file = service.get_latest_xmind_file()
    return {
        "status": "ready",
        "initialized": service._initialized,
        "latest_xmind": os.path.basename(latest_file) if latest_file else None,
    }


@app.get("/api/health")
async def health_check():
    """健康检查接口"""
    return {"status": "ok", "service": "HiAgentSystem"}


@app.get("/")
async def root():
    """根路径"""
    return {
        "message": "HiAgentSystem API",
        "docs": "/docs",
        "health": "/api/health"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
