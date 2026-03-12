# coding:utf-8
import warnings
warnings.filterwarnings("ignore", category=UserWarning, module="pydantic_settings.main")
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=Warning, module="langchain.*")
try:
    from langchain_core._api.deprecation import LangChainDeprecationWarning
    warnings.filterwarnings("ignore", category=LangChainDeprecationWarning)
except Exception:
    try:
        from langchain._api.deprecation import LangChainDeprecationWarning as _LCDW
        warnings.filterwarnings("ignore", category=_LCDW)
    except Exception:
        pass
# 兜底：任何包含 “is deprecated” 的告警也忽略
warnings.filterwarnings("ignore", message=r".*is deprecated.*")
# 导入命令行参数解析模块
import argparse
# 导入JSON数据处理模块
import json
# 导入日志记录模块
import logging
# 导入HTTP请求模块
import requests
import urllib.parse
import subprocess
import shutil
import time
import asyncio
import hashlib
# 导入类型注解
from typing import List
from concurrent.futures import ThreadPoolExecutor
# 导入日期时间模块
from datetime import datetime
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)

# 导入ASGI服务器模块
import uvicorn
# 导入FastAPI框架核心模块
from fastapi import FastAPI, Body, BackgroundTasks
# 导入FastAPI响应类型
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

import os
import inspect
import sys
# 确保项目根目录在 PYTHONPATH（/workspace）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


# 导入日志配置并创建具名logger
from src.log_set import LogManager
logger = LogManager.get_logger("GenerateService")
# 子logger：类名.接口名
logger_demand_list = logger.getChild("demand_list")
logger_test_point = logger.getChild("test_point")
logger_test_case = logger.getChild("test_case")
logger_test_case_evaluate = logger.getChild("test_case_evaluate")
logger_kb_chat = logger.getChild("kb_chat")
logger_test_message = logger.getChild("test_message")
REQUEST_EXCEPTION_RETRY_TIMES = 2
# 导入测试报文生成模块
from src.generate.generate_message import generate_message
# 导入测试点生成模块及其数据模型
from src.generate.generate_testpoint import generate_testpoint, ItemPoint
# 导入测试用例生成模块及其数据模型
from src.generate.generate_testcase import generate_testcase, ItemCase
# # 导入基础对话模块及其数据模型
# from src.generate.basic_chat_fixed_v2 import basic_chat, simple_chat, ChatRequest

# 导入RAG增强模块
from src.generate.generate_testpoint_rag import (
    generate_testpoint_rag, ItemPointRAG, get_rag_knowledge_stats,
    search_rag_knowledge, compare_generation_methods
)
from src.rag_service.rag_langchain import initialize_rag_core_service
from src.generate.utils.config_loader import get_local_embed_config, load_config

# 导入测试用例RAG增强模块
from src.generate.generate_testcase_rag import (
    generate_testcase_rag, ItemCaseRAG, 
    search_testcase_knowledge, get_testcase_rag_stats,
    initialize_testcase_rag_service
)


# Pydantic request models
from pydantic import BaseModel, Field
from src.generate.document_processing.offline_pipeline import run_offline_pipeline

from src.generate.AI_eval_testcase.schemas import TestCaseInput, TestCaseFeedback, TestCaseStep
from src.generate.AI_eval_testcase.evaluator import evaluate_test_case

# ---- Demand list API request body (Pydantic model for proper OpenAPI example) ----
class DemandListBody(BaseModel):
    file_path: str = Field(
        ...,
        description="文件完整路径或URL（仅支持 Word：.doc/.docx）",
        json_schema_extra={"example": "/root/TestAgent/data/test_agent_file/tmp_download/数据管理平台需求规格说明书V0.20250717.docx"}
    )

# ---- Test message API request body (for Swagger UI) ----
# ---- Test message API request body (for Swagger UI) ----

class TestCaseEvaluateItem(BaseModel):
    id: str = Field(..., description="序号（字符串），与入参与出参保持一致")
    test_case_name: str = Field("", description="测试用例名称")
    test_case_type: str = Field("", description="测试用例类型，可为空")
    test_case_steps: List[TestCaseStep] = Field(default_factory=list, description="步骤列表")

class TestCaseEvaluateBody(BaseModel):
    items: List[TestCaseEvaluateItem] = Field(
        ...,
        description="批量评审用例列表",
    )

class TestPointBatchBody(BaseModel):
    mode: int = Field(..., description="是否重新生成：0=初始生成，1=部分生成，2=全部重新生成")
    items: List[ItemPointRAG] = Field(..., description="批量测试点请求列表")

class TestCaseBatchBody(BaseModel):
    mode: int = Field(..., description="是否重新生成：0=初始生成，1=部分生成，2=全部重新生成")
    items: List[ItemCaseRAG] = Field(..., description="批量测试用例请求列表")

# ---- Demand list API request body ----
# 注意：现在改为文件上传形式，不再需要这个模型
# class DemandListRequest(BaseModel):
#     file_path: str | None = Field(
#         default="data/数据管理平台需求规格说明书V0.20250717.docx",
#         description="DOCX 文档的绝对或相对路径"
#     )

