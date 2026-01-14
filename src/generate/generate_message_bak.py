"""
测试报文生成模块
负责生成具体的测试数据，包括正确数据和测试用例
"""

from dataclasses import field

import requests
import math
import copy
import json
import time
import re
from openai import OpenAI

# 导入配置 - 使用项目根目录路径
import sys
import os

#添加系统路径
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))
ROOT_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.prompts.message_config import (
    message_true_messages,
    message_true_query,
    message_inference_messages,
    message_inference_query,
    make_message_true_schema,
    make_message_inference_schema,
)
from src.log_set import LogManager
logger = LogManager.get_logger("GenerateMessage")

# 导入aliyun LLM配置
from src.generate.utils.config_loader import get_LLM_config, get_LLM_config_aliyun
llm_config = get_LLM_config()
#获取配置文件中的API_KEY,model_name,url
# API_KEY, MODEL_aliyun = llm_config.get('api_key', ''), llm_config.get('model_name', '')
# URL_aliyun = llm_config.get('url', '')
API_KEY, MODEL_GENERATE_MESSAGE = llm_config.get('api_key', ''), llm_config.get('model_name', '')
URL_MESSAGE = llm_config.get('url', '') + '/chat/completions'
BASE_URL = llm_config.get('url', '')


# header = {'Content-Type': 'application/json'}
header = {'Content-Type': 'application/json',
          'Authorization': f'Bearer {API_KEY}'
        }
fieldlist = ['fieldChn', 'fieldName', 'type', 'length', 'required', 'fieldDesc', 'dataRule', 'pointRule']

#组合测试结果
def cop_result(fieldName , ture_json,inference_json):
    """
    组合测试结果
    Args:
        fieldName: 字段名
        ture_json: 正确的JSON数据
        inference_json: 推理结果
    Returns:
        组合后的测试结果
    """
    
    ture_json[fieldName] = inference_json['testCase']
    rst = {
        "fieldName" : fieldName,
        "pointValue": inference_json['testCase'],  # "SQ1234567",
        "pointResult":inference_json['expectedResult'],  # "正确",
        "pointJson": json.dumps(ture_json,ensure_ascii=False),
        # "{\"requestID\": \"SQ1234567\", \"channelNo\": \"ABCDEFGHIGKLMNOPQRRQ\", \"operator\": \"E-12345678\", \"requestTimesamp\": \"20240501123005123321\", \"userID\": \"A1b2C3d4\", \"password\": \"9e107d9d372bb6826bd81d3542a4db6996bd4a2453d18db6286bb273d9d701e996bd4a2453d18db6286bb273d9d701e996bd\", \"mode\": \"OA\"}",
        "pointRule": inference_json['ruleDesc']  # "长度检查，字段长度为小于10"
    }
    return rst

#测试报文生成的主函数
async def generate_message(requestList):
    """
    生成测试报文的主函数
    Args:
        requestList: 请求列表，包含字段信息
    Returns:
        生成的测试报文列表
    """
    t1 = time.time()
    # 生成生成正确组合
    true_json = fun_rule_ture(requestList)
    try:
        logger.info("[GenerateMessage] 生成的正确数据样例: %s", json.dumps(true_json, ensure_ascii=False)[:300])
    except Exception:
        pass

    # 生成测试内容 批量
    result_list = await fun_batch_inference(requestList, true_json)
    t2 = time.time()
    print('耗时：', t2 - t1)
    return result_list

