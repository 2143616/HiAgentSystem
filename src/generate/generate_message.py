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
import os
import random
import inspect
from pathlib import Path

from openai import OpenAI

from src.prompts.message_config import message_true_messages, message_true_query
from src.prompts.message_config import message_inference_messages, message_inference_query
from src.prompts.message_config import make_message_true_schema, make_message_inference_schema
from src.log_set import LogManager
from src.generate.utils.config_loader import get_LLM_config

logger = LogManager.get_logger("GenerateMessage")

llm_config = get_LLM_config()
# 获取配置文件中的 API_KEY, model_name, url
API_KEY, MODEL_GENERATE_MESSAGE = llm_config.get('api_key', ''), llm_config.get('model_name', '')
URL_MESSAGE = llm_config.get('url', '') + '/chat/completions'
BASE_URL = llm_config.get('url', '')

# header = {'Content-Type': 'application/json'}
header = {
    'Content-Type': 'application/json',
    'Authorization': f'Bearer {API_KEY}',
}
# 扩展字段：支持 enumValue（逗号分隔的枚举值）
fieldlist = ['fieldChn', 'fieldName', 'type', 'length', 'required', 'fieldDesc', 'dataRule', 'pointRule', 'enumValue']

def _call_llm_json(schema_name: str, schema_obj: dict, messages: list, temperature: float = 0.0, max_tokens=None):
    caller_name = "unknown"
    try:
        # 当前函数上一层通常是实际触发模型调用的业务函数
        caller_name = inspect.stack()[1].function
    except Exception:
        pass

    logger.info(
        "[GenerateMessage] 调用模型中: caller=%s schema=%s model=%s",
        caller_name,
        schema_name,
        MODEL_GENERATE_MESSAGE,
    )

    request_body = {
        "model": MODEL_GENERATE_MESSAGE,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": schema_name, "schema": schema_obj},
        },
        "messages": messages,
        "stream": False,
    }
    logger.info("[GenerateMessage] 模型请求body: %s", json.dumps(request_body, ensure_ascii=False))

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    try:
        completion = client.chat.completions.create(
            model=request_body["model"],
            temperature=request_body["temperature"],
            max_tokens=request_body["max_tokens"],
            response_format=request_body["response_format"],
            messages=request_body["messages"],
            stream=request_body["stream"],
        )
    except Exception as e:
        status_code = getattr(e, "status_code", None)
        response_text = ""
        try:
            resp = getattr(e, "response", None)
            if resp is not None:
                response_text = str(getattr(resp, "text", "") or "")
        except Exception:
            response_text = ""
        if len(response_text) > 500:
            response_text = response_text[:500] + "...(truncated)"
        logger.error(
            "[GenerateMessage] 模型调用失败: caller=%s schema=%s model=%s status_code=%s error_type=%s error=%s response=%s",
            caller_name,
            schema_name,
            MODEL_GENERATE_MESSAGE,
            str(status_code),
            e.__class__.__name__,
            str(e),
            response_text,
        )
        raise
    rst = completion.choices[0].message.content
    if isinstance(rst, str):
        rst = re.sub(r"<think>.*?</think>", "", rst, flags=re.DOTALL).strip()
    return json.loads(rst)

# 规则映射加载（来自 src/config/point_rule_mapping.json，缺失则使用内置兜底）
_RULE_MAPPING = []
def _load_rule_mapping():
    global _RULE_MAPPING
    try:
        # 优先从仓库根目录加载：<repo>/src/config/point_rule_mapping.json
        repo_root = Path(__file__).resolve().parents[2]
        cfg_path = repo_root / 'src' / 'config' / 'point_rule_mapping.json'
        with open(cfg_path, 'r', encoding='utf-8') as f:
            data = json.load(f) or {}
            _RULE_MAPPING = data.get('rules', []) or []
    except Exception:
        # 兜底：内置常见规则与关键字
        _RULE_MAPPING = [
            {"id":"empty","display":"空值检查","keywords":["空值检查"],"count":2},
            {"id":"required","display":"必填检查","keywords":["必填检查"],"count":2},
            {"id":"type","display":"数据类型检查","keywords":["数据类型检查","字段类型检查"],"count":2},
            {"id":"format","display":"数据格式检查","keywords":["数据格式检查","格式检查"],"count":2},
            {"id":"missing_field","display":"字段缺失检查","keywords":["字段缺失检查"],"count":2},
            {"id":"special_chars","display":"特殊字符检查","keywords":["特殊字符检查"],"count":2},
            {"id":"invalid_value","display":"无效值检查","keywords":["无效值检查"],"count":2},
            {"id":"enum","display":"枚举值检查","keywords":["枚举值检查"],"count":2},
            {"id":"range","display":"数值边界检查","keywords":["数值边界检查"],"count":6},
            {"id":"length","display":"字符串长度检查","keywords":["字符串长度检查","长度检查","长度校验"],"count":3},
        ]
_load_rule_mapping()

def _parse_point_rules(point_rule_text: str):
    """解析 pointRule 文本为分项列表，支持中/英文逗号、分号与空白分隔。"""
    txt = str(point_rule_text or '').strip()
    if not txt:
        return []
    parts = re.split(r'[,\uff0c;；\s]+', txt)
    return [p.strip() for p in parts if p and p.strip()]

def _match_rules(parts):
    """将分项列表与规则映射关键字匹配，返回命中的规则元数据列表。"""
    matched = []
    for p in parts or []:
        for rule in _RULE_MAPPING:
            for kw in rule.get('keywords', []) or []:
                if kw and (kw in p):
                    matched.append({
                        "id": rule.get("id", ""),
                        "display": rule.get("display", kw),
                        "count": int(rule.get("count", 0) or 0)
                    })
                    break
    return matched

def _build_rule_instruction(rule, value):
    """根据命中规则与字段属性拼装额外提示，提升返回结果的可控性。"""
    rid = str(rule.get("id", ""))
    cnt = int(rule.get("count", 0) or 0)
    display = str(rule.get("display", ""))
    length_val = value.get('length', '')
    data_rule = value.get('dataRule', '')
    enum_val = value.get('enumValue', '')

    extra = f"仅针对规则“{display}”生成，严格返回{cnt}条。正确样例必须满足该规则；错误样例必须违反该规则。"
    if rid == 'enum':
        if str(enum_val).strip():
            extra += f" 若提供枚举值({enum_val})，需包含1条“枚举外”和1条“枚举内”。"
    if rid == 'length' and str(length_val).strip():
        try:
            L = int(length_val)
            extra += (
                f" 长度边界为{L}。请严格生成三个用例："
                f"长度等于{L}（边界值）、长度等于{L-1}（小于边界值）、长度等于{L+1}（大于边界值），"
                f"并在规则描述中分别体现“长度等于{L} / 长度小于{L} / 长度大于{L}”。"
            )
        except Exception:
            extra += (
                f" 长度边界为{length_val}。请严格生成三个用例："
                "边界值、边界值减一、边界值加一，并在规则描述中分别体现“等于 / 小于 / 大于”边界。"
            )
    if rid == 'format' and str(data_rule).strip():
        extra += f" 数据格式要求：{data_rule}。"
    if rid == 'missing_field':
        extra += " 其中错误样例请将该字段从请求JSON中移除。"
    if rid == 'empty':
        extra += " 至少包含空字符串与null。"
    return extra

def _normalize_llm_items(items):
    """将 LLM 返回结果规范化为 [{ruleDesc,testCase,expectedResult}]，并过滤异常项。"""
    normalized = []
    if not isinstance(items, list):
        return normalized
    for it in items:
        if not isinstance(it, dict):
            continue
        rd = str(it.get('ruleDesc', '') or '')
        tc = it.get('testCase', '')
        er = str(it.get('expectedResult', '') or '')
        s = str(tc)
        if (rd == '' and er == '') or (tc is None):
            continue
        if '$$$RECURSION_LIMIT_EXCEEDED$$$' in s:
            continue
        normalized.append({'ruleDesc': rd, 'testCase': tc, 'expectedResult': er})
    return normalized

def _dedupe_items(items):
    """按 (expectedResult, str(testCase)) 去重，保留顺序。"""
    seen = set()
    out = []
    for it in items or []:
        key = (str(it.get('expectedResult', '')), str(it.get('testCase', '')))
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out

def _parse_enum_list(enum_raw: str):
    enum_raw = enum_raw or ''
    return [e.strip() for e in str(enum_raw).split(',') if e and str(e).strip()]

def _parse_enum_numeric_range(enum_list, as_int: bool):
    nums = []
    for e in enum_list or []:
        try:
            v = float(str(e).strip())
        except Exception:
            continue
        nums.append(int(v) if as_int else float(v))
    if not nums:
        return None
    lo = min(nums)
    hi = max(nums)
    return (float(lo), float(hi)) if float(lo) <= float(hi) else (float(hi), float(lo))

def _ensure_type_rule_items(rule, value, cur_items):
    """确保‘数据类型检查’结果为两条，根据字段类型生成示例。"""
    target = int(rule.get('count', 2) or 2)
    field_type = str(value.get('type', '')).lower()
    data_rule = str(value.get('dataRule', '') or '')
    is_number = 'number' in field_type
    is_int_like = ('int' in field_type) or (is_number and ('整数' in data_rule))

    # 整数类型：正确=整数，错误=字符串或布尔值
    if is_int_like:
        if target <= 0:
            return []
        enum_list = _parse_enum_list(value.get('enumValue', ''))
        try:
            if enum_list:
                correct_val = int(enum_list[0])
            else:
                correct_val = random.randint(0, 100)
        except Exception:
            correct_val = random.randint(0, 100)
        result = [
            {'ruleDesc': '数据类型检查，字段为整数类型', 'testCase': correct_val, 'expectedResult': '正确'}
        ]
        if target > 1:
            result.append({'ruleDesc': '数据类型检查，字段为字符串或布尔值', 'testCase': 'abc', 'expectedResult': '错误'})
        return result[:target]

    # 小数类型：正确=小数，错误=字符串或布尔值
    if ('double' in field_type) or ('float' in field_type) or ('decimal' in field_type) or is_number:
        if target <= 0:
            return []
        enum_list = _parse_enum_list(value.get('enumValue', ''))
        try:
            if enum_list:
                correct_val = float(enum_list[0])
            else:
                correct_val = round(random.uniform(0, 100), 2)
        except Exception:
            correct_val = round(random.uniform(0, 100), 2)
        result = [
            {'ruleDesc': '数据类型检查，字段为小数类型', 'testCase': correct_val, 'expectedResult': '正确'}
        ]
        if target > 1:
            result.append({'ruleDesc': '数据类型检查，字段为字符串或布尔值', 'testCase': 'abc', 'expectedResult': '错误'})
        return result[:target]

    # 布尔类型：正确=布尔，错误=字符串或数字
    if ('bool' in field_type):
        if target <= 0:
            return []
        correct_val = random.choice([True, False])
        result = [
            {'ruleDesc': '数据类型检查，字段为布尔类型', 'testCase': correct_val, 'expectedResult': '正确'}
        ]
        if target > 1:
            result.append({'ruleDesc': '数据类型检查，字段为字符串或数字', 'testCase': 'abc', 'expectedResult': '错误'})
        return result[:target]

    # 其他类型：沿用字符串逻辑，正确=String，错误=非String
    result = []
    # 先收集已存在项，并做一次纠偏
    for it in cur_items or []:
        rd = str(it.get('ruleDesc', '') or '')
        er = str(it.get('expectedResult', '') or '')
        tc = it.get('testCase', '')
        if '非String' in rd or '非 String' in rd:
            er = '错误'
        elif 'String' in rd:
            er = '正确'
        result.append({'ruleDesc': rd, 'testCase': tc, 'expectedResult': er})
    result = _dedupe_items(result)
    # 程序化补齐
    enum_list = _parse_enum_list(value.get('enumValue', ''))
    if len(result) < target:
        if enum_list:
            correct_val = enum_list[0]
        else:
            chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
            correct_val = ''.join(random.choice(chars) for _ in range(8))
        result.append({'ruleDesc': '数据类型检查，字段为String类型', 'testCase': correct_val, 'expectedResult': '正确'})
    if len(result) < target:
        result.append({'ruleDesc': '数据类型检查，字段非String类型', 'testCase': 12345, 'expectedResult': '错误'})
    return result[:target]

def _ensure_missing_field_items(rule, value, cur_items):
    """确保‘字段缺失检查’结果为两条：正确=字段存在，错误=字段缺失。"""
    target = int(rule.get('count', 2) or 2)
    enum_list = _parse_enum_list(value.get('enumValue', ''))
    exist_val = random.choice(enum_list) if enum_list else _sample_valid_non_empty_value(value)
    items = [
        {'ruleDesc': '字段缺失检查，字段存在', 'testCase': exist_val, 'expectedResult': '正确'},
        {'ruleDesc': '字段缺失检查，字段缺失', 'testCase': '', 'expectedResult': '错误'},
    ]
    return items[:target]


