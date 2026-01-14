import os
import sys
from pathlib import Path

# 项目根目录（TestAgent）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from fastapi import FastAPI, WebSocket, HTTPException, Query, Depends, Body
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.websockets import WebSocketDisconnect
from pydantic import BaseModel, Field
import asyncio
import json
import uuid
from typing import Optional, List, Dict, Any
import time
import re
import logging
from src.log_set import LogManager
from src.test_result_generation import result_generate
from src.test_result_generation import test_generate_stytem

# 日志配置（与 generate_service_1118 风格一致）
logger = LogManager.get_logger("TestResultService")


# ==============================
# FastAPI 实例
# ==============================
app = FastAPI(
    title="测试结果分析api",
    description="测试结果分析报告产出",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==============================
# 响应模型（严格匹配图片字段）
# ==============================
class DataPayload(BaseModel):
    session_id: str
    session_theme: Optional[str] = None
    processing_time: float
    summary: str


class ApiResponse(BaseModel):
    code: str = Field(default="000000", description="响应编码，000000为接口正常，其他为接口错误")
    success: bool = Field(default=True, description="提取成功标识")
    message: str = Field(default="", description="提示信息")
    time_stamp: str = Field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M:%S"), description="返回消息时间戳")
    data: DataPayload = Field(..., description="返回数据")


# ==============================
# 请求模型（保持原样）
# ==============================
class QueryRequest(BaseModel):
    mode: int
    user_input: Optional[str] = None
    session_id: Optional[str] = None
    business_data: Optional[List[Dict]] = None
    last_query_result: Optional[str] = None


# ==============================
# 全局系统实例
# ==============================
test_result_generate = test_generate_stytem.TestResultReport()
theme_extract = test_generate_stytem.extract_report_title


# ==============================
# 健康检查
# ==============================
@app.get("/healthCheck")
async def health_check():
    return {"status": "healthy"}
    

# ==============================
# 主接口（改造后返回 ApiResponse）
# ==============================
@app.post("/test_agent/v1/test_result_report", response_model=ApiResponse)
async def query(
    request: QueryRequest = Body(
        ...,
        example={
            "mode": 0,
            "user_input": "wll-test缺陷密度图进行智能分析",
            "session_id": "f4bdb2d183e84b02ba04c98475ac4e8c",
            "business_data": [
                {
                    "json_str": "[{\"主键id\":1722295,\"租户id\":\"dc9b7ebb77434612b2bf7eb15abe8e09\",\"缺陷密度\":6,\"登陆帐号\":\"1750c19e3c124656b6945236649d703a\",\"中文用户名\":\"测试租户一(tenant1_test1_admin)(tenant1_test1_admin)\",\"缺陷数量\":6,\"项目id\":\"b8967b8905674558b22a85163e874c93\",\"有效执行用例数\":1},{\"主键id\":1722297,\"租户id\":\"dc9b7ebb77434612b2bf7eb15abe8e09\",\"缺陷密度\":0,\"登陆帐号\":\"9b1700dc15a549fa8b059f9c5051fbc6\",\"中文用户名\":\"测试租户一(tenant1_dm_admin)(tenant1_dm_admin)\",\"缺陷数量\":0,\"项目id\":\"b8967b8905674558b22a85163e874c93\",\"有效执行用例数\":1},{\"主键id\":1722299,\"租户id\":\"dc9b7ebb77434612b2bf7eb15abe8e09\",\"缺陷密度\":2,\"登陆帐号\":\"d4a6aac1aeb4400795213b46e7e57c28\",\"中文用户名\":\"测试租户一(tenant1_test6_admin)(tenant1_test6_admin)\",\"缺陷数量\":2,\"项目id\":\"b8967b8905674558b22a85163e874c93\",\"有效执行用例数\":1},{\"主键id\":1722300,\"租户id\":\"dc9b7ebb77434612b2bf7eb15abe8e09\",\"缺陷密度\":0,\"登陆帐号\":\"d68713f5d8c04eac8442cc2d63008d14\",\"中文用户名\":\"测试租户一(tenant1_test_admin)(tenant1_test_admin)\",\"缺陷数量\":0,\"项目id\":\"b8967b8905674558b22a85163e874c93\",\"有效执行用例数\":1},{\"主键id\":1722301,\"租户id\":\"dc9b7ebb77434612b2bf7eb15abe8e09\",\"缺陷密度\":5.34,\"登陆帐号\":\"dbead482021e478395b989401f690f53\",\"中文用户名\":\"测试租户一(wll)(tenant1_wll_admin)\",\"缺陷数量\":48.1,\"项目id\":\"b8967b8905674558b22a85163e874c93\",\"有效执行用例数\":9}]"
                }
            ],
            "last_query_result": ""
        },
    )
):
    start_time = time.time()

    # session_id
    session_id = request.session_id or str(uuid.uuid4())
    user_input = request.user_input or ""
    business_data = request.business_data or []
    history_report = request.last_query_result or ""
    mode = request.mode
    try:
        bd_len = len(business_data) if isinstance(business_data, list) else -1
        json_str_len = None
        if isinstance(business_data, list) and business_data and isinstance(business_data[0], dict):
            js = business_data[0].get("json_str")
            if isinstance(js, str):
                json_str_len = len(js)
        logger.debug(
            "test_result_report start mode=%s session_id=%s user_input_len=%s business_data_len=%s first_json_str_len=%s history_report_len=%s",
            mode,
            session_id,
            len(user_input),
            bd_len,
            json_str_len,
            len(history_report),
        )
    except Exception:
        pass
    if mode == 0:
        try:
            # 业务生成
            t0 = time.time()
            answer, gen_time = test_result_generate.generate_answer(business_data, user_input)
            logger.debug("test_result_report generate_answer done cost=%.3fs gen_time=%.3fs answer_len=%s", time.time() - t0, gen_time, len(answer or ""))
            t1 = time.time()
            theme = theme_extract(answer) if answer else ""
            logger.debug("test_result_report theme_extract done cost=%.3fs theme_len=%s", time.time() - t1, len(theme or ""))

            processing_time = time.time() - start_time

            payload = DataPayload(
                session_id=session_id,
                session_theme=theme,
                processing_time=round(processing_time, 6),
                summary=answer,
            )

            resp = ApiResponse(
                data=payload,
                message="生成成功",
            )
            return resp

        except Exception as e:
            # 统一错误返回
            return ApiResponse(
                code="999999",
                success=False,
                message=f"生成失败: {str(e)}",
                data=DataPayload(
                    session_id=session_id,
                    session_theme=None,
                    processing_time=0.0,
                    summary=""
                )
            )


    elif mode == 1:
        try:
            # 报告优化
            t0 = time.time()
            answer, gen_time = test_result_generate.generate_optimize_answer(business_data, user_input, history_report)
            logger.debug("test_result_report generate_optimize_answer done cost=%.3fs gen_time=%.3fs answer_len=%s", time.time() - t0, gen_time, len(answer or ""))
            t1 = time.time()
            theme = theme_extract(answer) if answer else ""
            logger.debug("test_result_report theme_extract done cost=%.3fs theme_len=%s", time.time() - t1, len(theme or ""))

            processing_time = time.time() - start_time

            payload = DataPayload(
                session_id=session_id,
                session_theme=theme,
                processing_time=round(processing_time, 6),
                summary=answer,
            )

            resp = ApiResponse(
                data=payload,
                message="生成成功",
            )
            return resp

        except Exception as e:
            # 统一错误返回
            return ApiResponse(
                code="999999",
                success=False,
                message=f"生成失败: {str(e)}",
                data=DataPayload(
                    session_id=session_id,
                    session_theme=None,
                    processing_time=0.0,
                    summary=""
                )
            )


if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=20300)
    args = parser.parse_args()

    uvicorn.run("quality_control:app", host=args.host, port=args.port, reload=False)
