# coding:utf-8
import warnings as _early_warnings
_early_warnings.filterwarnings(
    "ignore",
    message=r"Protobuf gencode version .* is exactly one major version older than the runtime version",
    category=UserWarning,
    module=r"google\.protobuf\.runtime_version"
)
# 导入命令行参数解析模块
import argparse
# 导入JSON数据处理模块
import json
# 导入日志记录模块
import logging
# 统一抑制某些第三方库的非致命告警
import warnings
# 导入HTTP请求模块
import requests
import urllib.parse

# 导入ASGI服务器模块
import uvicorn
# 导入FastAPI框架核心模块
from fastapi import FastAPI, Body, BackgroundTasks  # ★ 修改：新增 BackgroundTasks
from typing import List
from datetime import datetime
# 导入FastAPI响应类型
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path

import sys                                             
#sys.path.append("../RAG_workspace_public")

base_dir = Path(__file__).resolve().parent.parent
sys.path.append(str(base_dir / "RAG_workspace_public"))
print(base_dir)

# 导入测试报文生成模块
from src.generate_message import generate_message
# 导入测试点生成模块及其数据模型
from src.generate_testpoint import generate_testpoint, ItemPoint
# 导入测试用例生成模块及其数据模型
from src.generate_testcase import generate_testcase, ItemCase
# 导入基础对话模块及其数据模型
from src.basic_chat_fixed_v2 import basic_chat, simple_chat, ChatRequest

# 导入RAG增强模块
from src.generate_testpoint_rag import (
    generate_testpoint_rag, ItemPointRAG, get_rag_knowledge_stats,
    search_rag_knowledge, compare_generation_methods
)
from src.rag.rag_langchain import initialize_rag_system, get_rag_instance

# 导入测试用例RAG增强模块
from src.generate_testcase_rag import (
    generate_testcase_rag, ItemCaseRAG, 
    search_testcase_knowledge, get_testcase_rag_stats,
    initialize_testcase_rag_system
)

# Pydantic request models
from pydantic import BaseModel, Field

# ★ 修改：引入后台离线流水线（extract_funcPoint → chunk）
from offline_pipeline import run_offline_pipeline

# ---- Demand list API request body (Pydantic model for proper OpenAPI example) ----
class DemandListBody(BaseModel):
    file_path: str = Field(
        ...,
        description="需求文档文件名（仅文件名，例如 xxx.docx）",
        json_schema_extra={"example": "8234b1c0cc254b00a7e3176b3aaf4305_2025_08_19_1f2d2fc1fcda480097fc30c474ea1d72.txt"}
    )

TIMEOUT_KEEP_ALIVE = 60  # seconds.
app = FastAPI()

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许的前端来源
    allow_credentials=False,
    allow_methods=["*"],  # 允许所有 HTTP 方法
    allow_headers=["*"],  # 允许所有头部
)

# 抑制 protobuf 版本提示类 UserWarning
warnings.filterwarnings(
    "ignore",
    message=r"Protobuf gencode version .* is exactly one major version older than the runtime version",
    category=UserWarning,
    module=r"google\.protobuf\.runtime_version"
)

# 抑制 openpyxl 关于默认样式的非致命 UserWarning
warnings.filterwarnings(
    "ignore",
    message=r"Workbook contains no default style, apply openpyxl's default",
    category=UserWarning,
    module=r"openpyxl\.styles\.stylesheet"
)

def _respond_and_log_demand_list(payload: dict) -> JSONResponse:
    """统一在后台输出 /test_agent/demand_list 的响应内容，并返回响应。"""
    try:
        logging.info("/test_agent/demand_list response body: %s", json.dumps(payload, ensure_ascii=False))
    except Exception:
        logging.info("/test_agent/demand_list response body (raw): %s", str(payload))
    return JSONResponse(payload)

# 定义一个异步POST请求处理函数，用于生成测试报文
@app.post("/test_agent/v1/test_message")
async def generate_messages(request: dict) -> Response:
    """测试报文生成"""
    try:
        requestList = request['requestList']
        rst = await generate_message(requestList)
        ret = {'code': '000000', "data": rst, "message":"success","moreInfo": ""}
    except Exception as e:
        ret = {'code': '000001', "data": "", "message":str(e),"moreInfo": ""}
    return JSONResponse(ret)