def _respond_and_log_demand_list(payload: dict) -> JSONResponse:
    """统一在后台输出 /test_agent/v1/demand_list 的响应内容，并返回响应。"""
    try:
        logger_demand_list.info("/test_agent/v1/demand_list response body: %s", json.dumps(payload, ensure_ascii=False))
    except Exception:
        logger_demand_list.info("/test_agent/v1/demand_list response body (raw): %s", str(payload))
    return JSONResponse(payload)

def _cleanup_temp_files(paths: list[str]) -> None:
    for p in paths or []:
        try:
            Path(str(p)).unlink(missing_ok=True)
        except Exception:
            pass

def _to_log_json(data) -> str:
    try:
        if isinstance(data, dict):
            payload = data
        elif hasattr(data, "model_dump"):
            payload = data.model_dump()
        elif hasattr(data, "dict"):
            payload = data.dict()
        elif hasattr(data, "__dict__"):
            payload = vars(data)
        else:
            payload = data
        return json.dumps(payload, ensure_ascii=False, default=str)
    except Exception:
        return str(data)

def _is_empty_value(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return not v.strip()
    if isinstance(v, (list, tuple, set, dict)):
        return len(v) == 0
    return False

def _all_fields_empty(obj: dict, fields: list[str] | None = None) -> bool:
    if not isinstance(obj, dict):
        return True
    if fields is None:
        if not obj:
            return True
        return all(_is_empty_value(v) for v in obj.values())
    return all(_is_empty_value(obj.get(k)) for k in fields)

TIMEOUT_KEEP_ALIVE = 300  # seconds.
app = FastAPI()

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许的前端来源
    allow_credentials=False,
    allow_methods=["*"],  # 允许所有 HTTP 方法
    allow_headers=["*"],  # 允许所有头部
)


# 心跳请求
@app.get("/healthCheck")
def health_check():
    return "OK"

# 接口超时测试
@app.get("/timeOutCheck")
def time_out_check():
    logger.info("/timeOutCheck 接收到请求，开始处理等待...")
    time.sleep(10)   # 同步阻塞 N 秒
    return "OK"

# 后台离线流水线开关（模块级，默认 True）
RUN_OFFLINE_PIPELINE: bool = True
# RUN_OFFLINE_PIPELINE: bool = False

# 模块加载阶段初始化 RAG 服务
_FORCE_REBUILD_ON_IMPORT = str(os.getenv("RAG_FORCE_REBUILD_ON_IMPORT", "0")).lower() in ("1", "true", "yes")

try:
    _cfg = load_config()
    _mineru = _cfg.get("MINERU_URL", {}) or {}
    _mineru_url = str(_mineru.get("url", "")).strip()
    if _mineru_url:
        logger.info("使用 MinerU 服务: url=%s", _mineru_url)
except Exception as _e_mineru:
    try:
        logger.warning("使用 MinerU 服务: 读取配置失败 %s", str(_e_mineru))
    except Exception:
        pass

try:
    logger.info("模块加载阶段初始化RAG核心服务，force_rebuild=%s", _FORCE_REBUILD_ON_IMPORT)
    _rag_init_result = initialize_rag_core_service(force_rebuild=_FORCE_REBUILD_ON_IMPORT)
    if isinstance(_rag_init_result, dict) and _rag_init_result.get("status") == "成功":
        logger.info("RAG核心服务初始化完成")
    else:
        logger.error("RAG核心服务初始化失败: %s", (_rag_init_result.get("error") if isinstance(_rag_init_result, dict) else _rag_init_result) or _rag_init_result)
except Exception as _e_init_rag:
    logger.error("RAG核心服务初始化异常: %s", _e_init_rag)

try:
    logger.info("模块加载阶段初始化测试用例RAG服务")
    _tc_init_result = initialize_testcase_rag_service()
    if isinstance(_tc_init_result, dict) and _tc_init_result.get("status") == "成功":
        logger.info("测试用例RAG服务初始化完成")
    else:
        logger.error("测试用例RAG服务初始化失败: %s", (_tc_init_result.get("error") if isinstance(_tc_init_result, dict) else _tc_init_result) or _tc_init_result)
except Exception as _e_init_tc:
    logger.error("测试用例RAG服务初始化异常: %s", _e_init_tc)


