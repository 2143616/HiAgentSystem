#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgent
Author  : huxing
Date    : 2025-09-03
"""
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
import json
import os
from pydantic import BaseModel, Field, field_validator
import requests
from typing import Optional, Tuple, Dict, List, Any
import time
import threading
import uuid
# 添加系统路径
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
# 导入日志配置
import logging
from log_set import LogManager, HealthCheckFilter
logger = LogManager.get_logger("Execute Service Module")
# 导入GUI-Agent模块相关依赖
from gui_agent.task_split import Task_Split
from gui_agent.infer_gui_agent import GUI_Agent
from gui_agent.task_split import Task_Split
from gui_agent.case_split import Case_Split
from gui_agent.execute_judge import Execution_Judgment
from gui_agent.utils import draw_bbox_on_image, draw_action_on_image_xyxy
# UI脚本步骤拆解模块初始化
spliter = Task_Split()
# 测试用例拆解模块初始化
case_spliter = Case_Split()
# UI视觉导航模块初始化
agent = GUI_Agent()
# 执行判断模块初始化
judgmentor = Execution_Judgment()

# 初始化 FastAPI 应用
app = FastAPI(title="GUI Agent UAT API", version="1.0.1")

# 允许跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许的前端来源
    allow_credentials=False,
    allow_methods=["*"],  # 允许所有 HTTP 方法
    allow_headers=["*"],  # 允许所有头部
)

# 默认基础文件路径
config_file = os.path.join(os.path.dirname(__file__), "../..", "config.yml")
FILE_URL = "http://api.cv.product.northking.net"
BASE_FILE_DIR = "/root/TestAgent/data/test_agent_file"
import yaml
try:
    with open(config_file, 'r') as f:
        config = yaml.safe_load(f)
    FILE_URL = config['FILE_SERVICE']['url']
    logger.info(f"使用配置文件URL: {FILE_URL}")
    BASE_FILE_DIR = config['FILE_SERVICE']['base_dir']
    logger.info(f"使用配置文件路径: {BASE_FILE_DIR}")
except Exception as e:
    logger.error("配置文件加载失败,使用默认url和路径: %s %s", FILE_URL, BASE_FILE_DIR, exc_info=True)    


# 以下是工具函数
# 保存base64格式的图像到本地路径
def upload_image(url:str, img_b64: str):
    """
    输入：
    url    : 图像保存路径（绝对路径）
    img_b64: base64编码的图像字符串
    """
    # 初始化返回值
    img_url = error = None
    # 入参检查
    if not url:
        error = "缺少存储路径"
        return img_url, error
    if not img_b64:
        error = "缺少img_b64"
        return img_url, error
    # url处理
    url = url.strip()
    # 图像保存
    try:
        image_data = base64.b64decode(img_b64)
        with open(url, 'wb') as f:
            f.write(image_data)
        print(f"FILE_URL: {FILE_URL}")
        file_path = url.replace(BASE_FILE_DIR, "test_agent/v1/download")
        print(f"file_path: {file_path}")
        # 修复URL拼接问题：当file_path以斜杠开头时，os.path.join会忽略前面的路径
        if file_path.startswith('/'):
            file_path = file_path[1:]
        img_url = f"{FILE_URL.rstrip('/')}/{file_path.lstrip('/')}"
        print(f"img_url: {img_url}")
        return img_url, None
    except Exception as e:
        return img_url, e
    

# 下载图像并返回base64编码字符串
def download_image_to_base64(url: str, temp_dir: str, file_name: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """
    输入：
    url       : 图像url 或 绝对路径
    temp_dir  : 临时存储目录（仅用于 HTTP URL 下载的情况）
    file_name : 临时文件名（仅用于 HTTP URL 下载的情况）

    返回：
    img_b64 : 成功时返回 base64 编码，失败时为 None
    error   : 成功时为 None，失败时为错误描述
    """
    # 初始化返回值
    img_b64 = error = None
    # 入参检查
    if not url or not url.strip():
        return img_b64, error
    # url处理
    url = url.strip()
    url_suffix = os.path.splitext(url.lower())[1]
    if url_suffix not in [".png", ".jpg", ".jpeg"]:
        error = "图像类型只支持 png,jpg,jpeg"
        return img_b64, error
    # 处理本地绝对路径
    if url.startswith('/'):
        try:
            if not os.path.exists(url):
                error = f"文件不存在: {url}"
                return img_b64, error           
            with open(url, 'rb') as f:
                image_data = f.read()
                img_b64 = base64.b64encode(image_data).decode('utf-8')
            return img_b64, None
        except Exception as e:
            error = f"读取文件失败: {str(e)}"
            return img_b64, error
    # 处理 HTTP URL    
    try:
        response = requests.get(url, stream=True, timeout=10)
        response.raise_for_status()
    except requests.RequestException as e:
        error = f"图像下载失败: {e}"
        return img_b64, error
    # 本地临时存储
    if not file_name:
        filename = f"downloaded_image{url_suffix}"
    else:
        filename = f"{file_name}{url_suffix}"
    # 路径
    file_dir = os.path.join(BASE_FILE_DIR, temp_dir)
    temp_path = os.path.join(file_dir, filename)  
    if not os.path.exists(file_dir):
        print(f"创建目录: {file_dir}")
        os.makedirs(file_dir, exist_ok=True)  
    try:
        with open(temp_path, 'wb') as f:
            for chunk in response.iter_content(1024):
                f.write(chunk)
    except IOError as e:
        error = f"图像保存失败: {e}"
        return img_b64, error
    # 转码
    try:
        with open(temp_path, 'rb') as f:
            image_data = f.read()
            img_b64 = base64.b64encode(image_data).decode('utf-8')
    except Exception as e:
        error = f"图像转 base64 失败: {e}"
        return img_b64, error

    return img_b64, error


# ===========以下是请求体及返回体模型==========
# TaskSplit请求体模型
class TaskSplitRequest(BaseModel):
    mode: int = 0    
    step: str = None
    image_path: Optional[str] = ""                     # 允许 null
    device: Optional[str] = "web"                      # 可选 web / phone
    last_instruction_list: Optional[str] = ""          # 允许 null
    regeneration_instruction_num: Optional[str] = ""   # 允许 null

    @field_validator("image_path", "device", "last_instruction_list", "regeneration_instruction_num", mode="before")
    @classmethod
    def empty_if_null(cls, v, _info):
        return v or cls.model_fields[_info.field_name].default

# CaseSplit请求体模型
class Step(BaseModel):
    idx: int
    step_name: str
    step_description: str
    test_data: Optional[str] = ""   # 允许 null
    step_result: str

    @field_validator("test_data", mode="before")
    @classmethod
    def empty_if_null(cls, v, _info):
        return v or cls.model_fields[_info.field_name].default

class TestCase(BaseModel):
    script_id: str
    test_case_name: str
    test_case_id: str
    device: str
    image_list: Optional[List[str]] = Field(None, json_schema_extra=["", "https://a.png"])   # 列表及列表元素允许为空
    step_list: List[Step]

class CaseSplitRequest(BaseModel):
    mode: int = 0
    data: List[TestCase]
    last_instruction_list: Optional[str] = ""          # 允许 null
    regeneration_case_id: Optional[str] = ""           # 允许 null

    @field_validator("last_instruction_list", "regeneration_case_id", mode="before")
    @classmethod
    def empty_if_null(cls, v, _info):
        return v or cls.model_fields[_info.field_name].default

# GUIAgent请求体模型
class GUIAgentRequest(BaseModel):
    mode: int = 0
    image: str = None                  # 不允许 null
    parsed_image: Optional[str] = ""   # 允许 null
    box_dic: Optional[dict] = None     # 允许 null
    task_description: str

    @field_validator("parsed_image", "box_dic", mode="before")
    @classmethod
    def empty_if_null(cls, v, _info):
        return v or cls.model_fields[_info.field_name].default

# GUIAgentMai请求体模型
class GUIAgentMaiRequest(BaseModel):
    image: str = None
    task: str = None

# IconDetect请求体模型
class IconDetectRequest(BaseModel):
    image_path: str = None    # 图像地址，唯一参数，不允许 null

# Execute Judge请求体模型
class ExecuteJudgeRequest(BaseModel):
    image_before_path: str = None            # 不允许null
    image_during_path: Optional[str] = ""    # 允许null
    image_after_path: str = None             # 不允许null
    task: str = None                    # 不允许null
    expected_res: Optional[str] = ""    # 允许null

    @field_validator("image_during_path", "expected_res", mode="before")
    @classmethod
    def empty_if_null(cls, v, _info):
        return v or cls.model_fields[_info.field_name].default

# 响应模型
class StandardResponse(BaseModel):
    code: str = Field(..., description="响应编码，000000为接口正常")
    success: bool = Field(..., description="推理成功标识")
    message: str = Field(..., description="提示信息")
    time_stamp: str = Field(..., description="返回消息时间戳，ISO8601格式")
    data: dict | None = Field(None, description="返回数据")

# 响应模型工具函数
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
        data=data,
        time_stamp=datetime.now().isoformat(timespec="seconds"),
    )

#==========以下是执行服务的API接口==========
# 心跳请求
@app.get("/healthCheck")
def health_check():
    return "OK"

@app.post("/test_agent/v1/task_split")
def task_split_endpoint(req: TaskSplitRequest):
    try:
        mode = req.mode
        image_path = req.image_path
        task = req.step
        device_type = req.device
        last_res = req.last_instruction_list
        re_num = req.regeneration_instruction_num
        if not task:
            return make_response(code='000001', success=False, message="task is requred.")                    
        if int(mode) == 1 and (not last_res or not re_num):
            return make_response(code='000002', success=False, message="last_instruction_list and regeneration_instruction_num are required.")
        if int(mode) == 2 and not last_res:
            return make_response(code='000002', success=False, message="last_instruction_list is required.")
        # 下载&转码图像
        image_data = None
        if image_path:
            try:
                image_data, error = download_image_to_base64(image_path, os.path.join(BASE_FILE_DIR, "task_split"))
                if not image_data:
                    return make_response(code='000002', success=False, message=f"image download failed.")
                if error:
                    return make_response(code='000002', success=False, message=f"image download failed. {str(error)}")
            except Exception as e:
                return make_response(code='000002', success=False, message=f"image download failed. {str(e)}")

        # 调用task_split模块
        try:
            start = time.time()                                
            if image_data:
                results = spliter.infer(mode=mode, task=task, img_base64=image_data, last_res=last_res, re_number=re_num, device_type=device_type)
            else:
                results = spliter.infer(mode=mode, task=task, img_base64=None, last_res=last_res, re_number=re_num, device_type=device_type)
            infer_time = time.time() - start
        except Exception as e:
            return make_response(code='000004', success=False, message=f"task_split model infer process failed. {str(e)}")
        return make_response(success=True, data=results)

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/test_agent/v1/case_split")
def case_split_endpoint(req: CaseSplitRequest):    
    try:
        mode = req.mode
        last_res = req.last_instruction_list
        re_id = req.regeneration_case_id
        data = req.data
        if not data:
            return make_response(code='000001', success=False, message="data is requred.")
        if int(mode) == 1 and (not last_res or not re_id):
            return make_response(code='000002', success=False, message="last_instruction_list and regenerate_case_id are required.")
        if int(mode) == 2 and not last_res:
            return make_response(code='000002', success=False, message="last_instruction_list is required.")
        # === 第一步：同步预处理所有 case（校验 + 下载图像）===
        preprocessed_cases = []
        for test_case in data:
            script_id = test_case.script_id
            test_case_id = test_case.test_case_id
            test_case_name = test_case.test_case_name
            device = test_case.device
            image_list = test_case.image_list
            step_list = test_case.step_list
            if not script_id:
                return make_response(code='000002', success=False, message="script_id is required.")
            if not test_case_name:
                return make_response(code='000002', success=False, message="test_case_name is required.")
            if not test_case_id:
                return make_response(code='000002', success=False, message="test_case_id is required.")
            if not step_list:
                return make_response(code='000002', success=False, message="step_list is required.")
            # 下载&转码图像
            image_b64_lis = []
            for image_path in image_list:
                image_data, error = download_image_to_base64(image_path, os.path.join(BASE_FILE_DIR, "case_split"))
                if not image_data:
                    return make_response(code='000011', success=False, message=f"image {image_path} download failed.")
                if error:
                    return make_response(code='000011', success=False, message=f"image {image_path} download failed. {str(error)}")
                image_b64_lis.append(image_data)
            # 组装请求
            case = {                
                "test_case_name": test_case_name,
                "steps": step_list
            }
            # 保存预处理结果
            preprocessed_cases.append({
                'index': len(preprocessed_cases),
                'script_id': script_id,
                'test_case_id': test_case_id,
                'test_case_name': test_case_name,
                'case': str(case),
                'image_b64_lis': image_b64_lis,                
                'device': device
            })
        # 调用模型并发推理
        if int(mode) == 1:
            results = []
            for item in preprocessed_cases:
                if item['test_case_id'] == re_id:
                    try:
                        res = case_spliter.infer(case=item['case'], img_lis=item['image_b64_lis'], device_type=item['device'])
                        res['script_id'] = item['script_id'] 
                        res['test_case_name'] = item['test_case_name']
                        res['test_case_id'] = item['test_case_id']
                        results.append(res)
                    except Exception as e:
                        return make_response(code='000004', success=False, message=f"case {preprocessed_cases[idx]['test_case_id']} split infer process failed. {str(e)}")
        else:
            results = [None] * len(preprocessed_cases)
            def infer_single(item):
                try:
                    res = case_spliter.infer(case=item['case'], img_lis=item['image_b64_lis'], device_type=item['device'])
                    if res is None:
                        raise Exception("case_spliter.infer returned None")
                    res['script_id'] = item['script_id']
                    res['test_case_name'] = item['test_case_name']
                    res['test_case_id'] = item['test_case_id']
                    return item['index'], res, None
                except Exception as e:
                    return item['index'], None, e
            max_workers = min(8, len(preprocessed_cases))  # 线程参数
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [executor.submit(infer_single, item) for item in preprocessed_cases]
                for future in as_completed(futures):
                    idx, res, err = future.result()
                    if err:
                        # 如果一个 case 失败就整个接口失败
                        return make_response(code='000004', success=False, message=f"case {preprocessed_cases[idx]['test_case_id']} split infer process failed. {str(err)}")
                    results[idx] = res
        #返回结果
        return make_response(success=True, data={"results": results})

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/test_agent/v1/gui_agent")
def gui_agent_endpoint(req: GUIAgentRequest):
    try:
        mode = req.mode
        image_url = req.image
        parsed_image_url = req.parsed_image
        box_dic = req.box_dic
        task = req.task_description        
        if not task:
            return make_response(code='000001', success=False, message="task is requred.")
        if not image_url:
            return make_response(code='000002', success=False, message="image url are required.")
        if int(mode) == 1 and (not parsed_image_url or not box_dic):
            return make_response(code='000003', success=False, message="parsed image url and parsed_box_dic are required.")
        # 下载&转码原始图像
        try:
            image_data, error = download_image_to_base64(image_url, os.path.join(BASE_FILE_DIR, "gui_agent"), "image")
            if not image_data:
                return make_response(code='000002', success=False, message=f"image download failed.")
            if error:
                return make_response(code='000002', success=False, message=f"image download failed. {str(error)}")
        except Exception as e:
            return make_response(code='000002', success=False, message=f"image download failed. {str(e)}")
        parsed_image_data = None
        if int(mode) == 1:
            # 下载&转码parsed_image
            try:
                parsed_image_data, error = download_image_to_base64(parsed_image_url, os.path.join(BASE_FILE_DIR, "gui_agent"), "parsed_image")
                if not parsed_image_data:
                    return make_response(code='000002', success=False, message=f"parsed image download failed.")
                if error:
                    return make_response(code='000002', success=False, message=f"parsed image download failed. {str(error)}")
            except Exception as e:
                return make_response(code='000002', success=False, message=f"parsed image download failed. {str(e)}")
        # 调用gui_agent模块
        try:
            start = time.time()
            final_res, final_image, process_image, box_dic = agent.visual_navigation(mode=mode, img_base64=image_data, parsed_img_base64=parsed_image_data, box_dic=box_dic, task=task)
            infer_time = time.time() - start
        except Exception as e:
            return make_response(code='000004', success=False, message=f"infer_gui_agent model infer process failed. {str(e)}")
        # 将process_image和final_image上传到临时目录
        try:
            process_image_save_name = uuid.uuid4().hex + ".png"
            process_image_url, error = upload_image(os.path.join(BASE_FILE_DIR, "gui_agent", process_image_save_name), process_image)
            if not process_image_url:
                return make_response(code='000002', success=False, message=f"process image upload failed.")
            if error:
                return make_response(code='000002', success=False, message=f"process image upload failed. {str(error)}")
        except Exception as e:
            return make_response(code='000002', success=False, message=f"process image upload failed. {str(e)}")
        try:
            final_image_save_name = uuid.uuid4().hex + ".png"
            final_image_url, error = upload_image(os.path.join(BASE_FILE_DIR, "gui_agent", final_image_save_name), final_image)
            if not final_image_url:
                return make_response(code='000002', success=False, message=f"final image upload failed.")
            if error:
                return make_response(code='000002', success=False, message=f"final image upload failed. {str(error)}")
        except Exception as e:
            return make_response(code='000002', success=False, message=f"final image upload failed. {str(e)}")
        # 返回结果
        data = {
            "final_res": final_res,
            "final_image": final_image_url,
            "process_image": process_image_url,
            "box_dic": box_dic
        }
        return make_response(success=True, data=data)

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



@app.post("/test_agent/v1/execute_judge")
def gui_execute_judge(req: ExecuteJudgeRequest):
    try:
        img_before_path = req.image_before_path
        img_during_path = req.image_during_path
        img_after_path = req.image_after_path
        task = req.task
        expected_res = req.expected_res if req.expected_res else None
        if not img_before_path or not img_after_path:
            return make_response(code='000001', success=False, message="images before and after are required.")
        # 下载图像
        img_before = img_during = img_after = None
        if img_during_path:
            try:
                img_during, error = download_image_to_base64(img_during_path, os.path.join(BASE_FILE_DIR, "execute_judge"), "img_during")
                if not img_during:
                    return make_response(code='000012', success=False, message=f"img_during download failed.")
                if error:
                    return make_response(code='000012', success=False, message=f"img_during download failed. {str(error)}")
            except Exception as e:
                return make_response(code='000002', success=False, message=f"img_during download failed. {str(e)}")
        try:
            img_before, error = download_image_to_base64(img_before_path, os.path.join(BASE_FILE_DIR, "execute_judge"), "img_before")
            img_after, error = download_image_to_base64(img_after_path, os.path.join(BASE_FILE_DIR, "execute_judge"), "img_after")
            if not img_before or not img_after:
                return make_response(code='000022', success=False, message=f"img_before or img_after download failed.")
            if error:
                return make_response(code='000022', success=False, message=f"img_before or img_after download failed. {str(error)}")
        except Exception as e:
            return make_response(code='000002', success=False, message=f"img_before or img_after download failed. {str(e)}")

        # 调用 execute_judge 模块
        try:
            final_res = judgmentor.infer_single_step(task, expected_res, img_before, img_during, img_after)
            is_correct = final_res["is_correct"]
            reason = final_res["reason"]
        except Exception as e:
            return make_response(code='000003', success=False, message=f"execute judge model infer process failed. {str(e)}")
        # 返回结果
        data = {
            "is_correct": is_correct,
            "reason": reason
        }
        return make_response(success=True, data=data)

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



# 启动命令（可选，建议用 uvicorn 命令行）
if __name__ == "__main__":
    import uvicorn
    import argparse
    from src.generate.utils.config_loader import load_config
    
    # 加载配置以获取端口
    try:
        cfg = load_config()
        default_port = cfg.get("Port", {}).get("gui-agent", 50200)
    except Exception:
        default_port = 50200

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=default_port)
    args = parser.parse_args()

    uvicorn.run("execute_service:app", host=args.host, port=args.port)