def _ensure_required_rule_items(rule, value):
    """确保‘必填检查’结果为两条：错误=空/Null，正确=非空且在规则/区间/枚举内。"""
    target = int(rule.get('count', 2) or 2)
    ft = str(value.get('type', '') or '').lower()
    data_rule = str(value.get('dataRule', '') or '')
    enum_list = _parse_enum_list(value.get('enumValue', ''))

    # 错误样例：空/Null（用 "null" 让最终 JSON 为 null）
    bad_val = 'null' if ft not in ['string'] else ''

    # 正确样例：优先枚举，其次取值区间/规则，否则给一个非空值
    ok_val = None
    if enum_list:
        pick = random.choice(enum_list)
        if ('int' in ft) or (('number' in ft) and ('整数' in data_rule)):
            try:
                ok_val = int(float(pick))
            except Exception:
                ok_val = 1
        elif any(k in ft for k in ['double', 'float', 'decimal', 'number']):
            try:
                ok_val = float(pick)
            except Exception:
                ok_val = 1.23
        elif 'bool' in ft:
            v = str(pick).strip().lower()
            ok_val = True if v in ['true', '1', 'yes', 'y', '是'] else False
        else:
            ok_val = pick
    else:
        ok_val = _sample_valid_non_empty_value(value)

    items = [
        {'ruleDesc': '必填检查，字段为空或Null', 'testCase': bad_val, 'expectedResult': '错误'},
        {'ruleDesc': '必填检查，字段不为空且值合法', 'testCase': ok_val, 'expectedResult': '正确'},
    ]
    return items[:target]