# 定义一个异步POST请求处理函数，用于生成报文测试数据
@app.post("/test_agent/v1/test_message")
async def generate_messages(
    request: dict = Body(
        ...,
        example={
            "requestList": [
                {
                    "interfaceId": "1",
                    "items": [
                        {
                            "fieldName": "price",
                            "fieldChn": "价格",
                            "type": "double",
                            "length": "10",
                            "required": "true",
                            "fieldDesc": "商品价格",
                            "dataRule": "小数点后2位",
                            "pointRule": "数值边界检查",
                            "enumValue": "",
                            "valueRange": "[1,100]"
                        }
                    ]
                }
            ]
        }
    )
) -> Response:
    """测试报文生成"""
    try:
        def _err(message: str, code: str = "000001", status_code: int = 422) -> JSONResponse:
            return JSONResponse({"code": code, "data": "", "message": message, "moreInfo": ""}, status_code=status_code)

        required_item_fields = [
            "fieldName",
            "fieldChn",
            "fieldDesc",
            "pointRule",
        ]
        one_of_item_fields = ["type", "required", "valueRange", "length", "enumValue", "dataRule"]
        if "requestList" not in request:
            return _err("缺少必要参数: requestList")
        requestList = request["requestList"]
        if not isinstance(requestList, list):
            return _err("requestList 必须是列表类型")
        if not requestList:
            return _err("requestList 不能为空")

        flat_fields = []
        for itf in requestList:
            if not isinstance(itf, dict):
                return _err("requestList 元素必须是对象")
            if "interfaceId" not in itf:
                return _err("缺少必要参数: interfaceId")
            interface_id = itf.get("interfaceId")
            if not isinstance(interface_id, str) or not interface_id:
                return _err("interfaceId 必须是非空字符串")
            if "items" not in itf:
                return _err("缺少必要参数: items")
            items = itf.get("items")
            if not isinstance(items, list) or not items:
                return _err("items 必须是非空列表")
            for item in items:
                if not isinstance(item, dict):
                    return _err("items 元素必须是对象")

                # items 必填字段缺失校验：缺字段/None/空字符串都算缺失
                missing = [
                    k
                    for k in required_item_fields
                    if (k not in item)
                    or (item.get(k) is None)
                    or (isinstance(item.get(k), str) and (not str(item.get(k)).strip()))
                ]
                if missing:
                    return _err(
                        f"缺少必要参数: {','.join(missing)}。完整请求: {json.dumps(item, ensure_ascii=False)}"
                    )

                has_one_of = any(
                    (k in item)
                    and (item.get(k) is not None)
                    and (not isinstance(item.get(k), str) or str(item.get(k)).strip())
                    for k in one_of_item_fields
                )
                if not has_one_of:
                    return _err(
                        f"type、required、valueRange、length、enumValue、dataRule 至少有一个非空。完整请求: {json.dumps(item, ensure_ascii=False)}"
                    )

                if "valueRange" in item and item.get("valueRange") is not None and not isinstance(item.get("valueRange"), str):
                    return _err("valueRange 必须是字符串")
                if "valueRange" in item and str(item.get("valueRange") or "").strip():
                    try:
                        vr = json.loads(item.get("valueRange"))
                    except Exception:
                        return _err("valueRange 必须是可解析的字符串[list[number,number]]")
                    if (
                        (not isinstance(vr, list))
                        or len(vr) != 2
                        or (not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in vr))
                    ):
                        return _err("valueRange 必须是字符串[list[number,number]]（两个数字）")
                ff = dict(item)
                ff["interfaceId"] = interface_id
                flat_fields.append(ff)

        data_list, all_ok, err_msg, any_ok = await _generate_messages_concurrent(flat_fields, max_workers=5)
        ret = {
            'code': '000000' if any_ok else '000010',
            "data": data_list,
            "message": "success" if all_ok else (f"部分成功、部分失败: {err_msg}" if any_ok else f"全部生成失败: {err_msg}"),
            "moreInfo": ""
        }
    except Exception as e:
        ret = {'code': '000001', "data": "", "message": str(e), "moreInfo": ""}
    return JSONResponse(ret)