@app.post("/test_agent/v1/test_point_old")
async def generate_testpoints(itempoint: ItemPoint) -> Response:
    """原始测试点生成功能"""
    try:
        result = generate_testpoint(itempoint)
        return JSONResponse({'code': '000000', "data": result})
    except Exception as e:
        logging.error("Error occurred: {}".format(str(e)))
        return JSONResponse({'code':'000011', 'err_msg': str(e)})


# === RAG增强测试点生成API（批量，入参为 List[ItemPointRAG]） ===
@app.post("/test_agent/v1/test_point")
async def generate_testpoints_rag(
    items: List[ItemPointRAG] = Body(
        ...,
        embed=True,
        example={
            "items": [
            {
                "demand_list_id": "UUID111",
                "demand_list_description": "功能点描述111",
                "sys_name": "RAG增强测试点生成",
                "prompt": "验证是否可成功登入",
                "testpoint_max_number": 10,
                "use_rag": True,
                "use_memory": False
            },
            {
                "demand_list_id": "UUID222",
                "demand_list_description": "功能点描述222",
                "sys_name": "RAG增强测试点生成",
                "prompt": "重新生成测试用户登录功能",
                "testpoint_max_number": 10,
                "use_rag": True,
                "use_memory": True,
                "dialog_id": "dlg-002",
                "dialog_list": [
                    {"role": "user", "content": "请生成关于'系统登录功能'的测试点，3条"},
                    {"role": "assistant", "content": "需要用户提供登录账号密码"},
                    {"role": "user", "content": "账号admin，密码password"}
                ]
            }
        ]
    }
    )
) -> Response:
    """RAG增强测试点生成功能（批量）。即使只有一个对象，也以数组形式提交。"""
    data_list: List[dict] = []
    all_ok = True
    for idx, item in enumerate(items or []):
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

            if not success_flag or code != '000000':
                all_ok = False

            data_list.append({
                'demand_list_id': getattr(item, 'demand_list_id', ''),
                'test_point': test_point_str,
                'retrieved_count': retrieved_count_val,
                'retrieved_docs': retrieved_docs_list,
            })
        except Exception as e:
            logging.error("RAG测试点生成错误: {}".format(str(e)))
            all_ok = False
            data_list.append({
                'demand_list_id': getattr(item, 'demand_list_id', ''),
                'test_point': '',
                'retrieved_count': 0,
                'retrieved_docs': []
            })

    return JSONResponse({
        'code': '000000' if all_ok else '000010',
        'success': bool(all_ok),
        'message': '' if all_ok else '部分或全部生成失败',
        'time_stamp': datetime.now().isoformat(timespec='seconds'),
        'data': data_list
    })


@app.post("/test_agent/v1/test_point_compare")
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
        logging.error("测试点生成方法比较错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'data': "",
            'message': f"比较失败: {str(e)}"
        })


@app.get("/test_agent/v1/rag_stats")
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
        logging.error("获取RAG统计信息错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'err_msg': str(e)
        })


@app.post("/test_agent/v1/rag_search")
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
        logging.error("RAG知识库搜索错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'err_msg': str(e)
        })


@app.post("/test_agent/v1/rag_initialize")
async def initialize_rag(request: dict) -> Response:
    """初始化RAG系统"""
    try:
        force_rebuild = request.get('force_rebuild', False)
        
        init_result = initialize_rag_system(force_rebuild)
        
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
        logging.error("RAG系统初始化错误: {}".format(str(e)))
        return JSONResponse({
            'code': '000011',
            'err_msg': str(e)
        })


@app.post("/test_agent/test_case/old")
async def generate_testcases_old(itemcase: ItemCase) -> Response:
    """原始测试用例生成功能"""
    try:
        result = generate_testcase(itemcase)
        return JSONResponse({'code': '000000', "data": result})
    except Exception as e:
        logging.error("Error occurred: {}".format(str(e)))
        return JSONResponse({'code':'000011', 'err_msg': str(e)})