#生成正确的字段数据
def fun_rule_ture(input_list, size=3):
    """fun_rule_ture   使用数据生成规则，生成正确的字段数据
    input_list :
        [
            {'fieldChn':'','fieldName':'','type':'','length':'','required':'','fieldDesc':'',
            'dataRule':'', 'pointRule':''},...
        ]
    size : int 每次生成size个变量，默认3。单次生成过多会导致效果变差
    """
    result = {}
    for input_js in input_list:

        line = [input_js[i] for i in
                 ['fieldChn','fieldName','type','length','required','fieldDesc','dataRule','pointRule']]
        data_in = '\t'.join(line[:-1])
        messages = message_true_messages + [{"role":"user","content":message_true_query.format(data_in)}]
        data = {
            "model": MODEL_GENERATE_MESSAGE, #内网服务器模型
            # "model": MODEL_aliyun, # 公网api模型
            "messages": messages,
            "stream": False,
            "temperature": 0
    
            # "tools": [
            #     {
            #         "type": "function",
            #         "function": {
            #             "name": "generate_message",
            #             "description": "根据字段信息，生成正确的字段数据",
            #             "parameters": {
            #                 "type": "object",
            #                 "properties": {
            #                     "fieldName": {"type": "string"},
            #                     "pointValue": {"type": "string"},
            #                 },
            #             },
            #             "required": ["fieldName", "pointValue"]
            #         }
            #     }
            # ],
            # "tool_choice": {
            #     "type": "function",
            #     "function": {"name": "generate_message"}
            # }
            
        }
        try:
            logger.info("[GenerateMessage] 请求体预览: %s", json.dumps({k: (v if k!="messages" else f"len={len(v)}") for k,v in data.items()}, ensure_ascii=False))
        except Exception:
            pass
        try:
            client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
            completion = client.chat.completions.create(
                model=MODEL_GENERATE_MESSAGE,
                temperature=0,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "MessageTrue", "schema": make_message_true_schema()},
                },
                messages=messages,
            )
            rst = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
            print(f"model back: {rst}")
        except Exception as e:
            _last = ""
            try:
                _last = str((messages[-1] or {}).get("content", ""))[:300]
            except Exception:
                _last = ""
            _status = getattr(e, "status_code", None)
            _request_id = getattr(e, "request_id", None)
            _resp = getattr(e, "response", None)
            _headers = None
            _resp_text = ""
            try:
                if _resp is not None:
                    _headers = dict(getattr(_resp, "headers", {}) or {})
                    _status = _status or getattr(_resp, "status_code", None)
                    _resp_text = str(getattr(_resp, "text", "") or "")[:400]
            except Exception:
                pass
            _body = getattr(e, "body", None)
            if not _resp_text and _body is not None:
                try:
                    _resp_text = (json.dumps(_body, ensure_ascii=False) if not isinstance(_body, str) else _body)[:400]
                except Exception:
                    _resp_text = str(_body)[:400]
            logger.error(
                "[GenerateMessage] 测试报文LLM调用失败 stage=%s url=%s model=%s schema=%s messages=%s request_id=%s status=%s headers=%s resp=%s last=%s err=%s",
                "MessageTrue",
                BASE_URL,
                MODEL_GENERATE_MESSAGE,
                "MessageTrue",
                len(messages),
                _request_id,
                _status,
                _headers,
                _resp_text,
                _last,
                repr(e),
                exc_info=True,
            )
            raise
        # 清理思考标签
        if isinstance(rst, str):
            rst = re.sub(r"<think>.*?</think>", "", rst, flags=re.DOTALL).strip()
        if not rst:
            raise ValueError("LLM响应缺少content")
        rst_js = json.loads(rst)

        fieldLength = line[3]
        fieldtype = line[2]

        if fieldtype == 'String':
            # response[line[1]] = response[line[1]][:int(fieldLength)]
            result[rst_js['fieldName']] = rst_js['pointValue'][:int(fieldLength)]

        elif fieldtype == 'int':
            # response[line[1]] = int(str(response[line[1]])[:int(fieldLength)])
            result[rst_js['fieldName']] = int(str(rst_js['pointValue'])[:int(fieldLength)])
        # result[rst_js['fieldName']] = rst_js['pointValue']

    return result

#类型检查和规则验证
def type_check(ii,value):
    ii['testCase'] = str(ii['testCase'])
    value['length'] = int(value['length'])
    # 长度检查
    if 'ruleDesc' in ii and '长度检查' in ii['ruleDesc']:
        ii['testCase'] = fun_sigle_length(ii['ruleDesc'], ii['testCase'], value['length'])

        # 长度检查：小于:正确
        if '小于' in ii['ruleDesc'] and "长度只能为" not in value['pointRule']:
            ii['expectedResult'] = "正确"
        # 长度只能为XX的验证：小于：错误
        if '小于' in ii['ruleDesc'] and "长度只能为{}".format(value['length']) in value['pointRule']:
            ii['expectedResult'] = "错误"

    elif '枚举' not in value['dataRule'] and '' not in ii['ruleDesc']:
        ii['testCase'] = mirror_pad_string(ii['testCase'], int(value['length']))

    elif '枚举' in value['dataRule'] and '长度检查' in ii['ruleDesc']:
        if ii['testCase'] not in value['dataRule']:
            ii['expectedResult'] = "错误"
    else:
        ii['testCase'] = ii['testCase'][:int(value['length'])]

    return ii