async def _generate_messages_concurrent(requestList: List[dict], max_workers: int = 5) -> tuple:
    import copy as _copy
    from src.generate.generate_message import fun_batch_inference

    request_list = list(requestList or [])
    if not request_list:
        return [], True, "", False

    t1 = time.time()
    true_json = {}

    def _item_tag(field_item: dict) -> str:
        interface_id = str((field_item or {}).get("interfaceId", ""))
        field_name = str((field_item or {}).get("fieldName", ""))
        return f"[interfaceId={interface_id}, fieldName={field_name}]"

    def _do_one_sync(field_item: dict) -> tuple:
        item_tag = _item_tag(field_item)
        try:
            single_field_list = [field_item]
            new_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(new_loop)
            try:
                result_list = new_loop.run_until_complete(fun_batch_inference(single_field_list, _copy.deepcopy(true_json)))
                if not result_list:
                    err = f"{item_tag} 规则生成结果为空"
                    logger_test_message.error("测试报文生成错误(并发): item=%s error=%s", item_tag, "规则生成结果为空")
                    return ([], False, err)
                return (result_list, True, "")
            finally:
                new_loop.close()
        except Exception as e:
            logger_test_message.error("测试报文生成错误(并发): item=%s error=%s", item_tag, str(e))
            return ([], False, f"{item_tag} {str(e)}")

    def _do_one_with_progress(
        field_item: dict,
        batch_no: int,
        total_batch_count: int,
        batch_item_no: int,
        batch_item_count: int,
        global_item_no: int,
        total_item_count: int,
    ) -> tuple:
        item_tag = _item_tag(field_item)
        logger_test_message.info(
            "test_message条目开始: batch=%d/%d item=%d/%d global=%d/%d",
            batch_no, total_batch_count, batch_item_no, batch_item_count, global_item_no, total_item_count
        )
        t_item_start = time.time()
        result = ([], False, "")
        for attempt in range(REQUEST_EXCEPTION_RETRY_TIMES + 1):
            result = _do_one_sync(field_item)
            err_msg = str(result[2] or "")
            result_list = result[0] if isinstance(result[0], list) else []
            is_all_empty = (not result_list) or all(
                _all_fields_empty(r) if isinstance(r, dict) else True
                for r in result_list
            )
            need_retry = bool(err_msg) or bool(is_all_empty)
            if not need_retry:
                break
            if attempt < REQUEST_EXCEPTION_RETRY_TIMES:
                logger_test_message.warning(
                    "test_message条目准备重试: batch=%d/%d item=%d/%d global=%d/%d attempt=%d/%d item=%s reason=%s err=%s",
                    batch_no, total_batch_count, batch_item_no, batch_item_count, global_item_no, total_item_count,
                    attempt + 2, REQUEST_EXCEPTION_RETRY_TIMES + 1, item_tag,
                    "request_exception" if err_msg else "all_fields_empty", err_msg
                )
        result_list = result[0] if isinstance(result[0], list) else []
        err_msg = str(result[2] or "")
        is_all_empty = (not result_list) or all(
            _all_fields_empty(r) if isinstance(r, dict) else True
            for r in result_list
        )
        final_ok = bool(result[1]) and (not err_msg) and (not is_all_empty)
        if err_msg:
            final_err = f"{item_tag} {err_msg}"
        elif is_all_empty:
            final_err = f"{item_tag} 规则生成结果为空"
        else:
            final_err = ""
        first_row = result_list[0] if result_list and isinstance(result_list[0], dict) else {}
        logger_test_message.info(
            "test_message条目结束: batch=%d/%d item=%d/%d global=%d/%d ok=%s req=%s "
            "res(count=%d,first_pointValue=%s,first_pointResult=%s) err=%s cost=%.3fs",
            batch_no, total_batch_count, batch_item_no, batch_item_count, global_item_no, total_item_count,
            final_ok, _to_log_json(field_item), len(result_list),
            str(first_row.get("pointValue", "")), str(first_row.get("pointResult", "")),
            final_err, time.time() - t_item_start
        )
        return (result_list, final_ok, final_err)

    loop = asyncio.get_running_loop()
    batch_size = max(1, int(max_workers or 1))
    total_items = len(request_list)
    total_batches = (total_items + batch_size - 1) // batch_size
    results = []
    logger_test_message.info(
        "test_message批处理总览: total_items=%d batch_size=%d total_batches=%d",
        total_items, batch_size, total_batches
    )
    with ThreadPoolExecutor(max_workers=batch_size) as pool:
        for batch_idx in range(total_batches):
            start = batch_idx * batch_size
            end = min(start + batch_size, total_items)
            batch_items = request_list[start:end]
            t_batch_start = time.time()
            logger_test_message.info(
                "test_message批次开始: batch=%d/%d batch_size=%d",
                batch_idx + 1, total_batches, len(batch_items)
            )
            futures = [
                loop.run_in_executor(
                    pool,
                    _do_one_with_progress,
                    field,
                    batch_idx + 1,
                    total_batches,
                    i + 1,
                    len(batch_items),
                    start + i + 1,
                    total_items,
                )
                for i, field in enumerate(batch_items)
            ]
            batch_results = await asyncio.gather(*futures, return_exceptions=False)
            results.extend(batch_results)
            logger_test_message.info(
                "test_message批次结束: batch=%d/%d cost=%.3fs",
                batch_idx + 1, total_batches, time.time() - t_batch_start
            )

    data_list = []
    all_ok = True
    err_list = []
    for field_results, ok, err in results:
        data_list.extend(field_results)
        if not ok:
            all_ok = False
            if err:
                err_list.append(err)

    t2 = time.time()
    logger_test_message.info("测试报文生成耗时(并发): %.3f 秒", t2 - t1)

    any_ok = any(ok for _, ok, _ in results)
    return data_list, all_ok, "; ".join(err_list), any_ok


 


# === 测试点生成API ===