# === RAG增强测试用例生成API（批量，入参为 List[ItemCaseRAG]） ===
@app.post("/test_agent/v1/test_case")
async def generate_testcases_rag(
    items: List[ItemCaseRAG] = Body(
        ...,
        embed=True,
        example={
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
                "dialog_list": []
            },
            {
                "test_point_id": "",
                "demand_list_id": "UUID222",
                "demand_list_description": "功能点描述222",
                "sys_name": "测试用例生成",
                "prompt": "为数据申请功能生成测试用例",
                "testcase_max_number": 3,
                "use_rag": True,
                "use_memory": True,
                "dialog_id": "dlg-002",
                "dialog_list": [
                    {"role": "user", "content": "请为数据申请功能生成2条测试用例"}
                ]
            }
        ]
        }
    )
) -> Response:
    """RAG增强测试用例生成功能（批量）。即使只有一个对象，也以数组形式提交。"""
    data_list: List[dict] = []
    all_ok = True
    for idx, item in enumerate(items or []):
        try:
            r = generate_testcase_rag(item)
            code = '000000'
            success_flag = True
            test_point_id_val = getattr(item, 'test_point_id', '')
            demand_list_id_val = getattr(item, 'demand_list_id', '')
            test_case_name_val = ''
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
                # 兼容两种返回：新结构(test_case_name/type/steps) 与 旧结构(test_case 字符串或数组)
                if 'test_case_name' in d or 'test_case_steps' in d:
                    test_case_name_val = d.get('test_case_name', '')
                    test_case_type_val = d.get('test_case_type', '')
                    test_case_steps_val = d.get('test_case_steps', []) or []
                elif 'test_case' in d:
                    test_case = d.get('test_case')
                    # 若 test_case 为字符串JSON或列表，尽力解析为 list[dict]
                    try:
                        import json as _json
                        if isinstance(test_case, str) and test_case.strip():
                            parsed = _json.loads(test_case)
                            if isinstance(parsed, list) and parsed:
                                first = parsed[0] if isinstance(parsed[0], dict) else {}
                                test_case_name_val = first.get('testCaseName') or ''
                                test_case_type_val = first.get('testCaseType') or ''
                                # 步骤归一化
                                steps = first.get('steps', [])
                                norm_steps = []
                                for s in steps or []:
                                    if isinstance(s, dict):
                                        norm_steps.append({
                                            'step_name': s.get('step_name') or s.get('stepName') or '',
                                            'idx': s.get('idx') or s.get('stepIndex') or 0,
                                            'step_description': s.get('step_description') or s.get('stepDescription') or '',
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
                all_ok = False

            if not success_flag or code != '000000':
                all_ok = False

            data_list.append({
                'test_point_id': test_point_id_val,
                'demand_list_id': demand_list_id_val,
                'test_case_name': test_case_name_val,
                'test_case_type': test_case_type_val,
                'test_case_steps': test_case_steps_val,
                'retrieved_count': retrieved_count_val,
                'retrieved_docs': retrieved_docs_list,
            })
        except Exception as e:
            logging.error("RAG测试用例生成错误: {}".format(str(e)))
            all_ok = False
            data_list.append({
                'test_point_id': getattr(item, 'test_point_id', ''),
                'demand_list_id': getattr(item, 'demand_list_id', ''),
                'test_case_name': '',
                'test_case_type': '',
                'test_case_steps': [],
                'retrieved_count': 0,
                'retrieved_docs': []
            })

    return JSONResponse({
        'code': '000000' if all_ok else '000010',
        'success': bool(all_ok),
        'message': '' if all_ok else '部分或全部生成失败',
        'time_stamp': datetime.now().isoformat(timespec='seconds'),
        'data': data_list
    })


@app.get("/test_agent/v1/testcase_rag_stats")
async def get_testcase_rag_stats_api() -> Response:
    """获取测试用例RAG知识库统计信息"""
    try:
        stats = get_testcase_rag_stats()
        return JSONResponse({'code': '000000', 'data': stats, 'message': 'success'})
    except Exception as e:
        logging.error("获取测试用例RAG统计信息错误: {}".format(str(e)))
        return JSONResponse({'code': '000011', 'err_msg': str(e)})


@app.post("/test_agent/v1/testcase_rag_search")
async def search_testcase_knowledge_api(request: dict) -> Response:
    """搜索测试用例RAG知识库"""
    try:
        query = request.get('query', '')
        top_k = request.get('top_k', 5)
        
        if not query:
            return JSONResponse({'code': '000001', 'message': '查询内容不能为空'})
        
        search_result = search_testcase_knowledge(query, top_k)
        
        return JSONResponse({'code': '000000', 'data': search_result, 'message': 'success'})
    except Exception as e:
        logging.error("测试用例RAG知识库搜索错误: {}".format(str(e)))
        return JSONResponse({'code': '000011', 'err_msg': str(e)})


@app.post("/test_agent/v1/testcase_rag_initialize")
async def initialize_testcase_rag_api(request: dict) -> Response:
    """初始化测试用例RAG系统"""
    try:
        init_result = initialize_testcase_rag_system()
        if init_result['status'] == '成功':
            return JSONResponse({'code': '000000','data': init_result,'message': '测试用例RAG系统初始化成功'})
        else:
            return JSONResponse({'code': '000011','data': init_result,'message': f"测试用例RAG系统初始化失败: {init_result.get('error', '未知错误')}"})
    except Exception as e:
        logging.error("测试用例RAG系统初始化错误: {}".format(str(e)))
        return JSONResponse({'code': '000011','err_msg': str(e)})


# ---- Demand list API request body ----
# class DemandListRequest(BaseModel):
#     file_path: str | None = Field(
#         default="data/数据管理平台需求规格说明书V0.20250717.docx",
#         description="DOCX 文档的绝对或相对路径"
#     )


@app.post("/test_agent/v1/demand_list")
async def generate_demand_list(
    body: DemandListBody,
    background_tasks: BackgroundTasks = None
) -> Response:
    """从DOCX文档提取需求功能点列表"""
    try:
        # 延迟导入，避免未安装依赖时影响其他接口
        try:
            # 只延迟导入需要第三方依赖的实现函数；resolve_paths 已在顶部从 utils 导入
            from demand_list_api.demand_list_response import extract_function_points
        except ModuleNotFoundError as e:
            missing = getattr(e, 'name', None)
            msg = (
                f"依赖缺失: 未找到模块 {missing or str(e)}。"
                "请安装依赖 python-docx、rank-bm25，并确认存在模块 demand_list_api.demand_list_response"
            )
            logging.error(f"Demand list import error (ModuleNotFound): {e}")
            return JSONResponse({'code': '000021', 'err_msg': msg})
        except ImportError as e:
            msg = (
                f"模块导入失败（可能是语法错误或循环导入）: {e}。"
                "请检查 demand_list_api/demand_list_response.py 是否存在语法错误"
            )
            logging.error(f"Demand list import error (ImportError): {e}")
            return JSONResponse({'code': '000022', 'err_msg': msg})
        except Exception as e:
            msg = f"模块导入异常: {e}"
            logging.error(f"Demand list import error (Other): {e}")
            return JSONResponse({'code': '000023', 'err_msg': msg})

        # 规范化输入：去空白，并将空字符串或占位符"string"视为 None
        def _norm(value: str | None) -> str | None:
            if value is None:
                return None
            s = str(value).strip()
            if not s or s.lower() == 'string':
                return None
            return s
        
        # --- 入口参数归一化：仅支持 JSON 对象 {"file_path": "..."} ---
        resolved: Path
        content: bytes | None = None
        safe_name: str | None = None
        
        # 仅接受 file_path 字符串（文件名，不含路径）
        path_input = _norm(getattr(body, 'file_path', None))
        
        if path_input:
            # 从 config.yml 读取 FILE_SERVER.url
            try:
                from utils.config_loader import load_config
                cfg = load_config()
                file_server_base = str((cfg.get('FILE_SERVER') or {}).get('url') or '').strip()
            except Exception as e:
                logging.error("读取配置文件失败: %s", e)
                return _respond_and_log_demand_list({
                    'code': '000003',
                    'success': False,
                    'message': f'配置读取失败或缺少 FILE_SERVER.url: {e}',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            if not file_server_base:
                return _respond_and_log_demand_list({
                    'code': '000003',
                    'success': False,
                    'message': '配置缺失: FILE_SERVER.url 为空',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            
            # 不允许传完整 URL
            if path_input.startswith('http://') or path_input.startswith('https://'):
                return _respond_and_log_demand_list({
                    'code': '000001',
                    'success': False,
                    'message': '仅支持文件名入参 file_path，不允许完整URL',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            
            # 仅支持“文件名”，不应包含路径分隔符
            normalized_rel = path_input.strip()
            if '/' in normalized_rel or normalized_rel.startswith('.'):
                return _respond_and_log_demand_list({
                    'code': '000001',
                    'success': False,
                    'message': 'file_path 仅支持文件名，不可包含路径',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            # 构造最终下载 URL：base + '/' + urlencoded(file_name)
            encoded_name = urllib.parse.quote(normalized_rel)
            url = f"{file_server_base.rstrip('/')}/{encoded_name}"

            try:
                resp = requests.get(url, timeout=30, stream=True, allow_redirects=True)
            except requests.exceptions.ConnectTimeout as e:
                return _respond_and_log_demand_list({
                    'code': '000012',
                    'success': False,
                    'message': f'网络超时: {url} ({e})',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            except requests.exceptions.ConnectionError as e:
                return _respond_and_log_demand_list({
                    'code': '000012',
                    'success': False,
                    'message': f'网络连接失败: {url} ({e})',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            except requests.exceptions.RequestException as e:
                return _respond_and_log_demand_list({
                    'code': '000012',
                    'success': False,
                    'message': f'网络请求异常: {url} ({e})',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })

            if resp.status_code == 200:
                content = resp.content
                safe_name = Path(path_input).name or 'downloaded.docx'
            elif resp.status_code == 404:
                return _respond_and_log_demand_list({
                    'code': '000002',
                    'success': False,
                    'message': f'文件不存在: {url}',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            else:
                return _respond_and_log_demand_list({
                    'code': '000013',
                    'success': False,
                    'message': f'下载失败: HTTP {resp.status_code}',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            
            # 校验扩展名，仅允许 .doc/.docx
            ext = Path(safe_name).suffix.lower()
            if ext not in {'.doc', '.docx'}:
                return _respond_and_log_demand_list({
                    'code': '000001',
                    'success': False,
                    'message': '仅支持 .doc/.docx',
                    'time_stamp': datetime.now().isoformat(timespec='seconds'),
                    'data': []
                })
            
            save_dir = Path.cwd() / "data"
            save_dir.mkdir(parents=True, exist_ok=True)
            dest = save_dir / Path(safe_name).name
            with open(dest, 'wb') as f:
                f.write(content)
            resolved = dest
            logging.info("已下载并保存文件到: %s", resolved)
        else:
            return _respond_and_log_demand_list({
                'code': '000001',
                'success': False,
                'message': '缺少入参：请在请求体中直接传入字符串路径',
                'time_stamp': datetime.now().isoformat(timespec='seconds'),
                'data': []
            })


        # 计算输出 JSON 路径
        out_json_file = Path("./jsons") / f"demand_list_response_{resolved.stem}.json"
        out_json_file.parent.mkdir(parents=True, exist_ok=True)

        try:
            extract_function_points(str(resolved), resolved.name, out_json_file)

        except FileNotFoundError as fe:
            missing = getattr(fe, 'filename', None) or str(resolved)
            return _respond_and_log_demand_list({
                'code': '000002',
                'success': False,
                'message': f'文件不存在: {missing}',
                'time_stamp': datetime.now().isoformat(timespec='seconds'),
                'data': []
            })

        # ★ 修改：抽取成功后，后台异步跑离线流水线（extract_funcPoint → chunk），不阻塞当前响应
        if background_tasks is not None:
            background_tasks.add_task(run_offline_pipeline, str(resolved), resolved.name)

        # 读取结果JSON并返回
        with open(out_json_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # 规范化：将 is_leaf 从 0/1 转为 bool，递归处理 children（仅当为对象列表时）
        def normalize_node(node: dict) -> dict:
            try:
                node['is_leaf'] = bool(node.get('is_leaf', 0))
            except Exception:
                node['is_leaf'] = bool(node.get('is_leaf'))
            children = node.get('children')
            # 仅当 children 为“非空且包含字典元素”的列表时才递归；
            # 若为 ID 列表（字符串/数字），保持原样
            if isinstance(children, list) and children and isinstance(children[0], dict):
                node['children'] = [normalize_node(ch) for ch in children]
            return node

        if isinstance(data, list):
            data = [normalize_node(n) for n in data]
        elif isinstance(data, dict):
            data = normalize_node(data)

        is_nonempty = bool(data) and (len(data) > 0)

        return _respond_and_log_demand_list({
            'code': '000000' if is_nonempty else '000010',
            'success': bool(is_nonempty),
            'message': 'success' if is_nonempty else '未解析到任何功能点',
            'time_stamp': datetime.now().isoformat(timespec='seconds'),
            'data': data if is_nonempty else []
        })
    except Exception as e:
        logging.error("需求列表抽取错误: {}".format(str(e)))
        return _respond_and_log_demand_list({
            'code': '000011',
            'success': False,
            'message': str(e),
            'time_stamp': datetime.now().isoformat(timespec='seconds'),
            'data': []
        })


@app.post("/test_agent/v1/basic_chat")
async def chat_with_summary(chat_request: ChatRequest) -> Response:
    """基础对话功能（包含用户输入总结）"""
    try:
        result = basic_chat(chat_request)
        return JSONResponse(result)
    except Exception as e:
        logging.error("Chat error occurred: {}".format(str(e)))
        return JSONResponse({'code': '000001', 'message': str(e)})


# @app.post("/nlpmp/testingcloud/simple_chat")
# async def simple_chat_api(request: dict) -> Response:
#     """简单对话功能（不包含总结功能）"""
#     try:
#         user_input = request.get('user_input', '')
#         if not user_input:
#             return JSONResponse({'code': '000001', 'message': '用户输入不能为空'})
#         
#         result = simple_chat(user_input)
#         return JSONResponse({
#             'code': '000000',
#             'data': {
#                 'answer': result,
#                 'original_input': user_input
#             },
#             'message': 'success'
#         })
#     except Exception as e:
#         logging.error("Simple chat error occurred: {}".format(str(e)))
#         return JSONResponse({'code': '000001', 'message': str(e)})

# @app.post("/test_agent/demand_list/upload")
# async def upload(file: UploadFile):
#     ext = Path(file.filename).suffix.lower()
#     if ext not in {".doc", ".docx"}:
#         raise HTTPException(400, "only .doc/.docx")
#     # file_id = f"{uuid4().hex}{ext}"            # 不暴露真实文件名
#     save_path = STORAGE_ROOT / file_id
#     with open(save_path, "wb") as f:
#         f.write(await file.read())
#     return {"code": "000000", "file_id": file_id}  # 返回相对ID，而非绝对路径


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=30100)
    
    args = parser.parse_args()
    
    print('parser##\t',parser)
    print('args####\t',args)
    
    # 启动时强制初始化RAG系统（包括rerank模型）
    print("🚀 启动时初始化RAG系统...")
    try:
        rag = get_rag_instance()
        rag.initialize(force_rebuild=False)
        print("✅ RAG系统初始化完成")
    except Exception as e:
        print(f"⚠️ RAG系统初始化失败: {e}")

    uvicorn.run(app,
                host=args.host,
                port=args.port,
                log_level="debug",
                timeout_keep_alive=TIMEOUT_KEEP_ALIVE)
