#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HiAgentSystem Web API Application
提供 Agent 流式执行和文件下载 API
"""
#http://127.0.0.1:8000/
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel
from typing import Literal
import os
import sys
import logging

# 添加项目根目录到路径
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
sys.path.insert(0, ROOT_DIR)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    force=True,
)

from src.services import service
from src.services.defect_recommendation_service import DefectRecommendationService
from src.services.store_knowledge_service import StoreKnowledgeService
from src.tools.fastapi_tools import setup_offline_swagger
from src.web.kb_openapi_routes import router as kb_openapi_router

logger = logging.getLogger(__name__)

# 创建 FastAPI 应用
app = FastAPI(
    title="HiAgentSystem API",
    description="AI Agent System for Test Outline Generation",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
)
setup_offline_swagger(app, ROOT_DIR)

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 知识库 OpenAPI 路由
app.include_router(kb_openapi_router)


class TaskRequest(BaseModel):
    requirement: str


class StoreKnowledgeRequest(BaseModel):
    file_path: str
    type: Literal[1, 2, 3]
    status: bool = False


class DefectRecommendationRequest(BaseModel):
    file_path: str


#需求大纲生成（SSE流式）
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

#下载最新 XMind 文件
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

#查询 Agent 状态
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

#知识入库
@app.post("/api/agent/knowledge_storage")
async def store_knowledge(request: StoreKnowledgeRequest):
    logger.info(
        "knowledge_storage request:file_path=%s,type=%s,status=%s",
        request.file_path,
        request.type,
        request.status,
    )
    try:
        result = StoreKnowledgeService.store(file_path=request.file_path, type=request.type, status=request.status)
        logger.info(
            "knowledge_storage success:file_path=%s,type=%s,record_count=%s,vector_count=%s,upsert_count=%s",
            request.file_path,
            result["type"],
            result["record_count"],
            result["vector_count"],
            result["upsert"]["count"],
        )
        return result
    except Exception as e:
        logger.exception(
            "knowledge_storage failed:file_path=%s,type=%s,error=%s",
            request.file_path,
            request.type,
            str(e),
        )
        raise

#缺陷推荐
@app.post("/api/agent/defect_recommendation")
async def defect_recommendation(request: DefectRecommendationRequest):
    logger.info("defect_recommendation request:file_path=%s", request.file_path)
    try:
        result = DefectRecommendationService.recommend(file_path=request.file_path)
        logger.info(
            "defect_recommendation success:file_path=%s,result_count=%s",
            request.file_path,
            len(result),
        )
        return result
    except Exception as e:
        logger.exception(
            "defect_recommendation failed:file_path=%s,error=%s",
            request.file_path,
            str(e),
        )
        raise

#用例推荐
@app.post("/api/agent/case_recommendation")
async def case_recommendation():
    return None

#用例修订
@app.post("/api/agent/case_revision")
async def case_revision():
    return None

#用例补充
@app.post("/api/agent/case_supplement")
async def case_supplement():
    return None

#健康检查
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