async def _generate_testpoints_concurrent(items: List[ItemPointRAG], max_workers: int = 5) -> tuple:
    """
    并发处理批量测试点生成，返回 (data_list, all_ok, first_err, any_ok)。
    """
    items_list = list(items or [])

    def _do_one(item: ItemPointRAG) -> tuple:
        try:
            r = generate_testpoint_rag(item)
            # 解析为规范形态：仅拼装 spec 要求的字段
            test_point_str = ''
            retrieved_count_val = 0
            retrieved_docs_list: List[dict] = []
            code = '000000'
            success_flag = True

            if isinstance(r, dict):
                code = r.get('code', '000000')
                success_flag = bool(r.get('success', code == '000000'))
                d = r.get('data', None)
                if isinstance(d, list) and d:
                    payload = d[0]
                    test_point_str = payload.get('test_point', '')
                    retrieved_count_val = int(payload.get('retrieved_count', 0))
                    retrieved_docs_list = payload.get('retrieved_docs', []) or []
                elif isinstance(d, dict):
                    test_point_str = d.get('test_point', '')
                    retrieved_count_val = int(d.get('retrieved_count', 0))
                    retrieved_docs_list = d.get('retrieved_docs', []) or []
                else:
                    # 原始方法返回 data 为字符串
                    test_point_str = r.get('data', '') if isinstance(r.get('data', ''), str) else str(r.get('data', ''))
            else:
                test_point_str = str(r)

            return ({
                'demand_list_id': getattr(item, 'demand_list_id', ''),
                'test_point': test_point_str,
                'retrieved_count': retrieved_count_val,
                'retrieved_docs': retrieved_docs_list,
            }, bool(success_flag and code == '000000'), "")
        except Exception as e:
            logger_test_point.error("RAG测试点生成错误(并发): %s", str(e))
            return ({
                'demand_list_id': getattr(item, 'demand_list_id', ''),
                'test_point': '',
                'retrieved_count': 0,
                'retrieved_docs': []
            }, False, str(e))

    loop = asyncio.get_running_loop()
    max_workers = max(1, min(int(max_workers or 1), len(items_list) or 1))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [loop.run_in_executor(pool, _do_one, it) for it in items_list]
        results = await asyncio.gather(*futures, return_exceptions=False)
    data_list = [d for (d, ok, err) in results]
    all_ok = all(ok for (d, ok, err) in results)
    first_err = ""
    if not all_ok:
        for d, ok, err in results:
            if (not ok) and err:
                first_err = err
                break
    any_ok = any(ok for (d, ok, err) in results)
    return data_list, all_ok, first_err, any_ok
@app.post("/test_agent/v1/test_point")
async def generate_testpoints_rag(
    body: TestPointBatchBody = Body(
        ...,
        example={
            "mode": 0,
            "items": [
                {
                    "demand_list_id": "UUID111",
                    "demand_list_description": "验证是否可成功登入",
                    "sys_name": "RAG增强测试点生成",
                    "testpoint_max_number": 10,
                    "use_rag": True,
                    "use_memory": False,
                    "last_test_point_name": ""
                }
            ]
        }
    )
) -> Response:
    """RAG增强测试点生成功能（批量）。即使只有一个对象，也以数组形式提交。"""


    logger_test_point.info(f"{'*'*40}test_point{'*'*40}")
    # 并发执行，默认并发=5
    mode_val = int(getattr(body, 'mode', 0) or 0)
    items = list(getattr(body, 'items', []) or [])
    if mode_val in (1, 2):
        for idx, it in enumerate(items):
            val = getattr(it, 'last_test_point_name', '')
            if not (isinstance(val, str) and val.strip()):
                return JSONResponse({
                    'code': '000001',
                    'success': False,
                    'message': f'参数缺失: items[{idx}].last_test_point_name 在 mode={mode_val} 时为必填',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })

    for it in items:
        setattr(it, 'mode', mode_val)

    data_list, all_ok, err_msg, any_ok = await _generate_testpoints_concurrent(items, max_workers=5)

    return JSONResponse({
        'code': '000000' if any_ok else '000010',
        'success': bool(any_ok),
        'message': 'success' if all_ok else (f'部分成功、部分失败: {err_msg}' if any_ok else f'全部生成失败: {err_msg}'),
        'time_stamp': datetime.now().isoformat(timespec='seconds'),
        'data': data_list
    })


@app.post("/test_agent/v1/test_point/compare", include_in_schema=False)
async def compare_testpoint_methods(itempoint: ItemPointRAG) -> Response:
    """比较RAG增强方法和原始方法的测试点生成结果"""
    try:
        comparison_result = compare_generation_methods(itempoint)
        return JSONResponse({
            'code': '000000',
            'data': comparison_result,
            'message': 'success'
        })
    except Exception as e:
        logger.error("测试点生成方法比较错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'data': "",
            'message': f"比较失败: {str(e)}"
        })


@app.get("/test_agent/v1/rag/stats", include_in_schema=False)
async def get_rag_stats() -> Response:
    """获取RAG知识库统计信息"""
    try:
        stats = get_rag_knowledge_stats()
        return JSONResponse({
            'code': '000000',
            'data': stats,
            'message': 'success'
        })
    except Exception as e:
        logger.error("获取RAG统计信息错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'err_msg': str(e)
        })


@app.post("/test_agent/v1/rag/search", include_in_schema=False)
async def search_knowledge(request: dict) -> Response:
    """搜索RAG知识库"""
    try:
        query = request.get('query', '')
        top_k = request.get('top_k', 5)
        
        if not query:
            return JSONResponse({
                'code': '000001',
                'message': '查询内容不能为空'
            })
        
        search_result = search_rag_knowledge(query, top_k)
        
        return JSONResponse({
            'code': '000000',
            'data': search_result,
            'message': 'success'
        })
    except Exception as e:
        logger.error("RAG知识库搜索错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'err_msg': str(e)
        })


@app.post("/test_agent/v1/rag/initialize", include_in_schema=False)
async def initialize_rag(request: dict) -> Response:
    """初始化RAG系统"""
    try:
        force_rebuild = request.get('force_rebuild', False)
        
        init_result = initialize_rag_core_service(force_rebuild)
        
        if init_result['status'] == '成功':
            return JSONResponse({
                'code': '000000',
                'data': init_result,
                'message': 'RAG系统初始化成功'
            })
        else:
            return JSONResponse({
                'code': '000011',
                'data': init_result,
                'message': f"RAG系统初始化失败: {init_result.get('error', '未知错误')}"
            })
    except Exception as e:
        logger.error("RAG系统初始化错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'err_msg': str(e)
        })


