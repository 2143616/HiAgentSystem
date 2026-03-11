#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgent
Author  : huxing
Date    : 2025-09-22
"""
import base64
from datetime import datetime
from fastapi import FastAPI, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
import json
import os
from pydantic import BaseModel, Field, field_validator
import requests
from typing import Literal, List, Dict, Any
import time
import sys
import yaml
import logging
# 添加系统路径（将项目根目录加入 PYTHONPATH）
from pathlib import Path
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
# 导入配置文件（从项目根目录读取 config.yml）
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
config_file = os.path.join(str(_PROJECT_ROOT), "config.yml")
with open(config_file, 'r') as f:
    config = yaml.safe_load(f) 

logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)
# 导入日志配置
from src.log_set import LogManager
# 导入相关依赖模块
from src.milvus_op.knowledge_storage import Knowledge_Storage
# 初始化 FastAPI 应用
app = FastAPI(title="Vector Storage API", version="1.0.0")

# 允许跨域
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

# 请求体模型
class VectorStorageRequest(BaseModel):
    type: Literal[0, 1, 2, 3, 4, 5] = Field(..., description="0:记忆库/对话历史摘要, 1:通用知识, 2:功能点/测试目录, 3:测试点, 4:测试用例, 5:预留")
    status: bool = False
    data_json: List[Dict[str, Any]] = Field(..., description="元数据列表，各业务表字段不同")

    @field_validator("data_json")
    def max_length(cls, v):
        if len(v) > 100:
            raise ValueError("单次导入最多 100 条记录")
        return v

    # 为 Swagger 提供示例，方便直接点“Try it out”
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "type": 3,
                    "status": False,
                    "data_json": [
                        {
                            "test_point_id": "TP001",
                            "test_point_name": "登录-密码错误三次锁定",
                            "demand_list_id": "D001",
                            "demand_list_name_path": "登录/密码校验"
                        }
                    ]
                },
                {
                    "type": 4,
                    "status": False,
                    "data_json": [
                        {
                            "test_case_id": "TC001",
                            "test_case_name": "登录密码错误提示",
                            "test_point_id": "TP001",
                            "test_point_name": "登录-密码错误三次锁定",
                            "test_case_type": "业务功能用例",
                            "case_step": "步骤1：输入错误密码三次；步骤2：校验被锁定"
                        }
                    ]
                },
                {
                    "type": 1,
                    "status": False,
                    "data_json": [
                        {
                            "knowledge_id": "K001",
                            "knowledge_name": "测试文档",
                            "file_name": "/root/TestAgent/data/raw/documents/general_knowledge/industry/test.doc",
                            "knowledge_type": "industry"
                        }
                    ]
                }
            ]
        }
    }

# 响应模型
class StandardResponse(BaseModel):
    code: str = Field(..., description="响应编码，000000为接口正常")
    success: bool = Field(..., description="存储成功标识")
    message: str = Field(..., description="错误提示")
    time_stamp: str = Field(..., description="返回消息时间戳，ISO8601格式")

# 工具函数
def make_response(
    success: bool,
    data: list[dict] | None = None,
    message: str = "",
    code: str = "000000",
) -> StandardResponse:
    return StandardResponse(
        code=code,
        success=success,
        message=message,
        time_stamp=datetime.now().isoformat(timespec="seconds"),
    )

# 初始化向量存储类
storager = Knowledge_Storage()

@app.post("/test_agent/v1/vector_storage")
def vector_storage(
    req: VectorStorageRequest = Body(
        ...,
        openapi_examples={
            "test_point": {
                "summary": "type=3 测试点入库",
                "value": {
                    "type": 3,
                    "status": False,
                    "data_json": [
                        {
                            "test_point_id": "TP001",
                            "test_point_name": "登录-密码错误三次锁定",
                            "demand_list_id": "D001",
                            "demand_list_name_path": "登录/密码校验",
                        }
                    ],
                },
            },
            "test_case": {
                "summary": "type=4 测试用例入库",
                "value": {
                    "type": 4,
                    "status": False,
                    "data_json": [
                        {
                            "test_case_id": "TC001",
                            "test_case_name": "登录密码错误提示",
                            "test_point_id": "TP001",
                            "test_point_name": "登录-密码错误三次锁定",
                            "test_case_type": "业务功能用例",
                            "case_step": "步骤1：输入错误密码三次；步骤2：校验被锁定",
                        }
                    ],
                },
            },
            "general_knowledge": {
                "summary": "type=1 通用知识入库",
                "value": {
                    "type": 1,
                    "status": False,
                    "data_json": [
                        {
                            "knowledge_id": "K001",
                            "knowledge_name": "测试文档",
                            "file_name": "/root/TestAgent/data/raw/documents/general_knowledge/industry/test.doc",
                            "knowledge_type": "industry",
                        }
                    ],
                },
            },
        },
    )
):
    try:
        vector_type = req.type
        status = req.status
        data_json = req.data_json
        if not vector_type:
            return make_response(code='000001', success=False, message="type is requred. 0:记忆库/对话历史摘要, 1:通用知识, 2:功能点/需求条目, 3:测试点, 4:测试用例")
        if not data_json:
            return make_response(code='000002', success=False, message="data_json is requred.")        
        if int(vector_type) == 1:            
            for data in data_json:
                try:                    
                    knowledge_id = data["knowledge_id"]
                    knowledge_name = data["knowledge_name"]
                    file_name = data["file_name"]
                    knowledge_type = data["knowledge_type"]
                except Exception as e:
                    return make_response(code='000011', success=False, message=f"data_json format error. type is {vector_type}. error: {e}")
                try:
                    # 支持两种来源：
                    # 1) 绝对本地路径 -> 直接拷贝到落地目录
                    # 2) 远程路径(file_name为相对路径) -> 通过 FILE_SERVER.url 下载
                    is_abs_local = os.path.isabs(file_name) and os.path.exists(file_name)
                    local_target_name = os.path.basename(file_name) if is_abs_local else file_name
                    local_file_path = os.path.join(config["Database"]["local_file_dir"], "general", knowledge_type, local_target_name)
                    os.makedirs(os.path.dirname(local_file_path), exist_ok=True)
                    if is_abs_local:
                        with open(file_name, 'rb') as src, open(local_file_path, 'wb') as dst:
                            dst.write(src.read())
                        src_desc = file_name
                    else:
                        file_path = os.path.join(config["FILE_SERVER"]["url"], file_name)
                        src_desc = file_path
                        resp = requests.get(file_path, timeout=30, stream=True)
                        resp.raise_for_status()
                        tmp_path = f"{local_file_path}.part"
                        with open(tmp_path, 'wb') as f:
                            for chunk in resp.iter_content(chunk_size=8192):
                                if chunk:
                                    f.write(chunk)
                        os.replace(tmp_path, local_file_path)
                    # 下载/拷贝完成后做一次有效性校验：能否正常“打开”
                    try:
                        # 1) 基础检查：文件存在且非空
                        if (not os.path.exists(local_file_path)) or os.path.getsize(local_file_path) <= 0:
                            raise ValueError("empty file")
                        # 2) 快速探测是否误下为JSON/HTML错误页
                        with open(local_file_path, "rb") as _fh:
                            _head = _fh.read(2048)
                        _strip_head = _head.lstrip()
                        if _strip_head.startswith(b"{") or b"<html" in _strip_head.lower():
                            # 进一步尝试解析JSON（忽略解析失败，只要是JSON/HTML即失败）
                            try:
                                _ = json.loads(_strip_head.decode("utf-8", errors="ignore"))
                            except Exception:
                                pass
                            raise ValueError("invalid content (json/html)")
                        # 3) 按扩展名做轻量校验（.docx 必须是zip包）
                        _ext = os.path.splitext(local_file_path)[1].lower()
                        if _ext == ".docx":
                            import zipfile
                            if not zipfile.is_zipfile(local_file_path):
                                raise ValueError("invalid docx package")
                        elif _ext == ".pdf":
                            # PDF 文件头必须以 %PDF- 开始
                            if not _strip_head.startswith(b"%pdf-") and not _strip_head.startswith(b"%PDF-"):
                                raise ValueError("invalid pdf header")
                        elif _ext == ".doc":
                            # 旧版 .doc 为 OLE2 复合文档，魔数 D0 CF 11 E0 A1 B1 1A E1
                            ole_magic4 = b"\xD0\xCF\x11\xE0"
                            if not _strip_head.startswith(ole_magic4):
                                raise ValueError("invalid doc ole header")
                    except Exception:
                        # 校验失败：删除无效文件并报错“下载失败”
                        try:
                            if os.path.exists(local_file_path):
                                os.remove(local_file_path)
                        except Exception:
                            pass
                        raise RuntimeError("下载失败")
                except Exception as e:
                    try:
                        if 'tmp_path' in locals() and isinstance(tmp_path, str) and os.path.exists(tmp_path):
                            os.remove(tmp_path)
                    except Exception:
                        pass
                    return make_response(code='000013', success=False, message=f"get file failed. source: {src_desc if 'src_desc' in locals() else file_name}. error: {e}")
                try: 
                    storager.general_file_storage(knowledge_id, local_file_path, knowledge_type, knowledge_name, status)
                except Exception as e:
                    return make_response(code='000012', success=False, message=f"General knowledge storage failed. knowledge_id: {knowledge_id} Error: {e}.")
        # elif int(vector_type) == 2:
        #     for data in data_json:
        #         try:
        #             file_name = data["file_name"]
        #             # update_data = data["update_data"]
        #             is_abs_local = os.path.isabs(file_name) and os.path.exists(file_name)
        #             from src.generate.utils.path_utils import DEMAND_DOWNLOAD_DIR
        #             local_target_name = os.path.basename(file_name) if is_abs_local else file_name
        #             local_file_path = str(DEMAND_DOWNLOAD_DIR / local_target_name)
        #             os.makedirs(os.path.dirname(local_file_path), exist_ok=True)
        #             if is_abs_local:
        #                 with open(file_name, 'rb') as src, open(local_file_path, 'wb') as dst:
        #                     dst.write(src.read())
        #                 src_desc = file_name
        #             else:
        #                 file_path = os.path.join(config["FILE_SERVER"]["url"], file_name)
        #                 response = requests.get(file_path)
        #                 with open(local_file_path, 'wb') as f:
        #                     f.write(response.content)
        #                 src_desc = file_path
        #         except Exception as e:
        #             return make_response(code='000021', success=False, message=f"get file failed. source: {src_desc if 'src_desc' in locals() else file_name}. error: {e}")
        #         try:
        #             storager.test_demand_list_storage(local_file_path)
        #         except Exception as e:
        #             return make_response(code='000022', success=False, message=f"Konwledge storage failed. file_name: {file_name}. Error: {e}.")
        elif int(vector_type) == 3:
            for data in data_json:
                try:
                    test_point_id = data["test_point_id"]
                    test_point_name = data["test_point_name"]
                    demand_list_id = data["demand_list_id"]
                    demand_list_name_path = data["demand_list_name_path"]
                except Exception as e:
                    return make_response(code='000031', success=False, message=f"data_json format error. type is {vector_type}. error: {e}")
                try:
                    storager.test_point_storage(test_point_id, test_point_name, demand_list_id, demand_list_name_path, status)
                except Exception as e:
                    return make_response(code='000032', success=False, message=f"Konwledge storage failed. test_point_id: {test_point_id}. Error: {e}.")
        elif int(vector_type) == 4:
            for data in data_json:
                try:
                    test_case_id = data["test_case_id"]
                    test_case_name = data["test_case_name"]
                    test_point_id = data["test_point_id"]
                    test_point_name = data["test_point_name"]
                    test_case_type = data["test_case_type"]
                    case_step = data["case_step"]
                except Exception as e:
                    return make_response(code='0000041', success=False, message=f"data_json format error. type is {vector_type}. error: {e}")
                try:
                    storager.test_case_storage(test_case_id, test_case_name, test_point_name, test_point_id, test_case_type, case_step, status)
                except Exception as e:
                    return make_response(code='0000042', success=False, message=f"data_json format error. type is {vector_type}.")
        else:
            return make_response(code='000003', success=False, message="your type not supported yet.")
        # 所有数据存储完成后 返回成功标识
        return make_response(success=True) 
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# 启动命令（可选，建议用 uvicorn 命令行）
if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=20000)
    args = parser.parse_args()

    uvicorn.run("vector_storage:app", host=args.host, port=args.port)





