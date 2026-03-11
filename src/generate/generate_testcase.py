# coding:utf-8
import re
import json
import logging
from typing import Optional
from pydantic import BaseModel, Field
import yaml
import os
from openai import OpenAI

from .utils.config_loader import get_LLM_config

# 获取LLM配置（统一由配置加载器读取）
llm_config = get_LLM_config()
API_KEY = llm_config.get('api_key', '')
MODEL_GENERATE_TESTCASE = llm_config.get('model_name', '')
URL_TESTCASE = llm_config.get('url', '') + '/chat/completions'
BASE_URL = llm_config.get('url', '')

# 导入提示词配置 - 统一绝对包导入
from src.prompts.testcase_prompt import (
    testcase_messages,
    prompts_case_beg0,
    make_testcase_schema,
    testcase_messages_regenerate,
    prompts_case_regenerate_beg0,
)

logger = logging.getLogger("GenerateTestcase")

header = {'Content-Type': 'application/json',
                  'Authorization': f'Bearer {API_KEY}'
                }

def safe_parse_llm_json(text: str) -> dict:
    if not isinstance(text, str):
        raise ValueError("LLM返回内容不是字符串")
    candidate = text
    block = re.search(r"```json(.*?)```", candidate, re.DOTALL | re.IGNORECASE)
    if block:
        candidate = block.group(1).strip()
    else:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end > start:
            candidate = candidate[start:end + 1].strip()
        else:
            candidate = candidate.strip()
    candidate = candidate.replace("True", "true").replace("False", "false").replace("None", "null")
    return json.loads(candidate)

def _env_int(name: str, default: int) -> int:
    try:
        v = os.getenv(name, "")
        return int(str(v).strip()) if str(v).strip() else int(default)
    except Exception:
        return int(default)


LLM_TIMEOUT_SECONDS = _env_int("LLM_TIMEOUT_SECONDS", 60)
LLM_MAX_TOKENS_TESTCASE = _env_int("LLM_MAX_TOKENS_TESTCASE", 800)


def generate_testcase(itemcase):
    prompts_new = update_prompt_case(itemcase)
    mode_val = int(getattr(itemcase, "mode", 0) or 0)
    last_name = str(getattr(itemcase, "last_test_case_name", "") or "")
    use_regenerate = bool(mode_val in (1, 2) and last_name.strip())
    if use_regenerate:
        prompts_new = update_prompt_case(itemcase, mode=mode_val, last_test_case_name=last_name)
        messages = testcase_messages_regenerate + [{'role': 'user', 'content': prompts_new}]
    else:
        messages = testcase_messages + [{'role': 'user', 'content': prompts_new}]
    try:
        client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=LLM_TIMEOUT_SECONDS)
        completion = client.chat.completions.create(
            model=MODEL_GENERATE_TESTCASE,
            temperature=0.0,
            max_tokens=LLM_MAX_TOKENS_TESTCASE,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "TestCase", "schema": make_testcase_schema()},
            },
            messages=messages,
            stream=False,
        )
        rst = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error("[GenerateTestcase] LLM调用失败: %s", str(e))
        raise
    print("测试用例生成结果：",rst)
    if isinstance(rst, str):
        rst = re.sub(r"<think>.*?</think>", "", rst, flags=re.DOTALL).strip()
    ll = safe_parse_llm_json(rst)
    if use_regenerate:
        if str(ll.get("testCaseName", "") or "").strip() == last_name.strip():
            prompts_retry = prompts_new + "\n请确保 testCaseName 与上次不同。"
            messages_retry = testcase_messages_regenerate + [{'role': 'user', 'content': prompts_retry}]
            completion = client.chat.completions.create(
                model=MODEL_GENERATE_TESTCASE,
                temperature=0.0,
                max_tokens=LLM_MAX_TOKENS_TESTCASE,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "TestCase", "schema": make_testcase_schema()},
                },
                messages=messages_retry,
                stream=False,
            )
            rst2 = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
            if isinstance(rst2, str):
                rst2 = re.sub(r"<think>.*?</think>", "", rst2, flags=re.DOTALL).strip()
            ll = safe_parse_llm_json(rst2)
    # text_outputs = format_combined_test_points(ll)
    text_outputs = json.dumps([ll],ensure_ascii=False)

    return text_outputs


class ItemCase(BaseModel):
    sys_name: str = "测试流程平台"
    func_module: str = ""
    func_module_desc: str = ""
    prompt: str = Field(
        # default="测试点：票据类型为【截留支票】时，支取方式选择现金，输入正确的票据号码、16位支付密码、付款人账号和付款人名称，交易成功。",
        # description="输入测试点", 
        max_length=500)
    testcase_format: str = "{\"test_case_name\":\"\",\"precondition\":\"\",\"test_case_type\":\"\",\"test_case_steps\":[{\"step_name\":\"\",\"idx\": \"\",\"step_description\":\"\",\"step_result\":\"\"},{\"step_name\":\"\",\"idx\": \"\",\"step_description\":\"\",\"step_result\":\"\"},{\"step_name\":\"\",\"idx\": \"\",\"step_description\":\"\",\"step_result\":\"\"}]}"
    message: Optional[list] = []
    mode: Optional[int] = 0
    last_test_case_name: Optional[str] = ""


def update_prompt_case(itemcase, mode: int = 0, last_test_case_name: str = ""):
    """测试用例prompt生成格式

    :param itemcase:
    :return: prompt
    """
    in_sys_name = itemcase.sys_name
    in_func_module = itemcase.func_module
    in_func_module_dec = itemcase.func_module_desc
    in_prompt = itemcase.prompt
    in_testcase_format = itemcase.testcase_format

    if int(mode or 0) in (1, 2) and str(last_test_case_name or "").strip():
        prompts_new = prompts_case_regenerate_beg0.replace('{0}', in_sys_name) \
            .replace('{1}', in_func_module) \
            .replace('{2}\n', "功能描模块述如下：" + in_func_module_dec + '\n' if in_func_module_dec else '') \
            .replace('{4}', str(in_testcase_format)) \
            .replace('{5}', in_prompt) \
            .replace('{6}', str(last_test_case_name))
        return prompts_new

    prompts_new = prompts_case_beg0.replace('{0}', in_sys_name) \
        .replace('{1}', in_func_module) \
        .replace('{2}\n', "功能描模块述如下：" + in_func_module_dec + '\n' if in_func_module_dec else '') \
        .replace('{4}', str(in_testcase_format)) \
        .replace('{5}', in_prompt)
    return prompts_new