# === 原有API保持不变 ===

# 并发处理测试用例生成（不使用RAG时同样适用）
async def _generate_testcases_concurrent(items: List[ItemCaseRAG], max_workers: int = 5) -> tuple:
    """
    并发处理批量测试用例生成，返回 (data_list, all_ok, first_err, any_ok)。
    """
    items_list = list(items or [])

    def _do_one(item: ItemCaseRAG) -> tuple:
        try:
            r = generate_testcase_rag(item)
            code = '000000'
            success_flag = True
            test_point_id_val = getattr(item, 'test_point_id', '')
            demand_list_id_val = getattr(item, 'demand_list_id', '')
            test_case_name_val = ''
            precondition_val = ''
            test_case_type_val = ''
            test_case_steps_val: List[dict] = []
            retrieved_count_val = 0
            retrieved_docs_list: List[dict] = []

            if isinstance(r, dict):
                code = r.get('code', '000000')
                success_flag = bool(r.get('success', code == '000000'))
                d = r.get('data', {}) if isinstance(r.get('data', {}), dict) else {}
                test_point_id_val = d.get('test_point_id', test_point_id_val)
                demand_list_id_val = d.get('demand_list_id', demand_list_id_val)
                if 'test_case_name' in d or 'test_case_steps' in d:
                    test_case_name_val = d.get('test_case_name', '')
                    test_case_type_val = d.get('test_case_type', '')
                    precondition_val = d.get('precondition', '')
                    test_case_steps_val = d.get('test_case_steps', []) or []
                elif 'test_case' in d:
                    test_case = d.get('test_case')
                    try:
                        import json as _json
                        if isinstance(test_case, str) and test_case.strip():
                            parsed = _json.loads(test_case)
                            if isinstance(parsed, list) and parsed:
                                first = parsed[0] if isinstance(parsed[0], dict) else {}
                                test_case_name_val = first.get('testCaseName') or ''
                                test_case_type_val = first.get('testCaseType') or ''
                                precondition_val = first.get('precondition') or ''
                                steps = first.get('steps', [])
                                norm_steps = []
                                for s in steps or []:
                                    if isinstance(s, dict):
                                        norm_steps.append({
                                            'step_name': s.get('step_name') or s.get('stepName') or '',
                                            'idx': s.get('idx') or s.get('stepIndex') or 0,
                                            'step_description': s.get('stepDescription') or '',
                                            'step_result': s.get('step_result') or s.get('expectedResult') or ''
                                        })
                                test_case_steps_val = norm_steps
                    except Exception:
                        pass
                retrieved_count_val = int(d.get('retrieved_count', 0))
                retrieved_docs_list = d.get('retrieved_docs', []) or []
            else:
                success_flag = False
                code = '000010'

            return ({
                'test_point_id': test_point_id_val,
                'demand_list_id': demand_list_id_val,
                'test_case_name': test_case_name_val,
                'precondition': precondition_val,
                'test_case_type': test_case_type_val,
                'test_case_steps': test_case_steps_val,
                'retrieved_count': retrieved_count_val,
                'retrieved_docs': retrieved_docs_list,
            }, bool(success_flag and code == '000000'), "")
        except Exception as e:
            logger_test_case.error("RAG测试用例生成错误(并发): %s", str(e))
            return ({
                'test_point_id': getattr(item, 'test_point_id', ''),
                'demand_list_id': getattr(item, 'demand_list_id', ''),
                'test_case_name': '',
                'precondition': '',
                'test_case_type': '',
                'test_case_steps': [],
                'retrieved_count': 0,
                'retrieved_docs': []
            }, False, str(e))

    loop = asyncio.get_running_loop()
    max_workers = max(1, min(int(max_workers or 1), len(items_list) or 1))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [loop.run_in_executor(pool, _do_one, it) for it in items_list]
        results = await asyncio.gather(*futures, return_exceptions=False)
    data_list = [d for (d, ok, err) in results]
    all_ok = all(ok for (d, ok, err) in results)
    first_err = ""
    if not all_ok:
        for d, ok, err in results:
            if (not ok) and err:
                first_err = err
                break
    any_ok = any(ok for (d, ok, err) in results)
    return data_list, all_ok, first_err, any_ok