#批量生成测试用例
async def fun_batch_inference(input_list ,true_json):
    result_list = []
    for value in input_list:
        data_in =  '\t'.join([value[i] for i in
               ['fieldChn', 'fieldName', 'type', 'length', 'required', 'fieldDesc', 'dataRule', 'pointRule']])

        messages = message_inference_messages + [{"role":"user","content":message_inference_query.format(data_in)}]
        data = {
            "model": MODEL_GENERATE_MESSAGE,
            "messages": messages,
            "stream": False,
            "format": {
                "type": "array",
                "items":{
                    "type": "object",
                    "properties": {
                        "ruleDesc": {"type": "string"},
                        "testCase": {"type": "string"},
                        "expectedResult": {"type": "string"}
                    }
                },
            },
            "required": [ "ruleDesc", "testCase", "expectedResult" ],
            "options" :{"temperature": 0}
        }
        try:
            client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
            completion = client.chat.completions.create(
                model=MODEL_GENERATE_MESSAGE,
                temperature=0,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "MessageInference", "schema": make_message_inference_schema()},
                },
                messages=messages,
            )
            rst = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
        except Exception as e:
            _last = ""
            try:
                _last = str((messages[-1] or {}).get("content", ""))[:300]
            except Exception:
                _last = ""
            _status = getattr(e, "status_code", None)
            _request_id = getattr(e, "request_id", None)
            _resp = getattr(e, "response", None)
            _headers = None
            _resp_text = ""
            try:
                if _resp is not None:
                    _headers = dict(getattr(_resp, "headers", {}) or {})
                    _status = _status or getattr(_resp, "status_code", None)
                    _resp_text = str(getattr(_resp, "text", "") or "")[:400]
            except Exception:
                pass
            _body = getattr(e, "body", None)
            if not _resp_text and _body is not None:
                try:
                    _resp_text = (json.dumps(_body, ensure_ascii=False) if not isinstance(_body, str) else _body)[:400]
                except Exception:
                    _resp_text = str(_body)[:400]
            logger.error(
                "[GenerateMessage] 测试报文LLM调用失败 stage=%s url=%s model=%s schema=%s messages=%s request_id=%s status=%s headers=%s resp=%s last=%s err=%s",
                "MessageInference",
                BASE_URL,
                MODEL_GENERATE_MESSAGE,
                "MessageInference",
                len(messages),
                _request_id,
                _status,
                _headers,
                _resp_text,
                _last,
                repr(e),
                exc_info=True,
            )
            raise
        if isinstance(rst, str):
            rst = re.sub(r"<think>.*?</think>", "", rst, flags=re.DOTALL).strip()
        if not rst:
            raise ValueError("LLM响应缺少content")
        logger.info("[GenerateMessage] 测试报文生成结果预览: %s", rst[:300])
        ll = json.loads(rst)

        for ii in ll:
            # TODO 长度检查使用true_json['fieldName']修改生成测试点
            # 格式类型检查
            ii = type_check(ii,value)
            # 结果组合
            js = cop_result(value['fieldName'], copy.deepcopy(true_json),ii)
            result_list.append(js)

    return result_list

#字符串镜像填充
def mirror_pad_string(s, n):
    s = str(s)
    k = len(s)
    if k >= n:
        return s[:n]
    else:
        mirror = s[::-1]
        while len(s) < n:
            s += mirror
        return s[:n]


def fun_sigle_length(ruleDesc ,testcase ,input_length):
    """长度检查调整"""
    input_length = int(input_length)
    if '小于{}'.format(input_length) in ruleDesc and len(testcase) >= int(input_length):
        testcase = testcase[:input_length -1]
    elif '等于{}'.format(input_length) in ruleDesc and len(testcase) != int(input_length):
        testcase = mirror_pad_string(testcase, input_length)
    elif '大于{}'.format(input_length) in ruleDesc and len(testcase) <= int(input_length):
        testcase = mirror_pad_string(testcase, input_length +1)
    elif re.search(r'长度为([0-9])$', ruleDesc):
        # ruleDesc = '长度为9'
        testcase = mirror_pad_string(testcase, int(re.search(r'长度为([0-9])$', ruleDesc).groups()[0]))

    return testcase



if __name__ == '__main__':
    example={
        "requestList": [
            {
              "fieldName": "userId",
              "fieldChn": "用户ID",
              "type": "String",
              "length": "20",
              "required": "true",
              "fieldDesc": "用户ID",
              "dataRule": "8位随机字母+数字",
              "pointRule": "长度校验, 字段关键校验, 是否必须校验",
              "example": "A1B2C3D4"
            }
        ]
    }

    res = generate_message(example["requestList"])
    print(res)


