"""
测试报文生成模块
负责生成具体的测试数据，包括正确数据和测试用例
"""

from dataclasses import field

import copy
import json
import math
import random
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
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

# ---- pointRule -> rule mapping (load from src/config/point_rule_mapping.json; fallback to builtin) ----
_RULE_MAPPING = []


def _load_rule_mapping() -> None:
    """Load mapping rules from src/config/point_rule_mapping.json; fallback to builtin list on failure."""
    global _RULE_MAPPING
    try:
        cfg_path = Path(__file__).resolve().parents[1] / "config" / "point_rule_mapping.json"
        with open(cfg_path, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
            _RULE_MAPPING = data.get("rules", []) or []
    except Exception:
        _RULE_MAPPING = [
            {"id": "empty", "display": "空值检查", "keywords": ["空值检查"], "count": 2},
            {"id": "required", "display": "必填检查", "keywords": ["必填检查"], "count": 2},
            {"id": "type", "display": "数据类型检查", "keywords": ["数据类型检查", "字段类型检查"], "count": 2},
            {"id": "format", "display": "数据格式检查", "keywords": ["数据格式检查", "格式检查"], "count": 2},
            {"id": "missing_field", "display": "字段缺失检查", "keywords": ["字段缺失检查"], "count": 2},
            {"id": "special_chars", "display": "特殊字符检查", "keywords": ["特殊字符检查"], "count": 2},
            {"id": "invalid_value", "display": "无效值检查", "keywords": ["无效值检查"], "count": 2},
            {"id": "enum", "display": "枚举值检查", "keywords": ["枚举值检查"], "count": 2},
            {"id": "range", "display": "数值边界检查", "keywords": ["数值边界检查"], "count": 6},
            {"id": "length", "display": "字符串长度检查", "keywords": ["字符串长度检查", "长度检查", "长度校验"], "count": 3},
        ]


_load_rule_mapping()


def _parse_point_rules(point_rule_text: str) -> List[str]:
    """Split pointRule text into rule parts, supporting comma/semicolon/whitespace."""
    txt = str(point_rule_text or "").strip()
    if not txt:
        return []
    parts = re.split(r"[,\uff0c;；\s]+", txt)
    return [p.strip() for p in parts if p and p.strip()]


def _match_rules(parts: List[str]) -> List[Dict[str, Any]]:
    """Match parts with mapping keywords and return list of matched rule meta."""
    matched = []
    for p in parts or []:
        for rule in _RULE_MAPPING:
            for kw in rule.get("keywords", []) or []:
                if kw and (kw in p):
                    matched.append(
                        {
                            "id": str(rule.get("id", "")),
                            "display": str(rule.get("display", kw)),
                            "count": int(rule.get("count", 0) or 0),
                        }
                    )
                    break
    # stable unique by id preserving order
    seen = set()
    out = []
    for r in matched:
        rid = r.get("id", "")
        if rid in seen:
            continue
        seen.add(rid)
        out.append(r)
    return out


def _dedupe_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """De-duplicate items by (expectedResult, testCase str) preserving order."""
    seen = set()
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        key = (str(it.get("expectedResult", "")), str(it.get("testCase", "")))
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def _normalize_llm_items(items) -> List[Dict[str, Any]]:
    """Normalize LLM result to [{ruleDesc,testCase,expectedResult}], filtering invalid items."""
    normalized = []
    if not isinstance(items, list):
        return normalized
    for it in items:
        if not isinstance(it, dict):
            continue
        rd = str(it.get("ruleDesc", "") or "")
        tc = it.get("testCase", "")
        er = str(it.get("expectedResult", "") or "")
        if (not rd and not er) or tc is None:
            continue
        normalized.append({"ruleDesc": rd, "testCase": tc, "expectedResult": er})
    return normalized


def _safe_int(v, default=None):
    try:
        return int(str(v).strip())
    except Exception:
        return default


def _is_required(value: Dict[str, Any]) -> bool:
    r = str(value.get("required", "")).strip().lower()
    return r in {"true", "1", "yes", "y", "是"}


def _is_numeric_type(value: Dict[str, Any]) -> bool:
    t = str(value.get("type", "")).strip().lower()
    return any(x in t for x in ["int", "double", "float", "decimal", "number"])


def _is_int_type(value: Dict[str, Any]) -> bool:
    t = str(value.get("type", "")).strip().lower()
    return "int" in t and "print" not in t


def _parse_numeric_range(rule: str):
    """Parse numeric range from dataRule like '1到100' or '1 到 100'."""
    rule = (rule or "").strip()
    if not rule:
        return None
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*到\s*(-?\d+(?:\.\d+)?)", rule)
    if not m:
        return None
    try:
        a = float(m.group(1))
        b = float(m.group(2))
    except Exception:
        return None
    return (a, b) if a <= b else (b, a)


def _build_rule_instruction(rule: Dict[str, Any], value: Dict[str, Any]) -> str:
    """Extra instruction appended to prompt to make output controllable."""
    rid = str(rule.get("id", ""))
    cnt = int(rule.get("count", 0) or 0)
    display = str(rule.get("display", ""))
    length_val = value.get("length", "")
    data_rule = value.get("dataRule", "")

    extra = f"仅针对规则“{display}”生成，严格返回{cnt}条。正确样例必须满足该规则；错误样例必须违反该规则。"
    if rid == "length" and str(length_val).strip():
        L = _safe_int(length_val)
        if L is not None and L > 0:
            extra += (
                f" 长度边界为{L}。请严格生成三个用例："
                f"长度等于{L}（边界值）、长度等于{L-1}（小于边界值）、长度等于{L+1}（大于边界值），"
                f"并在规则描述中分别体现“长度等于{L} / 长度小于{L} / 长度大于{L}”。"
            )
    if rid == "range" and str(data_rule).strip():
        extra += f" 数值边界可参考数据生成规则：{data_rule}。"
    if rid == "missing_field":
        extra += " 其中错误样例请将该字段从请求JSON中移除。"
    if rid == "empty":
        extra += " 至少包含空字符串与null。"
    return extra


def _random_alnum(n: int) -> str:
    chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return "".join(random.choice(chars) for _ in range(max(1, int(n or 1))))


def _programmatic_rule_items(rule: Dict[str, Any], value: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """Generate items for some rules without LLM; return None if not handled."""
    rid = str(rule.get("id", ""))
    cnt = int(rule.get("count", 0) or 0)
    cnt = max(cnt, 0)
    length_val = _safe_int(value.get("length", ""), None)

    # required / empty
    if rid in {"required", "empty"}:
        ok_val = _random_alnum(8)
        bad_val = ""  # empty string
        ok_er = "正确"
        bad_er = "错误"
        if rid == "required" and (not _is_required(value)):
            # not required -> empty is acceptable
            bad_er = "正确"
        items = [
            {"ruleDesc": f"{'必填检查' if rid=='required' else '空值检查'}，字段不为空", "testCase": ok_val, "expectedResult": ok_er},
            {"ruleDesc": f"{'必填检查' if rid=='required' else '空值检查'}，字段为空", "testCase": bad_val, "expectedResult": bad_er},
        ]
        return items[:cnt or len(items)]

    # missing field
    if rid == "missing_field":
        ok_val = _random_alnum(8)
        items = [
            {"ruleDesc": "字段缺失检查，字段存在", "testCase": ok_val, "expectedResult": "正确"},
            {"ruleDesc": "字段缺失检查，字段缺失", "testCase": "", "expectedResult": "错误"},
        ]
        return items[:cnt or len(items)]

    # type check
    if rid == "type":
        t = str(value.get("type", "")).strip().lower()
        if "bool" in t:
            items = [
                {"ruleDesc": "数据类型检查，字段为布尔类型", "testCase": True, "expectedResult": "正确"},
                {"ruleDesc": "数据类型检查，字段为字符串或数字", "testCase": "abc", "expectedResult": "错误"},
            ]
            return items[:cnt or len(items)]
        if _is_numeric_type(value):
            ok = 12 if _is_int_type(value) else 12.34
            items = [
                {"ruleDesc": "数据类型检查，字段为数值类型", "testCase": ok, "expectedResult": "正确"},
                {"ruleDesc": "数据类型检查，字段为字符串或布尔值", "testCase": "abc", "expectedResult": "错误"},
            ]
            return items[:cnt or len(items)]
        items = [
            {"ruleDesc": "数据类型检查，字段为String类型", "testCase": _random_alnum(8), "expectedResult": "正确"},
            {"ruleDesc": "数据类型检查，字段非String类型", "testCase": 12345, "expectedResult": "错误"},
        ]
        return items[:cnt or len(items)]

    # length
    if rid == "length" and length_val and length_val > 0:
        base = _random_alnum(4)
        items = [
            {"ruleDesc": f"长度检查，长度小于{length_val}", "testCase": mirror_pad_string(base, max(length_val - 1, 0)), "expectedResult": "正确"},
            {"ruleDesc": f"长度检查，长度等于{length_val}", "testCase": mirror_pad_string(base, length_val), "expectedResult": "正确"},
            {"ruleDesc": f"长度检查，长度大于{length_val}", "testCase": mirror_pad_string(base, length_val + 1), "expectedResult": "错误"},
        ]
        return items[:cnt or len(items)]

    # special chars
    if rid == "special_chars":
        ok_val = _random_alnum(8)
        bad_val = ok_val[:-1] + "@"
        items = [
            {"ruleDesc": "特殊字符检查，无特殊字符", "testCase": ok_val, "expectedResult": "正确"},
            {"ruleDesc": "特殊字符检查，有特殊字符", "testCase": bad_val, "expectedResult": "错误"},
        ]
        return items[:cnt or len(items)]

    # range (numeric bounds) using dataRule (e.g. 1到100)
    if rid == "range" and _is_numeric_type(value):
        rng = _parse_numeric_range(str(value.get("dataRule", "") or ""))
        if rng is None:
            return None
        low, high = rng
        items = []
        if _is_int_type(value):
            low_i, high_i = int(low), int(high)
            candidates = [low_i - 1, low_i, low_i + 1, high_i - 1, high_i, high_i + 1]
            for v in candidates:
                er = "正确" if (low_i <= v <= high_i) else "错误"
                items.append({"ruleDesc": "数值边界检查", "testCase": v, "expectedResult": er})
        else:
            # float-ish: use a small step based on decimals of low/high, fallback 0.01
            def _decimals(x: float) -> int:
                s = str(x)
                if "e" in s or "E" in s:
                    s = f"{x:.12f}".rstrip("0").rstrip(".")
                if "." in s:
                    return len(s.split(".")[1])
                return 0

            dec = max(_decimals(low), _decimals(high))
            step = 10 ** (-dec) if dec > 0 else 0.01
            candidates = [low - step, low, low + step, high - step, high, high + step]
            for v in candidates:
                er = "正确" if (low <= v <= high) else "错误"
                items.append({"ruleDesc": "数值边界检查", "testCase": v, "expectedResult": er})
        use_cnt = cnt if cnt > 0 else len(items)
        return items[:use_cnt]

    return None


def _call_llm_json(schema_name: str, schema_obj: Dict[str, Any], messages: List[Dict[str, Any]], temperature: float = 0):
    """Call LLM with json_schema response_format and parse JSON content to python object."""
    try:
        client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
        completion = client.chat.completions.create(
            model=MODEL_GENERATE_MESSAGE,
            temperature=temperature,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema_obj},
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
            schema_name,
            BASE_URL,
            MODEL_GENERATE_MESSAGE,
            schema_name,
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
    return json.loads(rst)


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
    
    final_json = ture_json if isinstance(ture_json, dict) else {}
    rule_desc = str(inference_json.get("ruleDesc", "") or "")
    exp = str(inference_json.get("expectedResult", "") or "")
    # 字段缺失检查的错误样例：移除此字段
    if ("字段缺失" in rule_desc) and (exp == "错误"):
        if fieldName in final_json:
            try:
                del final_json[fieldName]
            except Exception:
                pass
    else:
        final_json[fieldName] = inference_json.get("testCase", "")
    rst = {
        "fieldName" : fieldName,
        "pointValue": inference_json.get('testCase'),  # "SQ1234567",
        "pointResult": inference_json.get('expectedResult'),  # "正确",
        "pointJson": json.dumps(final_json,ensure_ascii=False),
        # "{\"requestID\": \"SQ1234567\", \"channelNo\": \"ABCDEFGHIGKLMNOPQRRQ\", \"operator\": \"E-12345678\", \"requestTimesamp\": \"20240501123005123321\", \"userID\": \"A1b2C3d4\", \"password\": \"9e107d9d372bb6826bd81d3542a4db6996bd4a2453d18db6286bb273d9d701e996bd4a2453d18db6286bb273d9d701e996bd\", \"mode\": \"OA\"}",
        "pointRule": inference_json.get('ruleDesc')  # "长度检查，字段长度为小于10"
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
    try:
        logger.info("[GenerateMessage] 耗时：%.3f 秒", t2 - t1)
    except Exception:
        pass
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

        line = [input_js.get(i, '') for i in
                 ['fieldChn','fieldName','type','length','required','fieldDesc','dataRule','pointRule']]
        data_in = '\t'.join(line[:-1])
        messages = message_true_messages + [{"role":"user","content":message_true_query.format(data_in)}]
        try:
            logger.info("[GenerateMessage] 正确值 messages=%s last=%s", len(messages), str((messages[-1] or {}).get("content", ""))[:200])
        except Exception:
            pass
        try:
            rst_js = _call_llm_json("MessageTrue", make_message_true_schema(), messages, temperature=0)
        except Exception:
            raise

        fieldLength = line[3]
        fieldtype = line[2]

        if fieldtype == 'String':
            # response[line[1]] = response[line[1]][:int(fieldLength)]
            try:
                result[rst_js['fieldName']] = str(rst_js['pointValue'])[:int(fieldLength)]
            except Exception:
                result[rst_js['fieldName']] = str(rst_js.get('pointValue', ''))

        elif fieldtype == 'int':
            # response[line[1]] = int(str(response[line[1]])[:int(fieldLength)])
            try:
                result[rst_js['fieldName']] = int(str(rst_js['pointValue'])[:int(fieldLength)])
            except Exception:
                result[rst_js['fieldName']] = str(rst_js.get('pointValue', ''))
        # result[rst_js['fieldName']] = rst_js['pointValue']

    return result

#类型检查和规则验证
def type_check(ii,value):
    # keep original type if possible; only coerce to string where needed
    if 'testCase' not in ii:
        ii['testCase'] = ''
    try:
        value['length'] = int(value.get('length', 0) or 0)
    except Exception:
        value['length'] = 0
    # 长度检查
    rule_desc = str(ii.get('ruleDesc', '') or '')
    if 'ruleDesc' in ii and ('长度检查' in rule_desc or '长度校验' in rule_desc or '字符串长度检查' in rule_desc):
        ii['testCase'] = fun_sigle_length(rule_desc, str(ii.get('testCase', '')), value['length'])

        # 长度检查：小于:正确
        if '小于' in rule_desc and "长度只能为" not in str(value.get('pointRule', '')):
            ii['expectedResult'] = "正确"
        # 长度只能为XX的验证：小于：错误
        if '小于' in rule_desc and "长度只能为{}".format(value['length']) in str(value.get('pointRule', '')):
            ii['expectedResult'] = "错误"
        if '大于' in rule_desc:
            ii['expectedResult'] = "错误"

    elif '枚举' not in str(value.get('dataRule', '')) and rule_desc:
        if value.get('length', 0):
            ii['testCase'] = mirror_pad_string(str(ii.get('testCase', '')), int(value['length']))

    # 其他规则的 expectedResult 简单纠偏（对齐“规则即期望”）
    if '空值检查' in rule_desc or '必填检查' in rule_desc:
        ii['expectedResult'] = "错误" if str(ii.get('testCase', '')).strip().lower() in {"", "null"} else "正确"
    if '字段缺失' in rule_desc:
        ii['expectedResult'] = "错误" if ("缺失" in rule_desc) else ("正确" if "存在" in rule_desc else ii.get('expectedResult', ''))
    if '特殊字符检查' in rule_desc:
        tc = str(ii.get('testCase', ''))
        ii['expectedResult'] = "错误" if re.search(r"[^0-9a-zA-Z]", tc) else "正确"
    if '数据类型检查' in rule_desc or '字段类型检查' in rule_desc:
        # keep LLM's expectedResult if present, otherwise infer
        if not str(ii.get('expectedResult', '')).strip():
            ii['expectedResult'] = "正确" if ("非" not in rule_desc) else "错误"
    else:
        if value.get('length', 0):
            ii['testCase'] = str(ii.get('testCase', ''))[:int(value['length'])]

    return ii

#批量生成测试用例
async def fun_batch_inference(input_list ,true_json):
    result_list = []
    for value in input_list:
        data_in = '\t'.join([str(value.get(i, "")) for i in
                             ['fieldChn', 'fieldName', 'type', 'length', 'required', 'fieldDesc', 'dataRule', 'pointRule']])

        parts = _parse_point_rules(value.get("pointRule", ""))
        matched_rules = _match_rules(parts)
        ll = []

        if matched_rules:
            for rule in matched_rules:
                rid = str(rule.get("id", ""))
                cnt = int(rule.get("count", 0) or 0)
                if cnt <= 0:
                    continue

                # try programmatic generation first (same params only)
                prog = _programmatic_rule_items(rule, value)
                if prog is not None:
                    ll.extend(prog[:cnt])
                    continue

                # fallback to LLM for this rule
                extra_instr = _build_rule_instruction(rule, value)
                content = message_inference_query.format(data_in) + "\n" + extra_instr
                messages = message_inference_messages + [{"role": "user", "content": content}]
                try:
                    obj = _call_llm_json("MessageInference", make_message_inference_schema(), messages, temperature=0.3)
                    arr = _normalize_llm_items(obj)
                    arr = _dedupe_items(arr)[:cnt]
                    ll.extend(arr)
                except Exception:
                    raise
        else:
            # no matched rules -> one-shot generation
            messages = message_inference_messages + [{"role": "user", "content": message_inference_query.format(data_in)}]
            obj = _call_llm_json("MessageInference", make_message_inference_schema(), messages, temperature=0)
            ll = _normalize_llm_items(obj)

        ll = _dedupe_items(ll)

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