# @app.post("/test_agent/v1/test_case")
# async def generate_testcases(itemcase: ItemCase) -> Response:
#     """测试用例生成"""
#     try:
#         result = generate_testcase(itemcase)
#         return JSONResponse({'code': '000000', "data": result})
#     except Exception as e:
#         logging.error("Error occurred: {}".format(str(e)))
#         return JSONResponse({'code':'000011', 'err_msg': str(e)})
@app.post("/test_agent/v1/test_case")
async def generate_testcases_rag(
    body: TestCaseBatchBody = Body(
        ...,
        example={
            "mode": 0,
            "items": [
                {
                    "test_point_id": "",
                    "demand_list_id": "UUID111",
                    "demand_list_description": "功能点描述111",
                    "sys_name": "测试用例生成",
                    "prompt": "请为验证登录成功生成测试用例",
                    "testcase_max_number": 3,
                    "use_rag": True,
                    "use_memory": False,
                    "dialog_id": "",
                    "dialog_list": [],
                    "last_test_case_name": ""
                }
            ]
        }
    )
) -> Response:
    """RAG增强测试用例生成功能（批量）。即使只有一个对象，也以数组形式提交。"""


    logger_test_case.info(f"{'*'*40}test_case{'*'*40}")
    # 并发执行，默认并发=5
    mode_val = int(getattr(body, 'mode', 0) or 0)
    items = list(getattr(body, 'items', []) or [])
    if mode_val in (1, 2):
        for idx, it in enumerate(items):
            val = getattr(it, 'last_test_case_name', '')
            if not (isinstance(val, str) and val.strip()):
                return JSONResponse({
                    'code': '000001',
                    'success': False,
                    'message': f'参数缺失: items[{idx}].last_test_case_name 在 mode={mode_val} 时为必填',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })

    for it in items:
        setattr(it, 'mode', mode_val)

    data_list, all_ok, err_msg, any_ok = await _generate_testcases_concurrent(items, max_workers=5)

    return JSONResponse({
        'code': '000000' if any_ok else '000010',
        'success': bool(any_ok),
        'message': 'success' if all_ok else (f'部分成功、部分失败: {err_msg}' if any_ok else f'全部生成失败: {err_msg}'),
        'time_stamp': datetime.now().isoformat(timespec='seconds'),
        'data': data_list
    })


# === 测试用例评审接口（解耦于RAG逻辑） ===
@app.post("/test_agent/v1/test_case_evaluate", include_in_schema=False)
async def test_case_evaluate(
    body: TestCaseEvaluateBody = Body(
        ...,
        example={
            "items": [
                {
                    "id": "1",
                    "test_case_name": "用户登录验证",
                    "test_case_type": "",
                    "test_case_steps": [
                        {
                            "step_name": "使用有效账号登录平台",
                            "idx": 1,
                            "step_description": "输入正确的用户名和密码，点击登录按钮",
                            "step_result": "成功进入系统首页或指定页面"
                        },
                        {
                            "step_name": "检查登录后的用户信息",
                            "idx": 2,
                            "step_description": "查看登录后显示的个人信息区域",
                            "step_result": "正确显示用户的姓名、头像等基本信息"
                        }
                    ]
                }
            ]
        }
    )
) -> Response:
    """评审测试用例（批量）。即使只有一个对象，也以数组形式提交。"""


    logger_test_case_evaluate.info(f"{'*'*40}test_case_evaluate{'*'*40}")
    data_list: List[dict] = []
    all_ok = True
    def _fmt_cost(ms: float) -> str:
        try:
            return f"{ms/1000:.2f} 秒" if ms >= 1000.0 else f"{ms:.1f} 毫秒"
        except Exception:
            return f"{ms} 毫秒"
    t_total_start = time.perf_counter()
    items_list = list(getattr(body, 'items', []) or [])

    def _eval_one(idx_inner: int, tc_obj: object) -> dict:
        try:
            tc_input = TestCaseInput(
                test_case_name=getattr(tc_obj, 'test_case_name', ''),
                test_case_type=getattr(tc_obj, 'test_case_type', ''),
                test_case_steps=getattr(tc_obj, 'test_case_steps', [])
            )
            t0_one = time.perf_counter()
            fb: TestCaseFeedback = evaluate_test_case(tc_input)
            elapsed_ms_one = (time.perf_counter() - t0_one) * 1000.0
            try:
                logger_test_case_evaluate.info("/test_agent/test_case_evaluate 第%d条单次耗时：%s", idx_inner, _fmt_cost(elapsed_ms_one))
            except Exception:
                pass
            return fb.model_dump()
        except Exception as inner_e:
            raise inner_e

    loop = asyncio.get_running_loop()
    max_workers = max(1, min(4, len(items_list)))
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [loop.run_in_executor(pool, _eval_one, idx, tc) for idx, tc in enumerate(items_list)]
            results = await asyncio.gather(*futures, return_exceptions=True)
        for idx, res in enumerate(results):
            if isinstance(res, Exception):
                all_ok = False
                logger_test_case_evaluate.error("测试用例评审错误 item[%d]: %s", idx, str(res))
                data_list.append({
                    'id': str(getattr(items_list[idx], 'id')),
                    'score': 0,
                    'completeness_score': 0,
                    'completeness_reason': str(res),
                    'redundancy_score': 0,
                    'redundancy_reason': '',
                    'sensitive_word_score': 0,
                    'have_sensitive_word': False
                })
            else:
                merged = {'id': str(getattr(items_list[idx], 'id'))}
                merged.update(res if isinstance(res, dict) else {})
                data_list.append(merged)
    except Exception as batch_e:
        all_ok = False
        logger_test_case_evaluate.error("评审批量并发执行失败: %s", str(batch_e))
        # 回退为顺序执行，确保不丢请求
        for idx, tc in enumerate(items_list):
            try:
                res = _eval_one(idx, tc)
                merged = {'id': str(getattr(tc, 'id'))}
                merged.update(res if isinstance(res, dict) else {})
                data_list.append(merged)
            except Exception as e:
                logger_test_case_evaluate.error("顺序回退仍失败 item[%d]: %s", idx, str(e))
                data_list.append({
                    'id': str(getattr(tc, 'id')),
                    'score': 0,
                    'completeness_score': 0,
                    'completeness_reason': str(e),
                    'redundancy_score': 0,
                    'redundancy_reason': '',
                    'sensitive_word_score': 0,
                    'have_sensitive_word': False
                })

    total_ms = (time.perf_counter() - t_total_start) * 1000.0
    try:
        total_items = len(getattr(body, 'items', []) or [])
        logger_test_case_evaluate.info("/test_agent/test_case_evaluate 批量完成：共%d条（总耗时 %s）", total_items, _fmt_cost(total_ms))
    except Exception:
        logger_test_case_evaluate.info("/test_agent/test_case_evaluate 批量完成（总耗时 %s）", _fmt_cost(total_ms))

    return JSONResponse({
        'code': '000000' if all_ok else '000010',
        'success': bool(all_ok),
        'message': '' if all_ok else '部分或全部评审失败',
        'time_stamp': datetime.now().isoformat(timespec='seconds'),
        'data': data_list
    })


