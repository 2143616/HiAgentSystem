"""
测试点生成模块
负责生成测试点，即测试的基本单位
"""

# coding:utf-8
# import re
import json
import logging
import requests
from typing import Optional
from pydantic import BaseModel, Field
import yaml
import os
import sys
from openai import OpenAI

# 移除运行时修改sys.path，统一使用绝对包导入

from .utils.config_loader import get_LLM_config

# 获取LLM配置（统一由配置加载器读取）
llm_config = get_LLM_config()
API_KEY = llm_config.get('api_key', '')
MODEL_GENERATE_TESTPOINT = llm_config.get('model_name', '')
URL_TESTPOINT = llm_config.get('url', '') + '/chat/completions'
BASE_URL = llm_config.get('url', '')

# 导入提示词配置 - 使用项目根目录路径
from src.prompts.testpoint_prompt import (
    testpoint_messages,
    prompts_point_beg0,
    make_testpoint_schema,
    testpoint_messages_regenerate,
    prompts_point_regenerate_beg0,
)

logger = logging.getLogger("GenerateTestpoint")

header = {'Content-Type': 'application/json',
                  'Authorization': f'Bearer {API_KEY}'
                }

def generate_testpoint(itempoint):
    """
    生成测试点
    Args:
        itempoint: 测试点生成参数
    Returns:
        生成的测试点列表
    """
    prompts_new = update_prompt_point(itempoint)
    mode_val = int(getattr(itempoint, "mode", 0) or 0)
    last_list = str(getattr(itempoint, "last_test_point_name", "") or "")
    exact_count = None
    use_regenerate = False
    if mode_val in (1, 2) and last_list.strip():
        parsed = json.loads(last_list)
        if isinstance(parsed, list) and parsed:
            exact_count = len(parsed)
            prompts_new = update_prompt_point(itempoint, mode=mode_val, last_test_point_name=last_list, testpoint_max_number=exact_count)
            use_regenerate = True

    if use_regenerate:
        messages = testpoint_messages_regenerate + [{'role': 'user', 'content': prompts_new}]
    else:
        messages = testpoint_messages + [{'role': 'user', 'content': prompts_new}]
    try:
        logger.info("[GenerateTestpoint] 原始方法提示词: %s", messages)
        print("[GenerateTestpoint] 原始方法提示词:", messages)
    except Exception:
        pass
    data = {
        "model": MODEL_GENERATE_TESTPOINT,
        "messages": messages,
        "stream": False,
        "temperature": 0.0
    }
    try:
        client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
        completion = client.chat.completions.create(
            model=MODEL_GENERATE_TESTPOINT,
            temperature=0.0,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "TestPoints", "schema": make_testpoint_schema()},
            },
            messages=messages,
        )
        completion_json = completion.model_dump_json()
        try:
            logger.info("[GenerateTestpoint] 原始方法模型完整响应: %s", completion_json)
            print("[GenerateTestpoint] 原始方法模型完整响应:", completion_json)
        except Exception:
            pass
        rst = json.loads(completion_json)["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error("[GenerateTestpoint] LLM调用失败: %s", str(e))
        raise
    print("测试点生成结果：",rst)
    
    # 将响应内容解析为JSON对象
    ll = json.loads(rst)
    if exact_count is not None and isinstance(ll, list) and len(ll) > exact_count:
        ll = ll[:exact_count]
    
    # 将JSON对象转换为字符串,确保中文字符正确显示
    text_outputs = json.dumps(ll, ensure_ascii=False)

    return text_outputs


# def format_combined_test_points(ll):
#     tmp = ['测试点{}：{}'.format(str(ind + 1), ii) for ind, ii in enumerate(ll)]
#     result = '[\n"' + '",\n"'.join(tmp) + '"\n]'
#     return result


class ItemPoint(BaseModel):
    """
    测试点参数模型
    """
    sys_name: Optional[str] = ""
    func_module: Optional[str] = ""
    func_module_desc: str = ""
    prompt: str = Field(
        # default='验证是否可成功登入', description="需求描述", 
    max_length=500)
    testpoint_max_number: int = Field(10, le=10, description="生成测试点数量")
    testpoint_format: str = "[\"\",\"\",\"\"]"
    message: Optional[list] = []
    mode: Optional[int] = 0
    last_test_point_name: Optional[str] = ""


def update_prompt_point(itempoint, mode: int = 0, last_test_point_name: str = "", testpoint_max_number: Optional[int] = None):
    """测试点prompt生成格式

    :param itempoint:
    :return: prompt
    """
    in_sys_name = itempoint.sys_name
    in_func_module = itempoint.func_module
    in_func_module_dec = itempoint.func_module_desc
    in_testpoint_max_number = testpoint_max_number if testpoint_max_number is not None else itempoint.testpoint_max_number
    in_testpoint_format = itempoint.testpoint_format
    in_prompt = itempoint.prompt

    if int(mode or 0) in (1, 2) and str(last_test_point_name or "").strip():
        prompts_new = prompts_point_regenerate_beg0.replace('{0}', in_sys_name) \
            .replace('{1}', in_func_module) \
            .replace('{2}\n', "功能描模块述如下：" + in_func_module_dec + '\n' if in_func_module_dec else '') \
            .replace('{3}', str(in_testpoint_max_number) if in_testpoint_max_number else '10') \
            .replace('{4}', str(in_testpoint_format)) \
            .replace('{5}', in_prompt) \
            .replace('{6}', str(last_test_point_name))
        return prompts_new

    prompts_new = prompts_point_beg0.replace('{0}', in_sys_name) \
        .replace('{1}', in_func_module) \
        .replace('{2}\n', "功能描模块述如下：" + in_func_module_dec + '\n' if in_func_module_dec else '') \
        .replace('{3}', str(in_testpoint_max_number) if in_testpoint_max_number else '10') \
        .replace('{4}', str(in_testpoint_format)) \
        .replace('{5}', in_prompt)
    return prompts_new