def _ensure_idcard_format_items(value: dict):
    """
    身份证格式检查（规则化）：
    - 正例：使用现有规则生成一个合法身份证号
    - 负例：在“少一位(17位)”与“随机将数字替换为>=2位字母(且不在末位)”之间二选一
    """
    ok_val = _generate_id_card_number()

    # 负例1：少一位
    bad_short = ok_val[:-1]

    # 负例2：基于正例做扰动（确保总字母数>=2，且字母不在末位 -> 一定不满足 \d{17}[\dXx]）
    chars = list(ok_val)
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx_pool = list(range(0, 17))  # 只改前17位
    random.shuffle(idx_pool)
    cur_letters = sum(1 for c in chars if c.isalpha())
    need = max(0, 2 - cur_letters)
    if need == 0:
        need = 1
    used = 0
    for idx in idx_pool:
        if used >= need:
            break
        if chars[idx].isdigit():
            chars[idx] = random.choice(alpha)
            used += 1
    # 兜底补齐到>=2个字母
    if sum(1 for c in chars if c.isalpha()) < 2:
        for idx in idx_pool:
            if chars[idx].isdigit():
                chars[idx] = random.choice(alpha)
                if sum(1 for c in chars if c.isalpha()) >= 2:
                    break
    bad_mut = ''.join(chars)

    bad_val = random.choice([bad_short, bad_mut])

    return [
        {'ruleDesc': '数据格式检查，满足身份证号格式', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': '数据格式检查，不满足身份证号格式', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_phone_format_items(value: dict):
    """
    手机号格式检查（规则化）：
    - 正例：使用现有规则生成一个合法手机号
    - 负例：在“少一位(10位)”与“随机替换至少1位为字母(仍11位)”之间二选一
    """
    ok_val = _generate_phone_number()

    # 负例1：少一位
    bad_short = ok_val[:-1]

    # 负例2：替换至少一位为字母（保持11位长度，但一定不匹配手机号正则）
    chars = list(ok_val)
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    for idx in idx_pool:
        if chars[idx].isdigit():
            chars[idx] = random.choice(alpha)
            break
    bad_mut = ''.join(chars)

    bad_val = random.choice([bad_short, bad_mut])

    return [
        {'ruleDesc': '数据格式检查，满足手机号格式', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': '数据格式检查，不满足手机号格式', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_region_code_format_items(value: dict):
    """
    地区代码格式检查（规则化）：
    - 正例：使用现有规则生成一个合法地区代码（长度优先取 length；仅支持 2/4/6，不符合则默认6）
    - 负例：在“少一位”与“随机替换至少1位为字母(仍同长度)”之间二选一
    """
    try:
        L = int(str((value or {}).get('length', '') or '').strip() or 0)
    except Exception:
        L = 0
    if L not in (2, 4, 6):
        L = 6

    ok_val = _generate_region_code(L)

    # 负例1：少一位
    bad_short = ok_val[:-1] if len(ok_val) > 0 else ""

    # 负例2：替换至少一位为字母（保持长度，但一定不匹配地区代码数字规则）
    chars = list(ok_val)
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    for idx in idx_pool:
        if chars[idx].isdigit():
            chars[idx] = random.choice(alpha)
            break
    bad_mut = ''.join(chars) if chars else "A"

    bad_val = random.choice([bad_short, bad_mut])

    return [
        {'ruleDesc': f'数据格式检查，满足地区代码格式(长度{L})', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': f'数据格式检查，不满足地区代码格式(长度{L})', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_email_format_items(value: dict):
    """
    邮箱格式检查（规则化）：
    - 正例：使用现有规则生成一个合法邮箱（长度优先取 length；不合法则默认20）
    - 负例：在“去掉@符号”与“少至少一位”之间二选一
    """
    try:
        L = int(str((value or {}).get('length', '') or '').strip() or 0)
    except Exception:
        L = 0
    if L <= 0:
        L = 20

    ok_val = _generate_email(L)

    # 负例1：去掉 @
    bad_no_at = str(ok_val).replace('@', '')
    if bad_no_at == str(ok_val):
        bad_no_at = str(ok_val) + "x"  # 极小概率没@，则加扰动确保不满足

    # 负例2：少至少一位（确保最终一定不满足邮箱格式）
    s_ok = str(ok_val or "")
    bad_short = s_ok[:-1] if len(s_ok) > 0 else ""
    # 可能截一位仍是合法邮箱（如 .com -> .co），因此继续截到不合法为止
    while bad_short and _satisfy_format_by_field("邮箱", bad_short):
        bad_short = bad_short[:-1]
    if not bad_short:
        bad_short = "not_an_email"

    bad_val = random.choice([bad_no_at, bad_short])

    return [
        {'ruleDesc': f'数据格式检查，满足邮箱格式(长度{L})', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': f'数据格式检查，不满足邮箱格式(长度{L})', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_yyyymmdd_format_items(value: dict):
    """
    YYYYMMDD 格式检查（规则化）：
    - 正例：使用现有规则生成一个合法日期字符串（8位）
    - 负例：在“少至少一位”与“随机替换至少1位为字母(仍8位)”之间二选一
    """
    ok_val = _generate_yyyymmdd()

    # 负例1：少至少一位
    bad_short = str(ok_val)[:-1] if len(str(ok_val)) > 0 else ""

    # 负例2：替换至少一位为字母（仍8位且一定不匹配 \d{8}）
    chars = list(str(ok_val))
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    for idx in idx_pool:
        if chars[idx].isdigit():
            chars[idx] = random.choice(alpha)
            break
    bad_mut = ''.join(chars) if chars else "A"

    bad_val = random.choice([bad_short, bad_mut])

    return [
        {'ruleDesc': '数据格式检查，满足YYYYMMDD格式', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': '数据格式检查，不满足YYYYMMDD格式', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_uscc_format_items(value: dict):
    """
    统一社会信用代码格式检查（规则化）：
    - 正例：使用现有规则生成一个合法 USCC（18位，大写字母数字）
    - 负例：在“少一位”与“随机替换至少1位为非法字符”之间二选一
    """
    ok_val = _generate_uscc()
    s_ok = str(ok_val or "")
    bad_short = s_ok[:-1] if len(s_ok) > 0 else ""

    chars = list(s_ok) if s_ok else list("9" * 18)
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    # 用非法字符确保不满足 [0-9A-Z]{18}
    for idx in idx_pool:
        chars[idx] = "-"
        break
    bad_mut = "".join(chars)

    bad_val = random.choice([bad_short, bad_mut])
    return [
        {'ruleDesc': '数据格式检查，满足统一社会信用代码格式', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': '数据格式检查，不满足统一社会信用代码格式', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_plate_format_items(value: dict):
    """
    车牌号格式检查（规则化）：
    - 正例：使用现有规则生成一个合法车牌号（简化正则：中文+大写字母+[A-Z0-9]{5}）
    - 负例：在“少一位”与“随机替换至少1位为非法字符/小写字母”之间二选一
    """
    ok_val = _generate_plate_number()
    s_ok = str(ok_val or "")
    bad_short = s_ok[:-1] if len(s_ok) > 0 else ""

    chars = list(s_ok) if s_ok else list("京A12345")
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    # 用小写字母或非法字符破坏正则
    for idx in idx_pool:
        if idx == 0:
            # 首位应为中文，用 'A' 破坏
            chars[idx] = "A"
        elif idx == 1:
            # 第二位应为大写字母，用 '1' 破坏
            chars[idx] = "1"
        else:
            chars[idx] = "-"
        break
    bad_mut = "".join(chars)

    bad_val = random.choice([bad_short, bad_mut])
    return [
        {'ruleDesc': '数据格式检查，满足车牌号格式', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': '数据格式检查，不满足车牌号格式', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_verification_code_format_items(value: dict):
    """
    验证码格式检查（规则化）：
    - 正例：按 length 生成 n 位纯数字（默认6）
    - 负例：在“少一位”与“随机替换至少1位为字母”之间二选一
    """
    try:
        n = int(str((value or {}).get('length', '') or '').strip() or 0)
    except Exception:
        n = 0
    if n <= 0:
        n = 6
    ok_val = _generate_digits(n)

    bad_short = ok_val[:-1] if len(ok_val) > 0 else ""
    chars = list(ok_val) if ok_val else list("0" * n)
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    for idx in idx_pool:
        chars[idx] = random.choice(alpha)
        break
    bad_mut = "".join(chars)

    bad_val = random.choice([bad_short, bad_mut])
    return [
        {'ruleDesc': f'数据格式检查，满足验证码格式(长度{n})', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': f'数据格式检查，不满足验证码格式(长度{n})', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_cvv_format_items(value: dict):
    """
    安全码/CVV/CVC 格式检查（规则化）：
    - 正例：按 length 生成 n 位纯数字（仅支持3/4，默认3）
    - 负例：在“少一位”与“随机替换至少1位为字母”之间二选一
    """
    try:
        n = int(str((value or {}).get('length', '') or '').strip() or 0)
    except Exception:
        n = 0
    if n not in (3, 4):
        n = 3
    ok_val = _generate_digits(n)

    bad_short = ok_val[:-1] if len(ok_val) > 0 else ""
    chars = list(ok_val) if ok_val else list("0" * n)
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    for idx in idx_pool:
        chars[idx] = random.choice(alpha)
        break
    bad_mut = "".join(chars)

    bad_val = random.choice([bad_short, bad_mut])
    return [
        {'ruleDesc': f'数据格式检查，满足安全码格式(长度{n})', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': f'数据格式检查，不满足安全码格式(长度{n})', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_paypwd_format_items(value: dict):
    """
    支付/交易/付款密码 格式检查（规则化）：
    - 正例：6位纯数字
    - 负例：在“少一位(5位)”与“随机替换至少1位为字母”之间二选一
    """
    ok_val = _generate_digits(6)

    bad_short = ok_val[:-1]
    chars = list(ok_val)
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx_pool = list(range(0, len(chars)))
    random.shuffle(idx_pool)
    for idx in idx_pool:
        chars[idx] = random.choice(alpha)
        break
    bad_mut = "".join(chars)

    bad_val = random.choice([bad_short, bad_mut])
    return [
        {'ruleDesc': '数据格式检查，满足密码格式(6位数字)', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': '数据格式检查，不满足密码格式(6位数字)', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_n_digits_format_items(value: dict, n: int):
    """
    N位数字 格式检查（规则化）：
    - 正例：n 位纯数字（n>1）
    - 负例：在“少一位(n-1)”与“掺入字母(仍n位)”之间二选一
    """
    n = int(n)
    if n <= 1:
        raise ValueError("N位数字规则要求 N>1")
    ok_val = _generate_digits(n)
    bad_short = ok_val[:-1]
    chars = list(ok_val)
    alpha = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    idx = random.randint(0, len(chars) - 1)
    chars[idx] = random.choice(alpha)
    bad_mut = "".join(chars)
    bad_val = random.choice([bad_short, bad_mut])
    return [
        {'ruleDesc': f'数据格式检查，满足{n}位数字格式', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': f'数据格式检查，不满足{n}位数字格式', 'testCase': bad_val, 'expectedResult': '错误'},
    ]


def _ensure_numeric_compare_format_items(value: dict, comp: dict):
    """
    数值比较/区间 格式检查（规则化）：
    - 正例：满足比较/区间
    - 负例：刚好违背比较/区间
    """
    field_type = str((value or {}).get('type', '') or '').lower()
    data_rule = str((value or {}).get('dataRule', '') or '')
    is_int_like = ('int' in field_type) or (('number' in field_type) and ('整数' in data_rule))
    op = (comp or {}).get("op")
    a = comp.get("a")
    b = comp.get("b")

    def _to_num(x):
        return int(x) if is_int_like else float(x)

    def _step():
        return 1 if is_int_like else 0.1

    a0 = float(a)
    b0 = float(b) if b is not None else None
    st = _step()

    if op == "between" and b0 is not None:
        lo = min(a0, b0)
        hi = max(a0, b0)
        ok = (lo + hi) / 2.0
        bad = hi + st
    elif op == ">":
        ok = a0 + st
        bad = a0
    elif op == ">=":
        ok = a0
        bad = a0 - st
    elif op == "<":
        ok = a0 - st
        bad = a0
    elif op == "<=":
        ok = a0
        bad = a0 + st
    elif op == "==":
        ok = a0
        bad = a0 + st
    else:
        # 兜底：给一对显然不同的数
        ok = 1.0
        bad = 2.0

    ok_val = _to_num(ok)
    bad_val = _to_num(bad)
    return [
        {'ruleDesc': f'数据格式检查，满足数值规则({data_rule})', 'testCase': ok_val, 'expectedResult': '正确'},
        {'ruleDesc': f'数据格式检查，不满足数值规则({data_rule})', 'testCase': bad_val, 'expectedResult': '错误'},
    ]

def _gen_invalid_value_not_in_enum(enum_list, field_type: str):
    if not enum_list:
        return None
    ft = (field_type or '').lower()
    first = enum_list[0]
    if ('int' in ft):
        try:
            base = int(first)
        except Exception:
            base = 1
        cand = base + 1
        if str(cand) in set(enum_list):
            cand = base - 1
        if str(cand) in set(enum_list):
            cand = base + 999
        return cand
    if ('double' in ft) or ('float' in ft) or ('decimal' in ft):
        try:
            base = float(first)
        except Exception:
            base = 1.23
        cand = base + 0.01
        if str(cand) in set(enum_list):
            cand = base - 0.01
        if str(cand) in set(enum_list):
            cand = base + 9.99
        return cand
    if ('bool' in ft):
        cand = True
        if str(cand) in set(enum_list):
            cand = False
        return cand
    cand = f"{first}_X"
    if cand in set(enum_list):
        cand = f"{first}OUT"
    return cand

def _gen_invalid_value_by_rule(value: dict):
    data_rule = str(value.get('dataRule', '') or '').strip()
    field_name = str(value.get('fieldName', '') or '')
    if not data_rule:
        return None
    # 特殊格式字段：生成一个明显不合法的字符串
    if _is_special_format_field(field_name, data_rule):
        hint = f"{field_name} {data_rule}"
        candidates = [
            'abc', '123', '12345678901', 'not_an_email', 'A123', '000000'
        ]
        for c in candidates:
            if not _satisfy_format_by_field(hint, c):
                return c
        return 'abc'
    # 数值区间：生成区间外
    rng = _parse_numeric_range(data_rule)
    if rng is not None:
        low, high = rng
        try:
            if float(low) == float(high):
                return high + 1
            return high + 1
        except Exception:
            return str(high) + '1'
    # 常见 8 位随机字母+数字：生成不满足（全字母）
    if ('8位' in data_rule and ('字母' in data_rule and '数字' in data_rule)) or ('8位随机字母+数字' in data_rule):
        return 'ABCDEFGH'
    # 其他规则：给一个简单非法占位
    return 'invalid'

def _ensure_invalid_value_extras(value: dict, items: list):
    out = list(items or [])
    required_flag = str(value.get('required', '')).strip().lower() in ['true', '1', 'yes', 'y', '是']
    data_rule = str(value.get('dataRule', '') or '').strip()
    enum_list = _parse_enum_list(value.get('enumValue', ''))
    field_type = str(value.get('type', '') or '')

    if required_flag:
        out.append({"ruleDesc": "无效值检查-空值", "testCase": "", "expectedResult": "错误"})
    if data_rule:
        bad_rule_val = _gen_invalid_value_by_rule(value)
        if bad_rule_val is not None:
            out.append({"ruleDesc": "无效值检查-不满足数据规则", "testCase": bad_rule_val, "expectedResult": "错误"})
    if enum_list:
        bad_enum_val = _gen_invalid_value_not_in_enum(enum_list, field_type)
        if bad_enum_val is not None:
            out.append({"ruleDesc": "无效值检查-不满足枚举值", "testCase": bad_enum_val, "expectedResult": "错误"})
    return _dedupe_items(out)

def _ensure_empty_rule_items(rule, value, cur_items):
    """确保‘空值检查’至少返回 target 条：包含1条正确(非空)与1条错误(空)。"""
    target = int(rule.get('count', 2) or 2)
    if target <= 0:
        return []

    out = []
    for it in cur_items or []:
        if not isinstance(it, dict):
            continue
        rd = str(it.get('ruleDesc', '') or '')
        tc = it.get('testCase', '')
        er = '错误' if _is_empty_value(tc) else '正确'
        out.append({'ruleDesc': rd, 'testCase': tc, 'expectedResult': er})
    out = _dedupe_items(out)

    has_ok = any(str(x.get('expectedResult')) == '正确' for x in out)
    has_bad = any(str(x.get('expectedResult')) == '错误' for x in out)

    if not has_ok:
        enum_list = _parse_enum_list(value.get('enumValue', ''))
        ok_val = random.choice(enum_list) if enum_list else _sample_valid_non_empty_value(value)
        out.append({'ruleDesc': '空值检查，字段非空', 'testCase': ok_val, 'expectedResult': '正确'})
    if not has_bad:
        out.append({'ruleDesc': '空值检查，字段为空字符串', 'testCase': '', 'expectedResult': '错误'})

    out = _dedupe_items(out)
    return out[:target]

def _satisfy_length(s: str, length_val: str) -> bool:
    try:
        length_int = int(length_val)
        if length_int <= 0:
            return True
        return len(str(s)) <= length_int
    except Exception:
        return True


def _parse_decimal_scale(rule: str):
    text = str(rule or '')
    m = re.search(r'小数点后(\d+)位', text)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    m = re.search(r'小数点后([一二三四五六七八九十两]+)位', text)
    if m:
        cn = m.group(1)
        mapping = {
            '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
            '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
            '两': 2,
        }
        return mapping.get(cn)
    m = re.search(r'保留(\d+)位', text)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    m = re.search(r'保留([一二三四五六七八九十两]+)位', text)
    if m:
        cn = m.group(1)
        mapping = {
            '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
            '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
            '两': 2,
        }
        return mapping.get(cn)
    return None


def _format_decimal_scale_label(n: int, rule: str) -> str:
    if n < 0:
        n = 0
    txt = str(rule or '')
    use_cn = bool(
        re.search(r'小数点后([一二三四五六七八九十两]+)位', txt)
        or re.search(r'保留([一二三四五六七八九十两]+)位', txt)
    )
    if not use_cn:
        return str(n)
    if n == 2:
        return '两'
    mapping = {
        0: '零', 1: '一', 2: '两', 3: '三', 4: '四', 5: '五',
        6: '六', 7: '七', 8: '八', 9: '九', 10: '十'
    }
    return mapping.get(n, str(n))


def _parse_numeric_range(rule: str):
    """解析规则中的数值取值区间，仅处理“X到Y”形式。"""
    rule = (rule or '').strip()
    if not rule:
        return None
    m = re.search(r'(-?\d+(?:\.\d+)?)\s*到\s*(-?\d+(?:\.\d+)?)', rule)
    if not m:
        return None
    a = float(m.group(1))
    b = float(m.group(2))
    return (a, b) if a <= b else (b, a)

def _parse_value_range(vr: str):
    """解析 valueRange 字符串为 (low, high)，格式为 JSON 字符串[list[number,number]]。"""
    vr = vr or ''
    if not isinstance(vr, str) or not vr.strip():
        return None
    try:
        obj = json.loads(vr)
    except Exception:
        return None
    if not isinstance(obj, list) or len(obj) != 2:
        return None
    a, b = obj[0], obj[1]
    if (not isinstance(a, (int, float))) or (not isinstance(b, (int, float))) or isinstance(a, bool) or isinstance(b, bool):
        return None
    a = float(a)
    b = float(b)
    return (a, b) if a <= b else (b, a)


def _should_generate_rule_for_type(rule_id: str, field_type: str) -> bool:
    ft_raw = str(field_type or '')
    ft = ft_raw.lower()
    rid = str(rule_id or '')
    if (ft in ['array', 'object']) or ('数组' in ft_raw):
        return rid in ['empty', 'missing_field']
    if ft in ['bool', 'boolean']:
        return rid in ['empty', 'required', 'missing_field', 'invalid_value']
    return True


def _satisfy_data_rule(s: str, rule: str) -> bool:
    rule = (rule or '').strip()
    s = str(s)
    if not rule:
        return True
    hint = rule.lower()
    # 数值比较/区间规则（本地解析）：例如 大于10 / <= 100 / 10到99 / 介于10到99
    num_rule = _parse_numeric_compare_rule(rule)
    if num_rule is not None:
        try:
            v = float(s)
        except Exception:
            return False
        op = num_rule.get("op")
        a = float(num_rule.get("a"))
        b = num_rule.get("b")
        if b is not None:
            b = float(b)
        if op == ">":
            return v > a
        if op == ">=":
            return v >= a
        if op == "<":
            return v < a
        if op == "<=":
            return v <= a
        if op == "==":
            return v == a
        if op == "between":
            lo = min(a, b)
            hi = max(a, b)
            return lo <= v <= hi
        return False
    # N位数字（N>1），例如：3位数字
    n_digits = _parse_n_digits_rule(rule)
    if n_digits is not None:
        if n_digits <= 1:
            raise ValueError("N位数字规则要求 N>1")
        return bool(re.fullmatch(rf'\d{{{n_digits}}}', s))
    # 网络返回码/HTTP状态码：有限集合
    if ('状态码' in rule) or ('返回码' in rule) or ('status code' in hint) or ('http' in hint and 'code' in hint):
        return s in set(_http_status_codes())
    # 邮政编码：6位数字，首位不为0
    if ('邮政编码' in rule) or ('postcode' in hint) or ('postal code' in hint) or ('zip' in hint) or ('zipcode' in hint):
        return bool(re.fullmatch(r'[1-9]\d{5}', s))
    # 年龄：1-3位数字，最大150
    if ('年龄' in rule) or ('age' in hint):
        if not re.fullmatch(r'\d{1,3}', s):
            return False
        try:
            v = int(s)
        except Exception:
            return False
        return 0 <= v <= 150
    # 日期：YYYYMMDD
    if 'yyyymmdd' in hint:
        if not re.fullmatch(r'\d{8}', s):
            return False
        try:
            from datetime import datetime as _dt
            _dt.strptime(s, "%Y%m%d")
            return True
        except Exception:
            return False
    # 数字类规则：优先级要高于“邮箱”，避免“邮箱验证码”被当成邮箱地址
    if ('安全码' in rule) or ('cvv' in hint) or ('cvc' in hint):
        m = re.search(r'(\d+)位', rule + hint)
        n = int(m.group(1)) if m else None
        if not s.isdigit():
            return False
        return (len(s) == n) if n else (len(s) in (3, 4))
    if ('支付密码' in rule) or ('交易密码' in rule) or ('付款密码' in rule) or ('paypwd' in hint) or ('paypass' in hint):
        if not s.isdigit():
            return False
        return len(s) == 6
    if ('验证码' in rule) or ('code' in hint) or ('verification' in hint) or ('verify' in hint):
        m = re.search(r'(\d+)位', rule + hint)
        n = int(m.group(1)) if m else None
        if not s.isdigit():
            return False
        return (len(s) == n) if n else (4 <= len(s) <= 8)
    # 统一社会信用代码：18位且含校验位（优先于仅正则的格式判断）
    if ('统一社会信用代码' in rule) or ('社会信用代码' in rule) or ('creditcode' in hint) or ('uscc' in hint):
        return _is_valid_uscc(s)
    # 地区代码：默认6位数字（可按 UI “地区代码”常用规则）
    if ('地区代码' in rule) or ('行政区划' in rule) or ('area code' in hint) or ('areacode' in hint) or ('region code' in hint):
        m = re.search(r'(\d+)位', rule + hint)
        if m:
            n = int(m.group(1))
            if n not in (2, 4, 6):
                return False
            return _is_valid_region_code(s) and len(str(s)) == n
        return _is_valid_region_code(s)
    # 常见格式类规则（手机号/身份证/邮箱等）
    if _is_special_format_field(rule, rule):
        return _satisfy_format_by_field(rule, s)
    # 数值取值区间检查
    rng = _parse_numeric_range(rule)
    if rng is not None:
        try:
            v = float(s)
        except Exception:
            return False
        low, high = rng
        return low <= v <= high
    # 常见示例：8位随机字母+数字
    if ('8位' in rule and ('字母' in rule and '数字' in rule)) or ('8位随机字母+数字' in rule):
        if len(s) != 8:
            return False
        if not s.isalnum():
            return False
        has_alpha = any(c.isalpha() for c in s)
        has_digit = any(c.isdigit() for c in s)
        return has_alpha and has_digit
    return True

def _is_special_format_field(field_name: str, data_rule: str = "") -> bool:
    txt_cn = f"{field_name or ''}{data_rule or ''}"
    txt_en = f"{(field_name or '').lower()}{(data_rule or '').lower()}"
    specials_cn = ['身份证', '手机', '手机号', '邮箱', '电子邮箱', '邮箱地址', '统一社会信用代码', '社会信用代码', '车牌', '车牌号', '验证码', '短信验证码', '邮箱验证码', '安全码', 'CVV', 'CVC', '支付密码', '交易密码', '付款密码', '地区代码']
    specials_en = ['mobile', 'phone', 'tel', 'email', 'mail', 'idcard', 'id_card', 'sfzh', 'creditcode', 'uscc', 'plate', 'licenseplate', 'license_plate', 'code', 'verification', 'verify', 'cvv', 'cvc', 'security', 'payment', 'paypwd', 'paypass', 'areacode', 'area code', 'region code']
    if any(k in txt_cn for k in specials_cn):
        return True
    if any(k in txt_en for k in specials_en):
        return True
    return False

def _satisfy_format_by_field(field_hint: str, s: str) -> bool:
    """常见格式校验（简化版），field_hint 可为 fieldName+dataRule 的组合文本。"""
    t = str(s or '')
    hint_cn = str(field_hint or '')
    hint_en = str(field_hint or '').lower()
    import re as _re
    if ('身份证' in hint_cn) or ('idcard' in hint_en) or ('id_card' in hint_en) or ('sfzh' in hint_en):
        return _re.fullmatch(r'\d{17}[\dXx]', t) is not None
    if ('手机' in hint_cn) or ('手机号' in hint_cn) or ('mobile' in hint_en) or ('phone' in hint_en) or ('tel' in hint_en):
        return _re.fullmatch(r'(13[0-9]|14[5-9]|15[0-35-9]|16[2567]|17[0-8]|18[0-9]|19[0-9])\d{8}', t) is not None
    if ('邮箱' in hint_cn) or ('电子邮箱' in hint_cn) or ('邮箱地址' in hint_cn) or ('email' in hint_en) or ('mail' in hint_en):
        return _re.fullmatch(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', t) is not None
    if ('统一社会信用代码' in hint_cn) or ('社会信用代码' in hint_cn) or ('creditcode' in hint_en) or ('uscc' in hint_en):
        return _re.fullmatch(r'[0-9A-Z]{18}', t) is not None
    if ('车牌' in hint_cn) or ('车牌号' in hint_cn) or ('plate' in hint_en) or ('licenseplate' in hint_en) or ('license_plate' in hint_en):
        return _re.fullmatch(r'[\u4e00-\u9fa5][A-Z][A-Z0-9]{5}', t) is not None
    if ('验证码' in hint_cn) or ('code' in hint_en) or ('verification' in hint_en) or ('verify' in hint_en):
        if not t.isdigit():
            return False
        length_match = _re.search(r'(\d+)位', hint_cn + hint_en)
        if length_match:
            expected_len = int(length_match.group(1))
            return len(t) == expected_len
        return 4 <= len(t) <= 8
    if ('安全码' in hint_cn) or ('cvv' in hint_en) or ('cvc' in hint_en) or ('security' in hint_en):
        if not t.isdigit():
            return False
        return len(t) == 3 or len(t) == 4
    if ('支付密码' in hint_cn) or ('交易密码' in hint_cn) or ('付款密码' in hint_cn) or ('payment' in hint_en and 'password' in hint_en) or ('paypwd' in hint_en) or ('paypass' in hint_en):
        if not t.isdigit():
            return False
        return len(t) == 6
    return True

def _generate_phone_number() -> str:
    prefixes = [
        *[f"13{i}" for i in range(10)],
        *[f"14{i}" for i in range(5, 10)],
        *[f"15{i}" for i in [0, 1, 2, 3, 5, 6, 7, 8, 9]],
        *[f"16{i}" for i in [2, 5, 6, 7]],
        *[f"17{i}" for i in range(9)],
        *[f"18{i}" for i in range(10)],
        *[f"19{i}" for i in range(10)],
    ]
    prefix = random.choice(prefixes)
    suffix = ''.join(str(random.randint(0, 9)) for _ in range(8))
    return prefix + suffix

def _generate_digits(n: int) -> str:
    n = int(n)
    if n <= 0:
        return ''
    first = str(random.randint(1, 9)) if n > 1 else str(random.randint(0, 9))
    rest = ''.join(str(random.randint(0, 9)) for _ in range(n - 1))
    return first + rest

def _parse_numeric_compare_rule(rule: str):
    text = str(rule or "").strip()
    if not text:
        return None
    # 区间：10到99 / 10-99 / 10~99 / 介于10到99
    m = re.search(r'(?:介于|在)?\s*(-?\d+(?:\.\d+)?)\s*(?:到|至|~|-)\s*(-?\d+(?:\.\d+)?)', text)
    if m:
        try:
            return {"op": "between", "a": float(m.group(1)), "b": float(m.group(2))}
        except Exception:
            return None
    # >=
    m = re.search(r'(?:大于等于|>=|不小于|不少于|至少)\s*(-?\d+(?:\.\d+)?)', text)
    if m:
        try:
            return {"op": ">=", "a": float(m.group(1)), "b": None}
        except Exception:
            return None
    # <=
    m = re.search(r'(?:小于等于|<=|不大于|至多|最多)\s*(-?\d+(?:\.\d+)?)', text)
    if m:
        try:
            return {"op": "<=", "a": float(m.group(1)), "b": None}
        except Exception:
            return None
    # >
    m = re.search(r'(?:大于|>|超过)\s*(-?\d+(?:\.\d+)?)', text)
    if m:
        try:
            return {"op": ">", "a": float(m.group(1)), "b": None}
        except Exception:
            return None
    # <
    m = re.search(r'(?:小于|<|低于)\s*(-?\d+(?:\.\d+)?)', text)
    if m:
        try:
            return {"op": "<", "a": float(m.group(1)), "b": None}
        except Exception:
            return None
    # ==
    m = re.search(r'(?:等于|=)\s*(-?\d+(?:\.\d+)?)', text)
    if m:
        try:
            return {"op": "==", "a": float(m.group(1)), "b": None}
        except Exception:
            return None
    return None

def _generate_int_by_numeric_rule_for_length(num_rule: dict, length: int) -> str:
    L = int(length)
    if L <= 0:
        raise ValueError("length 必须为正整数")
    min_v = 0 if L == 1 else (10 ** (L - 1))
    max_v = (10 ** L) - 1
    op = num_rule.get("op")
    a = float(num_rule.get("a"))
    b = num_rule.get("b")
    if b is not None:
        b = float(b)

    if op == ">":
        lo = max(min_v, int(math.floor(a)) + 1)
        hi = max_v
    elif op == ">=":
        lo = max(min_v, int(math.ceil(a)))
        hi = max_v
    elif op == "<":
        lo = min_v
        hi = min(max_v, int(math.ceil(a)) - 1)
    elif op == "<=":
        lo = min_v
        hi = min(max_v, int(math.floor(a)))
    elif op == "==":
        if abs(a - round(a)) > 1e-9:
            raise ValueError("等于规则仅支持整数")
        v = int(round(a))
        if not (min_v <= v <= max_v):
            raise ValueError("等于规则无法满足指定长度")
        return str(v)
    elif op == "between":
        lo0 = min(a, b)
        hi0 = max(a, b)
        lo = max(min_v, int(math.ceil(lo0)))
        hi = min(max_v, int(math.floor(hi0)))
    else:
        raise ValueError("不支持的数值规则")

    if lo > hi:
        raise ValueError("数值规则无法满足指定长度")
    return str(random.randint(int(lo), int(hi)))

def _parse_n_digits_rule(rule: str):
    text = str(rule or '').strip()
    if not text:
        return None
    m = re.search(r'(\d+)\s*位\s*数字', text)
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None

def _http_status_codes():
    return ["200", "201", "204", "301", "302", "400", "401", "403", "404", "409", "429", "500", "502", "503", "504"]

def _generate_http_status_code() -> str:
    return random.choice(_http_status_codes())

def _generate_postcode_cn() -> str:
    return str(random.randint(1, 9)) + ''.join(str(random.randint(0, 9)) for _ in range(5))

def _generate_age(length: int = 0) -> str:
    try:
        L = int(length or 0)
    except Exception:
        L = 0
    if L == 1:
        return str(random.randint(0, 9))
    if L == 2:
        return str(random.randint(10, 99))
    if L == 3:
        return str(random.randint(100, 150))
    return str(random.randint(0, 150))

def _generate_yyyymmdd() -> str:
    from datetime import datetime as _dt, timedelta as _td
    start = _dt(1970, 1, 1)
    end = _dt.now()
    days = (end - start).days
    return (start + _td(days=random.randint(0, days))).strftime("%Y%m%d")

def _generate_email(total_len: int = 20) -> str:
    total_len = int(total_len)
    domain = "example.com"
    min_len = 1 + 1 + len(domain)  # local + '@' + domain
    if total_len < min_len:
        total_len = min_len
    local_len = total_len - 1 - len(domain)
    chars = 'abcdefghijklmnopqrstuvwxyz0123456789'
    local = 'u' if local_len == 1 else ('u' + ''.join(random.choice(chars) for _ in range(local_len - 1)))
    return f"{local}@{domain}"

def _generate_plate_number() -> str:
    provinces = list("京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼")
    p = random.choice(provinces)
    a = random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    body = ''.join(random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(5))
    return f"{p}{a}{body}"

def _cn_province_codes():
    # GB/T 2260 常见省级行政区划代码（含港澳台）
    return [
        "11","12","13","14","15",
        "21","22","23",
        "31","32","33","34","35","36","37",
        "41","42","43","44","45","46",
        "50","51","52","53","54",
        "61","62","63","64","65",
        "71","81","82",
    ]

def _is_valid_region_code(code: str) -> bool:
    code = str(code or "").strip()
    if not code.isdigit():
        return False
    n = len(code)
    if n not in (2, 4, 6):
        return False
    if code == ("0" * n):
        return False
    prov = code[:2]
    if prov not in set(_cn_province_codes()):
        return False
    if n == 2:
        return True
    if n == 4:
        return code[2:4] != "00"
    return (code[2:4] != "00") and (code[4:6] != "00")

def _generate_region_code(n: int = 6) -> str:
    n = int(n or 6)
    if n not in (2, 4, 6):
        n = 6
    prov = random.choice(_cn_province_codes())
    if n == 2:
        return prov
    if n == 4:
        city = f"{random.randint(1, 99):02d}"
        return prov + city
    city = f"{random.randint(1, 99):02d}"
    district = f"{random.randint(1, 99):02d}"
    return prov + city + district

def _uscc_charset() -> str:
    return "0123456789ABCDEFGHJKLMNPQRTUWXY"

def _calc_uscc_check_char(code17: str) -> str:
    charset = _uscc_charset()
    weights = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]
    ssum = 0
    for i, ch in enumerate(str(code17 or "").upper()):
        v = charset.find(ch)
        if v < 0:
            return ""
        ssum += v * weights[i]
    c = (31 - (ssum % 31)) % 31
    return charset[c]

def _is_valid_uscc(code18: str) -> bool:
    code18 = str(code18 or "").strip().upper()
    if len(code18) != 18:
        return False
    charset = _uscc_charset()
    if any(ch not in charset for ch in code18):
        return False
    chk = _calc_uscc_check_char(code18[:17])
    return bool(chk) and (code18[-1] == chk)

def _generate_uscc() -> str:
    charset = _uscc_charset()
    head = random.choice(charset) + random.choice(charset)
    area = ''.join(str(random.randint(0, 9)) for _ in range(6))
    org = ''.join(random.choice(charset) for _ in range(9))
    code17 = head + area + org
    return code17 + _calc_uscc_check_char(code17)

def _generate_id_card_number() -> str:
    area = random.choice(["110101", "110105", "310101", "440106", "440305", "320102"])
    from datetime import datetime, timedelta
    start = datetime(1970, 1, 1)
    end = datetime(2005, 12, 31)
    days = (end - start).days
    birth = (start + timedelta(days=random.randint(0, days))).strftime("%Y%m%d")
    seq = f"{random.randint(0, 999):03d}"
    base = f"{area}{birth}{seq}"
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    mapping = ['1', '0', 'X', '9', '8', '7', '6', '5', '4', '3', '2']
    ssum = sum(int(base[i]) * weights[i] for i in range(17))
    check = mapping[ssum % 11]
    return base + check

def _generate_value_by_rule(rule: str) -> str:
    """按已知数据规则生成一个合规样例（仅实现常见示例）。"""
    rule = (rule or '').strip()
    hint0 = rule.lower()
    num_rule = _parse_numeric_compare_rule(rule)
    if num_rule is not None:
        op = num_rule.get("op")
        a = float(num_rule.get("a"))
        b = num_rule.get("b")
        if b is not None:
            b = float(b)
        if op == ">":
            return str(int(math.floor(a)) + 1)
        if op == ">=":
            return str(int(math.ceil(a)))
        if op == "<":
            return str(int(math.ceil(a)) - 1)
        if op == "<=":
            return str(int(math.floor(a)))
        if op == "==":
            return str(int(round(a))) if abs(a - round(a)) <= 1e-9 else str(a)
        if op == "between":
            lo = min(a, b)
            hi = max(a, b)
            return str(int(math.ceil(lo)) if math.ceil(lo) <= math.floor(hi) else int(math.floor(hi)))
    n_digits = _parse_n_digits_rule(rule)
    if n_digits is not None:
        if n_digits <= 1:
            raise ValueError("N位数字规则要求 N>1")
        return _generate_digits(n_digits)
    if ('状态码' in rule) or ('返回码' in rule) or ('status code' in hint0) or ('http' in hint0 and 'code' in hint0):
        return _generate_http_status_code()
    if ('邮政编码' in rule) or ('postcode' in hint0) or ('postal code' in hint0) or ('zip' in hint0) or ('zipcode' in hint0):
        return _generate_postcode_cn()
    if ('年龄' in rule) or ('age' in hint0):
        m = re.search(r'(\d+)位', rule + hint0)
        L = int(m.group(1)) if m else 0
        return _generate_age(L)
    if 'yyyymmdd' in hint0:
        return _generate_yyyymmdd()
    if _is_special_format_field(rule, rule):
        hint = rule.lower()
        if ('身份证' in rule) or ('idcard' in hint) or ('id_card' in hint) or ('sfzh' in hint):
            return _generate_id_card_number()
        if ('手机' in rule) or ('手机号' in rule) or ('mobile' in hint) or ('phone' in hint) or ('tel' in hint):
            return _generate_phone_number()
        if ('安全码' in rule) or ('cvv' in hint) or ('cvc' in hint):
            m = re.search(r'(\d+)位', rule + hint)
            n = int(m.group(1)) if m else 3
            return _generate_digits(n)
        if ('支付密码' in rule) or ('交易密码' in rule) or ('付款密码' in rule) or ('paypwd' in hint) or ('paypass' in hint):
            return _generate_digits(6)
        if ('验证码' in rule) or ('code' in hint) or ('verification' in hint) or ('verify' in hint):
            m = re.search(r'(\d+)位', rule + hint)
            n = int(m.group(1)) if m else 6
            return _generate_digits(n)
        if ('邮箱' in rule) or ('电子邮箱' in rule) or ('邮箱地址' in rule) or ('email' in hint) or ('mail' in hint):
            m = re.search(r'(\d+)位', rule + hint)
            total_len = int(m.group(1)) if m else 20
            return _generate_email(total_len)
        if ('车牌' in rule) or ('车牌号' in rule) or ('plate' in hint) or ('licenseplate' in hint) or ('license_plate' in hint):
            return _generate_plate_number()
        if ('统一社会信用代码' in rule) or ('社会信用代码' in rule) or ('creditcode' in hint) or ('uscc' in hint):
            return _generate_uscc()
        if ('地区代码' in rule) or ('行政区划' in rule) or ('area code' in hint) or ('areacode' in hint) or ('region code' in hint):
            return _generate_region_code()
    if ('8位' in rule and ('字母' in rule and '数字' in rule)) or ('8位随机字母+数字' in rule):
        return 'A1B2C3D4'
    return 'value123'

def _sample_valid_non_empty_value(value: dict):
    ft_raw = str((value or {}).get('type', '') or '')
    ft = ft_raw.lower()
    data_rule = str((value or {}).get('dataRule', '') or '')
    # 数组/对象：直接复用取样
    if ('数组' in ft_raw) or (ft in ['array', 'object']):
        return _sample_non_empty_by_type(ft_raw)
    rng = _parse_value_range((value or {}).get('valueRange', '')) or _parse_numeric_range(data_rule)
    scale = _parse_decimal_scale(data_rule)
    if ('int' in ft) or (('number' in ft) and ('整数' in data_rule)):
        if rng is not None:
            low, high = rng
            lo = int(min(low, high))
            hi = int(max(low, high))
            return random.randint(lo, hi) if hi >= lo else lo
        return random.randint(1, 10000)
    if any(k in ft for k in ['double', 'float', 'decimal', 'number']):
        if rng is not None:
            low, high = rng
            lo = float(min(low, high))
            hi = float(max(low, high))
            v = random.uniform(lo, hi) if hi >= lo else lo
        else:
            v = random.uniform(0.1, 9999.9)
        if scale:
            return float(f"{v:.{scale}f}")
        return round(v, 2)
    if 'bool' in ft:
        return random.choice([True, False])
    return f"v{random.randint(100, 9999)}"

def _sample_non_empty_by_type(field_type: str):
    ft_raw = str(field_type or '')
    ft = ft_raw.lower()
    if '数组' in ft_raw:
        n = random.randint(1, 5)
        if '整数' in ft_raw:
            vals = [random.randint(1, 10000) for _ in range(n)]
            if n >= 2 and len(set(vals)) == 1:
                vals[-1] = vals[-1] + 1
            return vals
        if '小数' in ft_raw:
            vals = [round(random.uniform(0.1, 9999.9), 2) for _ in range(n)]
            if n >= 2 and len(set(vals)) == 1:
                vals[-1] = round(vals[-1] + 0.01, 2)
            return vals
        if '字符串' in ft_raw:
            vals = [f"v{random.randint(100, 9999)}" for _ in range(n)]
            if n >= 2 and len(set(vals)) == 1:
                vals[-1] = vals[-1] + "x"
            return vals
        if '对象' in ft_raw:
            return [{"k": f"v{random.randint(100, 9999)}"} for _ in range(n)]
        if '布尔' in ft_raw:
            vals = [random.choice([True, False]) for _ in range(n)]
            if n >= 2 and len(set(vals)) == 1:
                vals[-1] = not vals[-1]
            return vals
        return [random.randint(1, 9)]
    if ft == 'array':
        pick = random.choice(['整数数组', '小数数组', '字符串数组', '对象数组', '布尔数组'])
        return _sample_non_empty_by_type(pick)
    if ft == 'object':
        return {"k": f"v{random.randint(1, 9)}"}
    return 'value123'

def _is_empty_value(s: str) -> bool:
    if s is None:
        return True
    if isinstance(s, (list, dict)):
        return len(s) == 0
    s = str(s).strip()
    return s == "" or s.lower() == "null"

def _has_special_characters(s: str) -> bool:
    if s is None:
        return False
    return re.search(r'[^0-9a-zA-Z]', str(s)) is not None

def _is_monotonic_digits(s: str) -> bool:
    if not s or not s.isdigit() or len(s) < 2:
        return False
    digits = [int(c) for c in s]
    return all(digits[i] <= digits[i+1] for i in range(len(digits)-1)) or all(digits[i] >= digits[i+1] for i in range(len(digits)-1))

def _randomize_code_if_needed(ii: dict, value: dict) -> dict:
    test_case = ii.get('testCase', '')
    if not isinstance(test_case, str) or not test_case.isdigit():
        return ii
    
    field_name = str(value.get('fieldName', '')).lower()
    field_desc = str(value.get('fieldDesc', '')).lower()
    data_rule = str(value.get('dataRule', '')).lower()
    
    is_code = ('验证码' in field_name or '验证码' in field_desc or '验证码' in data_rule or
               'code' in field_name or 'code' in field_desc or 'verification' in field_desc or
               '安全码' in field_name or '安全码' in field_desc or '安全码' in data_rule or
               'cvv' in field_name or 'cvv' in field_desc or 'cvc' in field_name or 'cvc' in field_desc or
               '支付密码' in field_name or '支付密码' in field_desc or '支付密码' in data_rule or
               '交易密码' in field_name or '交易密码' in field_desc or '交易密码' in data_rule or
               '付款密码' in field_name or '付款密码' in field_desc or '付款密码' in data_rule or
               'paypwd' in field_name or 'paypwd' in field_desc or 'paypass' in field_name or 'paypass' in field_desc)
    
    if is_code and _is_monotonic_digits(test_case):
        length = len(test_case)
        ii['testCase'] = ''.join(str(random.randint(0, 9)) for _ in range(length))
    
    return ii

#组合测试结果
def cop_result(fieldName , ture_json, inference_json, interfaceId):
    """
    组合测试结果
    Args:
        fieldName: 字段名
        ture_json: 正确的JSON数据
        inference_json: 推理结果
    Returns:
        组合后的测试结果
    """
    rule_desc = str(inference_json.get('ruleDesc', '') or '')
    test_case = inference_json.get('testCase', '')

    # 仅将字符串 "null" 映射为 JSON null；其余保持原样，避免把手机号等字符串转数字
    value_for_json = test_case
    if isinstance(test_case, str) and test_case.strip().lower() == 'null':
        value_for_json = None

    # # 字段缺失检查的错误样例：从 JSON 中移除此字段
    # final_json = copy.deepcopy(ture_json)
    # if '字段缺失' in rule_desc and str(inference_json.get('expectedResult', '')) == '错误':
    #     if fieldName in final_json:
    #         del final_json[fieldName]
    # else:
    # 仅输出当前字段的 JSON；字段缺失检查的错误样例输出空对象
    final_json = {}
    if not ('字段缺失' in rule_desc and str(inference_json.get('expectedResult', '')) == '错误'):
        final_json[fieldName] = value_for_json

    rst = {
        "interfaceId": interfaceId,
        "fieldName" : fieldName,
        "pointValue": test_case,  # 原样回显案例值
        "pointResult": str(inference_json.get('expectedResult', '')),  # 兼容缺失
        "pointJson": json.dumps(final_json,ensure_ascii=False),
        # "{\"requestID\": \"SQ1234567\", \"channelNo\": \"ABCDEFGHIGKLMNOPQRRQ\", \"operator\": \"E-12345678\", \"requestTimesamp\": \"20240501123005123321\", \"userID\": \"A1b2C3d4\", \"password\": \"9e107d9d372bb6826bd81d3542a4db6996bd4a2453d18db6286bb273d9d701e996bd4a2453d18db6286bb273d9d701e996bd\", \"mode\": \"OA\"}",
        "pointRule": rule_desc  # 兼容缺失
    }
    return rst

#测试报文生成的主函数
async def generate_message(requestList):
    """
    生成测试报文的主函数
    Args:
        requestList: 请求列表（字段列表），每个元素为字段信息字典，可包含 interfaceId、valueRange 等扩展字段，例如：
            [
                {
                    "interfaceId": "1",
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
    Returns:
        生成的测试报文列表
    """
    t1 = time.time()
    # 生成正确组合
    true_json = fun_rule_ture(requestList)
    try:
        logger.info("AI生成的正确数据: %s", json.dumps(true_json, ensure_ascii=False))
    except Exception:
        logger.info("AI生成的正确数据(raw): %s", str(true_json))

    # 生成测试内容 批量
    result_list = await fun_batch_inference(requestList, true_json)
    t2 = time.time()
    logger.info("测试报文生成耗时: %.3f 秒", t2 - t1)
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
                 ['fieldChn','fieldName','type','length','required','fieldDesc','dataRule','pointRule','enumValue']]
        data_in = '\t'.join(line[:-1])
        fieldtype = str(line[2] or '')
        if fieldtype.lower() in ['array', 'object'] or ('数组' in str(fieldtype or '')):
            result[str(input_js.get('fieldName', '') or '')] = _sample_non_empty_by_type(fieldtype)
            continue
        messages = message_true_messages + [{"role":"user","content":message_true_query.format(data_in)}]
        try:
            rst_js = _call_llm_json(
                "MessageTrue",
                make_message_true_schema(),
                messages,
                temperature=0.0,
            )
        except Exception as e:
            logger.error("[GenerateMessage] 正确值LLM调用失败: %s", str(e))
            raise

        fieldLength = line[3]
        fieldtype = line[2]

        # 若提供枚举值，优先取第一个枚举作为正确样例
        enum_raw = input_js.get('enumValue', '') or ''
        enum_list = [e.strip() for e in str(enum_raw).split(',') if e.strip()]
        point_value_candidate = enum_list[0] if enum_list else rst_js.get('pointValue', '')

        if fieldtype == 'String':
            try:
                max_len = int(fieldLength)
                result[rst_js['fieldName']] = str(point_value_candidate)[:max_len]
            except Exception:
                result[rst_js['fieldName']] = str(point_value_candidate)

        elif fieldtype == 'int':
            # 先按长度裁剪，再尽力转为整型，失败则作为字符串返回以避免中断
            try:
                max_len = int(fieldLength)
                point_value_candidate = str(point_value_candidate)[:max_len]
            except Exception:
                point_value_candidate = str(point_value_candidate)
            try:
                result[rst_js['fieldName']] = int(point_value_candidate)
            except Exception:
                result[rst_js['fieldName']] = point_value_candidate
        elif fieldtype in ['double', 'Double', 'float', 'Float', 'decimal', 'Decimal', 'number', 'Number']:
            try:
                result[rst_js['fieldName']] = float(point_value_candidate)
            except Exception:
                result[rst_js['fieldName']] = point_value_candidate
        # result[rst_js['fieldName']] = rst_js['pointValue']

    return result

#类型检查和规则验证
def type_check(ii, value):
    """
    期望判定与纠偏：按“枚举 > 数据规则 > 长度”优先级判定正确/错误；
    并结合规则名对期望做纠偏（空值/必填/格式/类型/长度/特殊字符/字段缺失/枚举）。
    """
    ii['testCase'] = ii.get('testCase', '')
    enum_list = _parse_enum_list(value.get('enumValue', ''))
    data_rule = value.get('dataRule', '')
    length_val = value.get('length', '')
    rule_desc = str(ii.get('ruleDesc', '') or '')

    # 若 LLM 描述了长度检查，先做一次长度调整（不影响期望判定）
    _has_length_phrase = (
        ('长度检查' in rule_desc) or
        ('字符串长度检查' in rule_desc) or
        ('长度等于' in rule_desc) or
        ('长度小于' in rule_desc) or
        ('长度大于' in rule_desc)
    )
    if 'ruleDesc' in ii and _has_length_phrase and str(length_val).strip():
        try:
            ii['testCase'] = fun_sigle_length(rule_desc, str(ii['testCase']), int(length_val))
        except Exception:
            pass

    # 1) 有枚举且规则为枚举类 → 直接按枚举命中判定
    if enum_list and ('枚举' in rule_desc):
        field_type = str(value.get('type', '')).lower()
        if ('int' in field_type) or ('double' in field_type) or ('float' in field_type) or ('decimal' in field_type) or ('bool' in field_type):
            ii['expectedResult'] = "正确" if str(ii['testCase']) in enum_list else "错误"
        else:
            ii['expectedResult'] = "正确" if ii['testCase'] in enum_list else "错误"
        return ii

    # 2) 组合判定准备
    has_rule = bool(str(data_rule).strip())
    try:
        has_length = int(length_val) > 0
    except Exception:
        has_length = False

    ok_rule = _satisfy_data_rule(ii['testCase'], data_rule) if has_rule else True
    ok_len = _satisfy_length(ii['testCase'], length_val) if has_length else True

    # 3) 规则名纠偏
    fixed = False
    if '空值检查' in rule_desc or '必填检查' in rule_desc:
        ii['expectedResult'] = "正确" if not _is_empty_value(ii['testCase']) else "错误"
        fixed = True
    elif '数据格式检查' in rule_desc:
        if _is_special_format_field(value.get('fieldName', ''), data_rule):
            # 将 length 拼入 hint（如“6位”），让验证码/CVV/地区代码等按长度严格校验
            hint = f"{value.get('fieldName','')} {data_rule}"
            if str(length_val).strip():
                hint = f"{hint} {str(length_val).strip()}位"
            ok_fmt = _satisfy_format_by_field(hint, ii['testCase'])
            ii['expectedResult'] = "正确" if (ok_rule and ok_fmt) else "错误"
        elif not str(ii.get('expectedResult', '') or '').strip():
            ii['expectedResult'] = "正确" if ok_len else "错误"
        fixed = True
    elif '数据类型检查' in rule_desc:
        field_type = str(value.get('type', '')).lower()
        if ('bool' in field_type):
            lower_desc = rule_desc.lower()
            if ('字符串' in rule_desc) or ('数字' in rule_desc) or ('string' in lower_desc) or ('number' in lower_desc):
                ii['expectedResult'] = "错误"
            else:
                ii['expectedResult'] = "正确"
        elif ('int' in field_type) or ('double' in field_type) or ('float' in field_type) or ('decimal' in field_type) or ('number' in field_type):
            lower_desc = rule_desc.lower()
            if ('字符串' in rule_desc) or ('布尔' in rule_desc) or ('非数字' in rule_desc) or ('不是数字' in rule_desc) or ('bool' in lower_desc) or ('string' in lower_desc):
                ii['expectedResult'] = "错误"
            else:
                ii['expectedResult'] = "正确"
        else:
            if '非String' in rule_desc or '非 String' in rule_desc:
                ii['expectedResult'] = "错误"
            else:
                ii['expectedResult'] = "正确"
        fixed = True
    elif (
        '长度检查' in rule_desc
        or '字符串长度检查' in rule_desc
        or '长度等于' in rule_desc
        or '长度小于' in rule_desc
        or '长度大于' in rule_desc
    ):
        # 长度检查：按文案区分等于/小于/大于
        if ('等于' in rule_desc) or ('长度为' in rule_desc):
            ii['expectedResult'] = "正确"
        elif ('小于' in rule_desc) or ('大于' in rule_desc):
            ii['expectedResult'] = "错误"
        else:
            ii['expectedResult'] = "正确" if ok_len else "错误"
        fixed = True
    elif '特殊字符检查' in rule_desc:
        ii['expectedResult'] = "错误" if _has_special_characters(ii['testCase']) else "正确"
        fixed = True
    elif ('字段缺失' in rule_desc) or ('字段存在' in rule_desc):
        if '字段存在' in rule_desc:
            ii['expectedResult'] = "正确"
        elif '字段缺失' in rule_desc:
            ii['expectedResult'] = "错误"
        fixed = True
    elif '无效值检查' in rule_desc:
        fixed = True
    elif '数值边界检查' in rule_desc:
        rng_vr = _parse_value_range(value.get('valueRange', ''))
        rng_dr = _parse_numeric_range(data_rule)
        rng = rng_vr if rng_vr is not None else rng_dr
        if rng is not None:
            try:
                v = float(ii['testCase'])
                low, high = rng
                ii['expectedResult'] = "正确" if (low <= v <= high) else "错误"
            except Exception:
                ii['expectedResult'] = "错误"
            fixed = True
            # 数值字段：将数字字符串转为数值，避免输出为 "1.0"
            ft = str(value.get('type', '') or '').lower()
            if isinstance(ii.get('testCase'), str):
                s = ii.get('testCase').strip()
                if s:
                    if ('int' in ft) or (('number' in ft) and ('整数' in str(value.get('dataRule', '') or ''))):
                        if re.fullmatch(r'[+-]?\d+', s):
                            try:
                                ii['testCase'] = int(s)
                            except Exception:
                                pass
                    elif any(k in ft for k in ['double', 'float', 'decimal', 'number']):
                        if re.fullmatch(r'[+-]?\d+(?:\.\d+)?', s):
                            try:
                                ii['testCase'] = float(s)
                            except Exception:
                                pass
        elif ('小数点后' in rule_desc):
            fixed = True
    elif '枚举' in rule_desc and enum_list:
        ii['expectedResult'] = "正确" if ii['testCase'] in enum_list else "错误"
        fixed = True

    # 4) 未覆盖时的组合判定
    if not fixed:
        if has_rule and has_length:
            ii['expectedResult'] = "正确" if (ok_rule and ok_len) else "错误"
        elif has_rule and not has_length:
            ii['expectedResult'] = "正确" if ok_rule else "错误"
        elif not has_rule and has_length:
            ii['expectedResult'] = "正确" if ok_len else "错误"
        else:
            ii['expectedResult'] = "正确"

    # 5) 正确样例修正 → 满足规则
    if ii['expectedResult'] == '正确':
        if '数据类型检查' in rule_desc:
            field_type = str(value.get('type', '')).lower()
            if 'int' in field_type:
                try:
                    ii['testCase'] = int(ii['testCase'])
                except Exception:
                    ii['testCase'] = 1
            elif 'number' in field_type and ('整数' in str(value.get('dataRule', '') or '')):
                try:
                    ii['testCase'] = int(ii['testCase'])
                except Exception:
                    ii['testCase'] = 1
            elif ('double' in field_type) or ('float' in field_type) or ('decimal' in field_type):
                try:
                    ii['testCase'] = float(ii['testCase'])
                except Exception:
                    ii['testCase'] = 1.23
            elif 'number' in field_type:
                try:
                    ii['testCase'] = float(ii['testCase'])
                except Exception:
                    ii['testCase'] = 1.23
            elif 'bool' in field_type:
                v = str(ii['testCase']).strip().lower()
                if v in ['true', '1', 'yes', 'y', '是']:
                    ii['testCase'] = True
                elif v in ['false', '0', 'no', 'n', '否']:
                    ii['testCase'] = False
                else:
                    ii['testCase'] = True
            else:
                if not isinstance(ii['testCase'], str):
                    if enum_list:
                        ii['testCase'] = random.choice(enum_list)
                    elif has_rule:
                        ii['testCase'] = _generate_value_by_rule(data_rule)
                    else:
                        ii['testCase'] = str(ii['testCase'])
        # 优先满足枚举/数据规则
        if enum_list and ('缺失' not in rule_desc) and ('数值边界检查' not in rule_desc):
            ft = str(value.get('type', '')).lower()
            is_num = any(k in ft for k in ['int', 'double', 'float', 'decimal', 'number'])
            if is_num:
                # 已在枚举内但为字符串数字：按字段类型转为 int/float，避免输出被当成字符串
                if str(ii['testCase']) in enum_list:
                    if ('int' in ft) or ('number' in ft and ('整数' in str(value.get('dataRule', '') or ''))):
                        try:
                            ii['testCase'] = int(ii['testCase'])
                        except Exception:
                            pass
                    else:
                        try:
                            ii['testCase'] = float(ii['testCase'])
                        except Exception:
                            pass
                if str(ii['testCase']) not in enum_list:
                    pick = random.choice(enum_list)
                    if ('int' in ft) or ('number' in ft and ('整数' in str(value.get('dataRule', '') or ''))):
                        try:
                            ii['testCase'] = int(pick)
                        except Exception:
                            ii['testCase'] = pick
                    else:
                        try:
                            ii['testCase'] = float(pick)
                        except Exception:
                            ii['testCase'] = pick
            else:
                if ii['testCase'] not in enum_list:
                    ii['testCase'] = random.choice(enum_list)
        elif has_rule and ('缺失' not in rule_desc):
            if not _satisfy_data_rule(ii['testCase'], data_rule):
                ii['testCase'] = _generate_value_by_rule(data_rule)
        # 长度修正（仅对字符串类字段生效；数值/布尔不按字符串裁剪）
        ft_len = str(value.get('type', '')).lower()
        is_num_len = any(k in ft_len for k in ['int', 'double', 'float', 'decimal', 'number'])
        if has_length and (not is_num_len) and ('bool' not in ft_len) and (ft_len not in ['array', 'object']):
            try:
                L = int(length_val)
                tc = str(ii['testCase'])
                if '等于' in rule_desc or '长度为' in rule_desc:
                    ii['testCase'] = mirror_pad_string(tc, L)
                else:
                    if '小于' in rule_desc:
                        target_len = max(L - 1, 0)
                        ii['testCase'] = tc[:target_len] if len(tc) >= target_len else mirror_pad_string(tc, target_len)
                    elif '大于' in rule_desc:
                        target_len = L + 1
                        ii['testCase'] = tc if len(tc) >= target_len else (tc + ('X' * (target_len - len(tc))))
                    elif len(tc) > L:
                        ii['testCase'] = tc[:L]
            except Exception:
                pass
    else:
        # 错误样例扰动：从枚举内挪到枚举外
        if enum_list and ii['testCase'] in enum_list:
            candidate = f"{enum_list[0]}_X"
            ii['testCase'] = candidate if candidate not in enum_list else f"{enum_list[0]}OUT"
        # 类型检查：错误样例调整
        if '数据类型检查' in rule_desc:
            field_type = str(value.get('type', '')).lower()
            if ('int' in field_type) or ('double' in field_type) or ('float' in field_type) or ('decimal' in field_type) or ('bool' in field_type) or ('number' in field_type):
                if not isinstance(ii['testCase'], (str, bool)):
                    ii['testCase'] = 'abc'
            else:
                if isinstance(ii['testCase'], str):
                    if re.fullmatch(r'[+-]?\d+', ii['testCase'] or ''):
                        ii['testCase'] = int(ii['testCase'])
                    else:
                        ii['testCase'] = 12345
        # 字段缺失：展示空，最终 cop_result 会移除此键
        if '字段缺失' in rule_desc and '缺失' in rule_desc:
            ii['testCase'] = ''
        # 等于边界 → 扰动为不等
        try:
            L = int(length_val)
            if ('等于' in rule_desc or '长度为' in rule_desc) and len(str(ii['testCase'])) == L:
                ii['testCase'] = str(ii['testCase']) + 'X'
        except Exception:
            pass

    return ii

#批量生成测试用例
async def fun_batch_inference(input_list ,true_json):
    result_list = []
    for value in input_list:
        field_tag = f"interfaceId={value.get('interfaceId', '')}, fieldName={value.get('fieldName', '')}"
        data_in =  '\t'.join([value.get(i, '') for i in
               ['fieldChn', 'fieldName', 'type', 'length', 'required', 'fieldDesc', 'dataRule', 'pointRule']])

        # 解析 pointRule 并与映射匹配
        parts = _parse_point_rules(value.get('pointRule', ''))
        matched_rules = _match_rules(parts)
        ll = []
        field_failures = []

        if matched_rules:
            # 命中规则：逐条生成并汇总
            for rule in matched_rules:
                cnt = int(rule.get('count', 0) or 0)
                # 数据格式检查：仅在字段/规则属于“特殊格式字段”时触发
                rid = str(rule.get('id', ''))
                ft_raw = str(value.get('type', '') or '')
                ft = ft_raw.lower()
                if not _should_generate_rule_for_type(rid, ft):
                    continue
                if rid == 'required':
                    ll.extend(_ensure_required_rule_items(rule, value))
                    continue
                # array/object/中文数组：只生成空值检查与字段缺失检查，其它规则不生成且不走 LLM
                if ft in ['array', 'object'] or ('数组' in ft_raw):
                    if rid == 'empty':
                        non_empty = _sample_non_empty_by_type(ft_raw)
                        empty_val = [] if (ft == 'array' or ('数组' in ft_raw)) else {}
                        ll.extend([
                            {"ruleDesc": "空值检查，字段非空", "testCase": non_empty, "expectedResult": "正确"},
                            {"ruleDesc": "空值检查，字段为空", "testCase": empty_val, "expectedResult": "错误"},
                        ])
                    elif rid == 'missing_field':
                        exist_val = _sample_non_empty_by_type(ft_raw)
                        ll.extend([
                            {"ruleDesc": "字段缺失检查，字段存在", "testCase": exist_val, "expectedResult": "正确"},
                            {"ruleDesc": "字段缺失检查，字段缺失", "testCase": "", "expectedResult": "错误"},
                        ])
                    continue
                if rid == 'type':
                    ll.extend(_ensure_type_rule_items(rule, value, []))
                    continue
                if rid == 'format':
                    # 先只规则化身份证（你要求一步步改）
                    data_rule = str(value.get('dataRule', '') or '')
                    hint = f"{value.get('fieldName','')} {data_rule}".lower()
                    if ('身份证' in data_rule) or ('idcard' in hint) or ('id_card' in hint) or ('sfzh' in hint):
                        ll.extend(_ensure_idcard_format_items(value))
                        continue
                    if ('手机' in data_rule) or ('手机号' in data_rule) or ('mobile' in hint) or ('phone' in hint) or ('tel' in hint):
                        ll.extend(_ensure_phone_format_items(value))
                        continue
                    if ('地区代码' in data_rule) or ('行政区划' in data_rule) or ('areacode' in hint) or ('area code' in hint) or ('region code' in hint):
                        ll.extend(_ensure_region_code_format_items(value))
                        continue
                    if ('邮箱' in data_rule) or ('电子邮箱' in data_rule) or ('邮箱地址' in data_rule) or ('email' in hint) or ('mail' in hint):
                        ll.extend(_ensure_email_format_items(value))
                        continue
                    if ('yyyymmdd' in hint) or ('yyyymmdd' in data_rule.lower()) or ('yyyymmdd' in str(value.get('fieldName','') or '').lower()) or ('yyyymmdd' in str(value.get('fieldChn','') or '').lower()):
                        ll.extend(_ensure_yyyymmdd_format_items(value))
                        continue
                    if ('统一社会信用代码' in data_rule) or ('社会信用代码' in data_rule) or ('creditcode' in hint) or ('uscc' in hint):
                        ll.extend(_ensure_uscc_format_items(value))
                        continue
                    if ('车牌' in data_rule) or ('车牌号' in data_rule) or ('plate' in hint) or ('licenseplate' in hint) or ('license_plate' in hint):
                        ll.extend(_ensure_plate_format_items(value))
                        continue
                    if ('验证码' in data_rule) or ('code' in hint) or ('verification' in hint) or ('verify' in hint):
                        ll.extend(_ensure_verification_code_format_items(value))
                        continue
                    if ('安全码' in data_rule) or ('cvv' in hint) or ('cvc' in hint) or ('security' in hint):
                        ll.extend(_ensure_cvv_format_items(value))
                        continue
                    if ('支付密码' in data_rule) or ('交易密码' in data_rule) or ('付款密码' in data_rule) or ('paypwd' in hint) or ('paypass' in hint) or ('payment' in hint and 'password' in hint):
                        ll.extend(_ensure_paypwd_format_items(value))
                        continue
                    n_digits = _parse_n_digits_rule(data_rule)
                    if n_digits is not None:
                        ll.extend(_ensure_n_digits_format_items(value, n_digits))
                        continue
                    comp = _parse_numeric_compare_rule(data_rule)
                    if comp is not None:
                        ll.extend(_ensure_numeric_compare_format_items(value, comp))
                        continue
                if rid == 'length' and str(value.get('length', '')).strip():
                    try:
                        L = int(value.get('length', ''))
                    except Exception:
                        L = 0
                    data_rule = str(value.get('dataRule', '') or '')
                    hint = data_rule.lower()
                    rng_vr = _parse_value_range(value.get('valueRange', ''))
                    rng_dr = _parse_numeric_range(data_rule)
                    rng_for_len = rng_vr if rng_vr is not None else rng_dr
                    field_type = str(value.get('type', '') or '').lower()

                    def _digits_seed(n: int) -> str:
                        if n <= 0:
                            return ""
                        if n == 1:
                            return str(random.randint(0, 9))
                        return str(random.randint(1, 9)) + ''.join(str(random.randint(0, 9)) for _ in range(n - 1))

                    def _pick_int_string_by_len(n: int, rng) -> str:
                        if n <= 0:
                            return ""
                        lo_len = 0 if n == 1 else (10 ** (n - 1))
                        hi_len = (10 ** n) - 1
                        lo = lo_len
                        hi = hi_len
                        if rng is not None:
                            lo = max(lo, int(math.ceil(float(rng[0]))))
                            hi = min(hi, int(math.floor(float(rng[1]))))
                        if lo <= hi:
                            return str(random.randint(lo, hi))
                        return _digits_seed(n)

                    def _pick_string_seed_by_type(n: int) -> str:
                        if n <= 0:
                            return ""
                        if ('int' in field_type) or (('number' in field_type) and ('整数' in data_rule)):
                            return _pick_int_string_by_len(n, rng_for_len)
                        if any(k in field_type for k in ['double', 'float', 'decimal', 'number']):
                            return _digits_seed(n)
                        if 'bool' in field_type:
                            if n <= 4:
                                return mirror_pad_string("true", n)
                            return mirror_pad_string("false", n)
                        base = str(_sample_valid_non_empty_value(value))
                        if not base:
                            base = "A"
                        return mirror_pad_string(base, n)

                    if L == 11 and (('手机' in data_rule) or ('手机号' in data_rule) or ('mobile' in hint) or ('phone' in hint) or ('tel' in hint)):
                        base = _generate_phone_number()
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L > 0 and _parse_numeric_compare_rule(data_rule) is not None:
                        base = _generate_int_by_numeric_rule_for_length(_parse_numeric_compare_rule(data_rule), L)
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif _parse_n_digits_rule(data_rule) == L:
                        if L <= 1:
                            raise ValueError("N位数字规则要求 N>1")
                        base = _generate_digits(L)
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L == 3 and (('状态码' in data_rule) or ('返回码' in data_rule) or ('status code' in hint) or ('http' in hint and 'code' in hint)):
                        base = _generate_http_status_code()
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L == 6 and (('邮政编码' in data_rule) or ('postcode' in hint) or ('postal code' in hint) or ('zip' in hint) or ('zipcode' in hint)):
                        base = _generate_postcode_cn()
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L in (1, 2, 3) and (('年龄' in data_rule) or ('age' in hint)):
                        base = _generate_age(L)
                        s_eq = base
                        s_less = base[:-1]
                        if L == 1:
                            s_more = _generate_age(2)
                        elif L == 2:
                            s_more = _generate_age(3)
                        else:
                            s_more = base + str(random.randint(0, 9))
                    elif L == 8 and ('yyyymmdd' in hint):
                        base = _generate_yyyymmdd()
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L == 18 and (('身份证' in data_rule) or ('idcard' in hint) or ('id_card' in hint) or ('sfzh' in hint)):
                        base = _generate_id_card_number()
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L == 18 and (('统一社会信用代码' in data_rule) or ('社会信用代码' in data_rule) or ('creditcode' in hint) or ('uscc' in hint)):
                        base = _generate_uscc()
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + "A"
                    elif L == 7 and (('车牌' in data_rule) or ('车牌号' in data_rule) or ('plate' in hint) or ('licenseplate' in hint) or ('license_plate' in hint)):
                        base = _generate_plate_number()
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + "A"
                    elif L in (2, 4, 6) and (('地区代码' in data_rule) or ('行政区划' in data_rule) or ('area code' in hint) or ('areacode' in hint) or ('region code' in hint)):
                        base = _generate_region_code(L)
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L > 0 and (('安全码' in data_rule) or ('cvv' in hint) or ('cvc' in hint)):
                        base = _generate_digits(L)
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L > 0 and (('支付密码' in data_rule) or ('交易密码' in data_rule) or ('付款密码' in data_rule) or ('paypwd' in hint) or ('paypass' in hint)):
                        base = _generate_digits(L)
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L > 0 and (('验证码' in data_rule) or ('code' in hint) or ('verification' in hint) or ('verify' in hint)):
                        base = _generate_digits(L)
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + str(random.randint(0, 9))
                    elif L > 0 and (('邮箱' in data_rule) or ('电子邮箱' in data_rule) or ('邮箱地址' in data_rule) or ('email' in hint) or ('mail' in hint)):
                        base = _generate_email(L)
                        s_eq = base
                        s_less = base[:-1]
                        s_more = base + "a"
                    else:
                        if L > 0:
                            s_eq = _pick_string_seed_by_type(L)
                            s_less = _pick_string_seed_by_type(max(L - 1, 0))
                            s_more = _pick_string_seed_by_type(L + 1)
                        else:
                            s_eq = ""
                            s_less = ""
                            s_more = _pick_string_seed_by_type(1)
                    items = [
                        {"ruleDesc": f"长度等于{L}", "testCase": s_eq, "expectedResult": "正确"},
                        {"ruleDesc": f"长度小于{L}", "testCase": s_less, "expectedResult": "错误"},
                        {"ruleDesc": f"长度大于{L}", "testCase": s_more, "expectedResult": "错误"},
                    ]
                    ll.extend(items[:max(cnt, 3)])
                    continue
                if rid == 'missing_field':
                    ll.extend(_ensure_missing_field_items(rule, value, []))
                    continue
                if rid == 'empty':
                    ll.extend(_ensure_empty_rule_items(rule, value, []))
                    continue
                if rid == 'special_chars':
                    length_val = str(value.get('length', '')).strip()
                    try:
                        L = int(length_val) if length_val else 0
                    except Exception:
                        L = 0
                    n = L if L > 0 else 8
                    seed_ok = "Ab12CD34EF"
                    ok_val = (seed_ok * ((n // len(seed_ok)) + 1))[:n] if n > 0 else "A"
                    if n <= 1:
                        bad_val = "@"
                    else:
                        bad_val = ok_val[:-1] + "@"
                    items = [
                        {"ruleDesc": "特殊字符检查，无特殊字符", "testCase": ok_val, "expectedResult": "正确"},
                        {"ruleDesc": "特殊字符检查，有特殊字符", "testCase": bad_val, "expectedResult": "错误"},
                    ]
                    ll.extend(items[:max(cnt, 2)])
                    continue
                if rid == 'range' and cnt <= 0:
                    cnt = 6
                if cnt <= 0:
                    continue
                # 枚举值检查
                if rid == 'enum':
                    field_type = str(value.get('type', '')).lower()
                    enum_list = _parse_enum_list(value.get('enumValue', ''))
                    pick_enum = random.choice(enum_list) if enum_list else ''
                    if 'int' in field_type and enum_list:
                        try:
                            base = int(float(pick_enum))
                        except Exception:
                            base = 1
                        ok_val = base
                        bad_val = base + 1
                        enum_str_set = set(enum_list)
                        if str(bad_val) in enum_str_set:
                            bad_val = base - 1
                        from_items = [
                            {"ruleDesc": "枚举值检查-枚举外", "testCase": bad_val, "expectedResult": "错误"},
                            {"ruleDesc": "枚举值检查-枚举内", "testCase": ok_val, "expectedResult": "正确"},
                        ]
                    elif (('double' in field_type) or ('float' in field_type) or ('decimal' in field_type)) and enum_list:
                        base_str = pick_enum
                        try:
                            base = float(base_str)
                        except Exception:
                            base = 1.23
                        if '.' in base_str:
                            scale = len(base_str.split('.')[-1])
                            step = 10 ** (-scale)
                            bad = base + step
                            bad_str = f"{bad:.{scale}f}"
                        else:
                            bad = base + 1
                            bad_str = str(int(bad))
                        if bad_str in enum_list:
                            if '.' in base_str:
                                bad = base - step
                                bad_str = f"{bad:.{scale}f}"
                            else:
                                bad = base - 1
                                bad_str = str(int(bad))
                        from_items = [
                            {"ruleDesc": "枚举值检查-枚举外", "testCase": bad_str, "expectedResult": "错误"},
                            {"ruleDesc": "枚举值检查-枚举内", "testCase": base_str, "expectedResult": "正确"},
                        ]
                    else:
                        from_items = [
                            {"ruleDesc": "枚举值检查-枚举外", "testCase": (lambda ev=value.get('enumValue',''): (ev.split(',')[0].strip() + "_X") if ev else "X")(), "expectedResult": "错误"},
                            {"ruleDesc": "枚举值检查-枚举内", "testCase": (random.choice(enum_list) if enum_list else "value"), "expectedResult": "正确"},
                        ]
                    ll.extend(from_items[:max(cnt, 2)])
                    continue
                # 无效值检查：整数字段按规则生成一正一错
                if rid == 'invalid_value':
                    field_type = str(value.get('type', '')).lower()
                    if 'int' in field_type:
                        enum_list = _parse_enum_list(value.get('enumValue', ''))
                        data_rule = value.get('dataRule', '')
                        rng = _parse_numeric_range(data_rule)
                        if enum_list:
                            try:
                                ok_val = int(enum_list[0])
                            except Exception:
                                ok_val = 1
                        elif rng is not None:
                            low, high = rng
                            ok_val = int(low) if low == high else int((low + high) / 2)
                        else:
                            ok_val = 1
                        items = [
                            {"ruleDesc": "无效值检查-正确样例", "testCase": ok_val, "expectedResult": "正确"},
                        ]
                        if enum_list:
                            try:
                                base = int(enum_list[0])
                            except Exception:
                                base = ok_val
                            bad = base + 1
                            enum_str_set = set(enum_list)
                            if str(bad) in enum_str_set:
                                bad = base - 1
                        elif rng is not None:
                            low, high = rng
                            bad = int(high + 1)
                        else:
                            bad = "abc"
                        items.append({"ruleDesc": "无效值检查-错误样例", "testCase": bad, "expectedResult": "错误"})
                        ll.extend(_ensure_invalid_value_extras(value, items))
                        continue
                    if ('double' in field_type) or ('float' in field_type) or ('decimal' in field_type):
                        enum_list = _parse_enum_list(value.get('enumValue', ''))
                        data_rule = value.get('dataRule', '')
                        rng = _parse_numeric_range(data_rule)
                        if enum_list:
                            try:
                                ok_val = float(enum_list[0])
                            except Exception:
                                ok_val = 1.23
                        elif rng is not None:
                            low, high = rng
                            ok_val = low
                        else:
                            ok_val = 1.23
                        scale = _parse_decimal_scale(data_rule)
                        if scale:
                            fmt = "{:." + str(scale) + "f}"
                            ok_val = float(fmt.format(ok_val))
                        items = [
                            {"ruleDesc": "无效值检查-正确样例", "testCase": ok_val, "expectedResult": "正确"},
                        ]
                        if enum_list:
                            try:
                                base = float(enum_list[0])
                            except Exception:
                                base = ok_val
                            bad = base + 0.01
                            enum_str_set = set(enum_list)
                            if str(bad) in enum_str_set:
                                bad = base - 0.01
                        elif rng is not None:
                            low, high = rng
                            bad = high + (high - low) * 0.1
                        else:
                            bad = "abc"
                        items.append({"ruleDesc": "无效值检查-错误样例", "testCase": bad, "expectedResult": "错误"})
                        ll.extend(_ensure_invalid_value_extras(value, items))
                        continue
                    if 'bool' in field_type:
                        required_flag = str(value.get('required', '')).strip().lower() in ['true', '1', 'yes', 'y', '是']
                        items = []
                        if required_flag:
                            items.append({"ruleDesc": "无效值检查-空值", "testCase": "", "expectedResult": "错误"})
                        items.append({"ruleDesc": "无效值检查-类型不符", "testCase": "abc", "expectedResult": "错误"})
                        if not items:
                            continue
                        ll.extend(_ensure_invalid_value_extras(value, items))
                        continue
                    if ('string' in field_type) or ('char' in field_type):
                        enum_list = _parse_enum_list(value.get('enumValue', ''))
                        data_rule = str(value.get('dataRule', '') or '').strip()
                        if enum_list:
                            ok_val = random.choice(enum_list)
                        elif data_rule:
                            ok_val = _generate_value_by_rule(data_rule)
                            if not _satisfy_data_rule(ok_val, data_rule):
                                ok_val = _sample_valid_non_empty_value(value)
                        else:
                            ok_val = _sample_valid_non_empty_value(value)
                        if not isinstance(ok_val, str):
                            ok_val = str(ok_val)

                        items = [{"ruleDesc": "无效值检查-正确样例", "testCase": ok_val, "expectedResult": "正确"}]

                        if enum_list:
                            bad = _gen_invalid_value_not_in_enum(enum_list, field_type)
                            if bad is None:
                                bad = "invalid"
                        elif data_rule:
                            bad = _gen_invalid_value_by_rule(value)
                            if bad is None:
                                bad = "invalid"
                        else:
                            bad = "invalid"
                        if not isinstance(bad, str):
                            bad = str(bad)
                        items.append({"ruleDesc": "无效值检查-错误样例", "testCase": bad, "expectedResult": "错误"})
                        ll.extend(_ensure_invalid_value_extras(value, items))
                        continue
                # 数值边界检查：整数字段生成边界及邻近值
                field_type = str(value.get('type', '')).lower()
                if rid == 'range' and not any(t in field_type for t in ['int', 'double', 'float', 'decimal', 'number']):
                    continue
                if rid == 'range' and (('int' in field_type) or (('number' in field_type) and ('整数' in str(value.get('dataRule', '') or '')))):
                    rng = _parse_value_range(value.get('valueRange', '')) or _parse_numeric_range(value.get('dataRule', ''))
                    if rng is None:
                        enum_rng = _parse_enum_numeric_range(_parse_enum_list(value.get('enumValue', '')), as_int=True)
                        if enum_rng is not None:
                            low_e, high_e = enum_rng
                            value['valueRange'] = json.dumps([int(low_e), int(high_e)], ensure_ascii=False)
                            rng = _parse_value_range(value.get('valueRange', ''))
                    if rng is not None:
                        low, high = rng
                        low_i, high_i = int(low), int(high)
                        vals = [low_i - 1, low_i, low_i + 1, high_i - 1, high_i, high_i + 1]
                        items = []
                        for v in vals:
                            er = "正确" if low_i <= v <= high_i else "错误"
                            items.append({"ruleDesc": "数值边界检查", "testCase": v, "expectedResult": er})
                        use_cnt = cnt if cnt > 0 else len(items)
                        ll.extend(items[:use_cnt])
                        continue
                if rid == 'range' and (('double' in field_type) or ('float' in field_type) or ('decimal' in field_type) or ('number' in field_type)):
                    data_rule = value.get('dataRule', '')
                    rng = _parse_value_range(value.get('valueRange', '')) or _parse_numeric_range(data_rule)
                    scale = _parse_decimal_scale(data_rule)
                    if rng is None:
                        enum_rng = _parse_enum_numeric_range(_parse_enum_list(value.get('enumValue', '')), as_int=False)
                        if enum_rng is not None:
                            low_e, high_e = enum_rng
                            value['valueRange'] = json.dumps([int(low_e), int(high_e)], ensure_ascii=False)
                            rng = _parse_value_range(value.get('valueRange', ''))
                    if rng is not None:
                        low, high = rng
                        if scale:
                            step = 10 ** (-scale)
                            dec = scale
                        else:
                            def _decimals(x: float) -> int:
                                s = str(x)
                                if 'e' in s or 'E' in s:
                                    s = f"{x:.15f}".rstrip('0').rstrip('.')
                                if '.' in s:
                                    return len(s.split('.')[1])
                                return 0
                            dec = max(_decimals(low), _decimals(high))
                            step = 10 ** (-dec) if dec > 0 else 1.0
                        vals = [low - step, low, low + step, high - step, high, high + step]
                        if scale:
                            fmt = "{:." + str(scale) + "f}"
                            vals = [float(fmt.format(v)) for v in vals]
                        elif dec > 0:
                            fmt = "{:." + str(dec) + "f}"
                            vals = [float(fmt.format(v)) for v in vals]
                        items = []
                        for v in vals:
                            er = "正确" if (low <= v <= high) else "错误"
                            items.append({"ruleDesc": "数值边界检查", "testCase": v, "expectedResult": er})
                        use_cnt = cnt if cnt > 0 else len(items)
                        ll.extend(items[:use_cnt])
                    elif scale:
                        base_more = random.uniform(0.1, 10.0)
                        base_eq = random.uniform(0.1, 10.0)
                        base_less = random.uniform(0.1, 10.0)
                        more_factor = 10 ** (scale + 1)
                        more_num = random.randint(1, 9)
                        more_val = base_more + more_num / more_factor
                        equal_factor = 10 ** scale
                        equal_num = random.randint(1, 9)
                        equal_val = base_eq + equal_num / equal_factor
                        if scale > 1:
                            less_factor = 10 ** (scale - 1)
                            less_num = random.randint(1, 9)
                            less_val = base_less + less_num / less_factor
                        else:
                            less_val = base_less + random.randint(1, 9)
                        fmt_more = "{:." + str(scale + 1) + "f}"
                        fmt_eq = "{:." + str(scale) + "f}"
                        fmt_less = "{:." + str(max(scale - 1, 0)) + "f}"
                        s_more = fmt_more.format(more_val)
                        if "." in s_more and s_more[-1] == "0":
                            more_val += 1 / more_factor
                        s_eq = fmt_eq.format(equal_val)
                        if "." in s_eq and s_eq[-1] == "0":
                            equal_val += 1 / equal_factor
                        if scale > 1:
                            s_less = fmt_less.format(less_val)
                            if "." in s_less and s_less[-1] == "0":
                                less_val += 1 / less_factor
                        label_more = _format_decimal_scale_label(scale + 1, data_rule)
                        label_eq = _format_decimal_scale_label(scale, data_rule)
                        label_less = _format_decimal_scale_label(max(scale - 1, 0), data_rule)
                        items = [
                            {"ruleDesc": f"数值边界检查，小数点后{label_more}位", "testCase": float(fmt_more.format(more_val)), "expectedResult": "错误"},
                            {"ruleDesc": f"数值边界检查，小数点后{label_eq}位", "testCase": float(fmt_eq.format(equal_val)), "expectedResult": "正确"},
                            {"ruleDesc": f"数值边界检查，小数点后{label_less}位", "testCase": float(fmt_less.format(less_val)), "expectedResult": "错误"},
                        ]
                        use_cnt = cnt if cnt > 0 else len(items)
                        ll.extend(items[:use_cnt])
                    continue
                extra_instr = _build_rule_instruction(rule, value)
                content = message_inference_query.format(data_in) + "\n" + extra_instr
                messages = message_inference_messages + [{"role":"user","content": content}]
                try:
                    arr = _call_llm_json(
                        "MessageInference",
                        make_message_inference_schema(),
                        messages,
                        temperature=0.3,
                    )
                except Exception as e:
                    rid = str(rule.get('id', ''))
                    emsg = str(e)
                    if "JSON decode error" in emsg:
                        field_failures.append(f"rule={rid}, {emsg}")
                        logger.error("[GenerateMessage] 测试报文JSON解析失败(rid=%s): %s", rid, emsg)
                        continue
                    logger.error("[GenerateMessage] 测试报文LLM调用失败(rid=%s): %s", rid, emsg)
                    raise RuntimeError(f"{field_tag}, rule={rid}, LLM API error: {emsg}")

                try:
                    if not isinstance(arr, list):
                        raise ValueError("返回结果不是数组")
                    arr = _normalize_llm_items(arr)
                    # 规则专用后处理/兜底
                    rid = str(rule.get('id', ''))
                    if rid == 'type':
                        arr = _ensure_type_rule_items(rule, value, arr)
                    elif rid == 'empty':
                        arr = _ensure_empty_rule_items(rule, value, arr)
                    elif rid == 'missing_field':
                        arr = _ensure_missing_field_items(rule, value, arr)
                    elif rid == 'invalid_value':
                        arr = _ensure_invalid_value_extras(value, arr)
                    else:
                        arr = _dedupe_items(arr)[:cnt]
                    try:
                        logger.info("[GenerateMessage] 测试报文生成结果(rid=%s): %s", rid, json.dumps(arr, ensure_ascii=False))
                    except Exception:
                        logger.info("[GenerateMessage] 测试报文生成结果(rid=%s, raw): %s", rid, str(arr))
                    ll.extend(arr)
                except Exception as e:
                    # 解析失败：按规则兜底
                    rid = str(rule.get('id', ''))
                    field_failures.append(f"rule={rid}, JSON decode error: {str(e)}")
                    if rid == 'type':
                        fallback_arr = _ensure_type_rule_items(rule, value, [])
                    elif rid == 'empty':
                        fallback_arr = _ensure_empty_rule_items(rule, value, [])
                    elif rid == 'missing_field':
                        fallback_arr = _ensure_missing_field_items(rule, value, [])
                    elif rid == 'invalid_value':
                        fallback_arr = _ensure_invalid_value_extras(value, [])
                    else:
                        fallback_arr = []
                    if fallback_arr:
                        try:
                            logger.info("[GenerateMessage] 测试报文生成结果(rid=%s, fallback): %s", rid, json.dumps(fallback_arr, ensure_ascii=False))
                        except Exception:
                            logger.info("[GenerateMessage] 测试报文生成结果(rid=%s, fallback raw): %s", rid, str(fallback_arr))
                        ll.extend(fallback_arr)
            if matched_rules and (not ll) and field_failures:
                raise RuntimeError(f"{field_tag}, " + "; ".join(field_failures))
        else:
            # array/object：不做其它规则生成，避免走 LLM 解析
            ft_raw = str(value.get('type', '') or '')
            ft = ft_raw.lower()
            if ft in ['array', 'object'] or ('数组' in ft_raw):
                ll = []
            else:
            # 未命中规则：回退一次性生成
                messages = message_inference_messages + [{"role":"user","content":message_inference_query.format(data_in)}]
                try:
                    ll = _call_llm_json(
                        "MessageInference",
                        make_message_inference_schema(),
                        messages,
                        temperature=0.8,
                    )
                except Exception as e:
                    emsg = str(e)
                    if "JSON decode error" in emsg:
                        raise RuntimeError(f"{field_tag}, rule=no_match, {emsg}")
                    logger.error("[GenerateMessage] 测试报文LLM调用失败(无规则): %s", emsg)
                    raise RuntimeError(f"{field_tag}, rule=no_match, LLM API error: {emsg}")
                try:
                    if not isinstance(ll, list):
                        raise ValueError("返回结果不是数组")
                    ll = _normalize_llm_items(ll)
                    try:
                        logger.info("[GenerateMessage] 测试报文生成结果(无规则): %s", json.dumps(ll, ensure_ascii=False))
                    except Exception:
                        logger.info("[GenerateMessage] 测试报文生成结果(无规则 raw): %s", str(ll))
                except Exception as e:
                    raise RuntimeError(f"{field_tag}, rule=no_match, JSON decode error: {str(e)}")

        for ii in ll:
            # 验证码随机化（在type_check之前，避免期望被错误设置）
            ii = _randomize_code_if_needed(ii, value)
            # 格式、类型、长度等校验与期望纠偏
            ii = type_check(ii,value)
            # 结果组合
            js = cop_result(value['fieldName'], copy.deepcopy(true_json), ii, value.get('interfaceId'))
            result_list.append(js)
            # 在最终结果处记录日志，避免打印超长的 LLM 原始响应
            try:
                logger.info("[GenerateMessage] 测试报文最终结果: %s", json.dumps(js, ensure_ascii=False))
            except Exception:
                logger.info("[GenerateMessage] 测试报文最终结果(raw): %s", str(js))

    return result_list

#字符串镜像填充
def mirror_pad_string(s, n):
    s = str(s)
    if n is None:
        return s
    if len(s) == 0:
        return s
    k = len(s)
    if k >= n:
        return s[:n]
    else:
        mirror = s[::-1]
        while len(s) < n:
            s += mirror
        return s[:n]


def fun_sigle_length(ruleDesc ,testcase ,input_length):
    """长度检查调整：统一收敛到“边界值 / 边界值+1 / 边界值-1”"""
    input_length = int(input_length)
    # 小于边界：严格生成为 length-1（最小不小于0）
    if '小于{}'.format(input_length) in ruleDesc:
        target_len = max(input_length - 1, 0)
        testcase = mirror_pad_string(testcase, target_len)
    # 等于边界：严格生成为 length
    elif '等于{}'.format(input_length) in ruleDesc:
        testcase = mirror_pad_string(testcase, input_length)
    # 大于边界：严格生成为 length+1（不再只判断 “<= 边界”）
    elif '大于{}'.format(input_length) in ruleDesc:
        testcase = mirror_pad_string(testcase, input_length + 1)
    # 文案为“长度为N”这类规则
    else:
        m = re.search(r'长度为(\d+)$', ruleDesc)
        if m:
            testcase = mirror_pad_string(testcase, int(m.groups()[0]))

    return testcase