# @app.post("/test_agent/v1/basic_chat", include_in_schema=False)
# async def chat_with_summary(chat_request: ChatRequest) -> Response:
#     """基础对话功能（包含用户输入总结）"""
#     pass


# @app.post("/test_agent/v1/simple_chat", include_in_schema=False)
# async def simple_chat_api(request: dict) -> Response:
#     """简单对话功能（不包含总结功能）"""
#     pass


@app.post("/test_agent/v1/demand_list")
async def generate_demand_list(
    body: DemandListBody,
    background_tasks: BackgroundTasks = None
) -> Response:
    """从 Word 文档提取需求功能点列表（入参为文件路径或URL）"""


    logger_demand_list.info(f"{'*'*40}demand_list{'*'*40}")
    # 委托文件处理至路由层（下载/保存/类型判断/转换/解析/去重）
    try:
        from src.generate.document_processing.demand_list_api.demand_list_router import route as demand_route
        file_name = str(getattr(body, 'file_path', '') or '').strip()
        if not file_name:
            return _respond_and_log_demand_list({
                'code': '000002',
                'success': False,
                'message': '参数错误: 文件名不能为空',
                'time_stamp': datetime.now().isoformat(timespec='seconds'),
                'data': []
            })
        try:
            if file_name.startswith("http://") or file_name.startswith("https://"):
                ext = Path(urllib.parse.urlparse(file_name).path).suffix.lower()
            else:
                ext = Path(file_name).suffix.lower()
            if ext == ".pdf":
                return _respond_and_log_demand_list({
                    'code': '000002',
                    'success': False,
                    'message': '暂不支持PDF类型文件',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
        except Exception:
            pass
        payload, metrics = demand_route(file_name)
        # 按原逻辑：非重复且开关开启时触发离线流水线
        resolved_path = metrics.get('resolved_path') if isinstance(metrics, dict) else None
        cleanup_list = metrics.get('temp_cleanup_paths') if isinstance(metrics, dict) else None
        is_duplicate = bool(metrics.get('is_duplicate')) if isinstance(metrics, dict) else False
        if RUN_OFFLINE_PIPELINE and (not is_duplicate) and background_tasks is not None and resolved_path:
            background_tasks.add_task(run_offline_pipeline, resolved_path, Path(resolved_path).name)
            if cleanup_list:
                background_tasks.add_task(_cleanup_temp_files, list(cleanup_list))
        else:
            if cleanup_list:
                _cleanup_temp_files(list(cleanup_list))
        return _respond_and_log_demand_list(payload)
    except Exception as e:
        logger_demand_list.error("需求列表抽取错误(委托路由): %s", str(e))
        return _respond_and_log_demand_list({
            'code': '000011',
            'success': False,
            'message': str(e),
            'time_stamp': datetime.now().isoformat(timespec='seconds'),
            'data': []
        })


if __name__ == "__main__":
    # 加载配置
    try:
        _cfg = load_config()
    except Exception:
        _cfg = {}

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    
    # 从配置文件读取默认端口
    default_port = _cfg.get("Port", {}).get("generate", 20100)
    parser.add_argument("--port", type=int, default=default_port)
    
    args = parser.parse_args()
    
    # removed noisy prints

    # 启动时打印当前选用的 Embedding/Rerank 服务（统一从 config.yml 的 local_embedding 读取）
    try:
        _svc = _cfg.get('local_embedding', {}) or {}
        _url = str(_svc.get('url') or '').strip()
        if _url:
            logger.info("使用embedding/rerank服务: url=%s", _url)
        else:
            logger.info("embedding/rerank服务未配置: local_embedding.url 为空")
    except Exception as _e:
        logger.warning("嵌入模型选择日志输出失败: %s", str(_e))

    uvicorn.run(app,
                host=args.host,
                port=args.port,
                log_level="debug",
                timeout_keep_alive=TIMEOUT_KEEP_ALIVE)






