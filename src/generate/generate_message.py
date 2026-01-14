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

# ---- LLM call limits (avoid long generations / hanging) ----
# Can be overridden by env vars without code changes.
def _env_int(name: str, default: int) -> int:
    try:
        v = os.getenv(name, "")
        return int(str(v).strip()) if str(v).strip() else int(default)
    except Exception:
        return int(default)


LLM_TIMEOUT_SECONDS = _env_int("LLM_TIMEOUT_SECONDS", 10)
LLM_MAX_TOKENS_TRUE = _env_int("LLM_MAX_TOKENS_TRUE", 128)
LLM_MAX_TOKENS_INFERENCE = _env_int("LLM_MAX_TOKENS_INFERENCE", 384)


# header = {'Content-Type': 'application/json'}
header = {'Content-Type': 'application/json',
          'Authorization': f'Bearer {API_KEY}'
        }
fieldlist = ['fieldChn', 'fieldName', 'type', 'length', 'required', 'fieldDesc', 'dataRule', 'pointRule', 'enumValue', 'valueRange', 'interfaceId']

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
        if "$$$RECURSION_LIMIT_EXCEEDED$$$" in str(tc):
            continue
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


def _parse_enum_list(enum_raw: str) -> List[str]:
    enum_raw = enum_raw or ""
    return [e.strip() for e in str(enum_raw).split(",") if e and str(e).strip()]


def _parse_value_range(vr: str):
    vr = vr or ""
    if not isinstance(vr, str) or not vr.strip():
        return None
    try:
        obj = json.loads(vr)
    except Exception:
        return None
    if not isinstance(obj, list) or len(obj) != 2:
        return None
    a, b = obj[0], obj[1]
    if not isinstance(a, int) or not isinstance(b, int):
        return None
    a = float(a)
    b = float(b)
    return (a, b) if a <= b else (b, a)


def _build_rule_instruction(rule: Dict[str, Any], value: Dict[str, Any]) -> str:
    """Extra instruction appended to prompt to make output controllable."""
    rid = str(rule.get("id", ""))
    cnt = int(rule.get("count", 0) or 0)
    display = str(rule.get("display", ""))
    length_val = value.get("length", "")
    data_rule = value.get("dataRule", "")
    enum_val = value.get("enumValue", "")

    extra = f"仅针对规则“{display}”生成，严格返回{cnt}条。正确样例必须满足该规则；错误样例必须违反该规则。"
    if rid == "enum" and str(enum_val).strip():
        extra += f" 若提供枚举值({enum_val})，需包含1条“枚举外”和1条“枚举内”。"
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
    if rid == "format" and str(data_rule).strip():
        extra += f" 数据格式要求：{data_rule}。"
    if rid == "missing_field":
        extra += " 其中错误样例请将该字段从请求JSON中移除。"
    if rid == "empty":
        extra += " 至少包含空字符串与null。"
    return extra


def _satisfy_length(s: Any, length_val: str) -> bool:
    try:
        L = int(str(length_val).strip())
        if L <= 0:
            return True
        return len(str(s)) <= L
    except Exception:
        return True


def _parse_decimal_scale(rule: str):
    text = str(rule or "")
    m = re.search(r"小数点后(\d+)位", text)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    m = re.search(r"小数点后([一二三四五六七八九十两]+)位", text)
    if m:
        cn = m.group(1)
        mapping = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "两": 2}
        return mapping.get(cn)
    m = re.search(r"保留(\d+)位", text)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    m = re.search(r"保留([一二三四五六七八九十两]+)位", text)
    if m:
        cn = m.group(1)
        mapping = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10, "两": 2}
        return mapping.get(cn)
    return None


def _format_decimal_scale_label(n: int, rule: str) -> str:
    n = max(int(n or 0), 0)
    txt = str(rule or "")
    use_cn = bool(re.search(r"小数点后([一二三四五六七八九十两]+)位", txt) or re.search(r"保留([一二三四五六七八九十两]+)位", txt))
    if not use_cn:
        return str(n)
    if n == 2:
        return "两"
    mapping = {0: "零", 1: "一", 2: "两", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}
    return mapping.get(n, str(n))


def _is_empty_value(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, (list, dict)):
        return len(v) == 0
    s = str(v).strip()
    return s == "" or s.lower() == "null"


def _has_special_characters(s: Any) -> bool:
    if s is None:
        return False
    return re.search(r"[^0-9a-zA-Z]", str(s)) is not None


def _is_special_format_field(field_name: str, data_rule: str = "") -> bool:
    txt_cn = f"{field_name or ''}{data_rule or ''}"
    txt_en = f"{(field_name or '').lower()}{(data_rule or '').lower()}"
    specials_cn = ["身份证", "手机", "手机号", "邮箱", "电子邮箱", "邮箱地址", "统一社会信用代码", "社会信用代码", "车牌", "车牌号", "验证码", "短信验证码", "邮箱验证码", "安全码", "CVV", "CVC", "支付密码", "交易密码", "付款密码"]
    specials_en = ["mobile", "phone", "tel", "email", "mail", "idcard", "id_card", "sfzh", "creditcode", "uscc", "plate", "licenseplate", "license_plate", "code", "verification", "verify", "cvv", "cvc", "security", "payment", "paypwd", "paypass"]
    if any(k in txt_cn for k in specials_cn):
        return True
    if any(k in txt_en for k in specials_en):
        return True
    return False


def _satisfy_format_by_field(field_hint: str, s: Any) -> bool:
    t = str(s or "")
    hint_cn = str(field_hint or "")
    hint_en = str(field_hint or "").lower()
    if ("身份证" in hint_cn) or ("idcard" in hint_en) or ("id_card" in hint_en) or ("sfzh" in hint_en):
        return re.fullmatch(r"\d{17}[\dXx]", t) is not None
    if ("手机" in hint_cn) or ("手机号" in hint_cn) or ("mobile" in hint_en) or ("phone" in hint_en) or ("tel" in hint_en):
        return re.fullmatch(r"(13[0-9]|14[5-9]|15[0-35-9]|16[2567]|17[0-8]|18[0-9]|19[0-9])\d{8}", t) is not None
    if ("邮箱" in hint_cn) or ("电子邮箱" in hint_cn) or ("邮箱地址" in hint_cn) or ("email" in hint_en) or ("mail" in hint_en):
        return re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", t) is not None
    if ("统一社会信用代码" in hint_cn) or ("社会信用代码" in hint_cn) or ("creditcode" in hint_en) or ("uscc" in hint_en):
        return re.fullmatch(r"[0-9A-Z]{18}", t) is not None
    if ("车牌" in hint_cn) or ("车牌号" in hint_cn) or ("plate" in hint_en) or ("licenseplate" in hint_en) or ("license_plate" in hint_en):
        return re.fullmatch(r"[\u4e00-\u9fa5][A-Z][A-Z0-9]{5}", t) is not None
    if ("验证码" in hint_cn) or ("code" in hint_en) or ("verification" in hint_en) or ("verify" in hint_en):
        if not t.isdigit():
            return False
        m = re.search(r"(\d+)位", hint_cn + hint_en)
        if m:
            return len(t) == int(m.group(1))
        return 4 <= len(t) <= 8
    if ("安全码" in hint_cn) or ("cvv" in hint_en) or ("cvc" in hint_en) or ("security" in hint_en):
        return t.isdigit() and (len(t) == 3 or len(t) == 4)
    if ("支付密码" in hint_cn) or ("交易密码" in hint_cn) or ("付款密码" in hint_cn) or (("payment" in hint_en) and ("password" in hint_en)) or ("paypwd" in hint_en) or ("paypass" in hint_en):
        return t.isdigit() and len(t) == 6
    return True


def _satisfy_data_rule(s: Any, rule: str) -> bool:
    rule = (rule or "").strip()
    if not rule:
        return True
    s = str(s)
    rng = _parse_numeric_range(rule)
    if rng is not None:
        try:
            v = float(s)
        except Exception:
            return False
        low, high = rng
        return low <= v <= high
    if ("8位" in rule and ("字母" in rule and "数字" in rule)) or ("8位随机字母+数字" in rule):
        if len(s) != 8:
            return False
        if not s.isalnum():
            return False
        has_alpha = any(c.isalpha() for c in s)
        has_digit = any(c.isdigit() for c in s)
        return has_alpha and has_digit
    return True


def _generate_value_by_rule(rule: str) -> str:
    rule = (rule or "").strip()
    if ("8位" in rule and ("字母" in rule and "数字" in rule)) or ("8位随机字母+数字" in rule):
        return "A1B2C3D4"
    return "value123"


def _sample_non_empty_by_type(field_type: str):
    ft = str(field_type or "").strip().lower()
    if ft == "array":
        return [1]
    if ft == "object":
        return {"k": "v"}
    return "value123"


def _is_monotonic_digits(s: str) -> bool:
    if not s or (not str(s).isdigit()) or len(str(s)) < 2:
        return False
    digits = [int(c) for c in str(s)]
    return all(digits[i] <= digits[i + 1] for i in range(len(digits) - 1)) or all(digits[i] >= digits[i + 1] for i in range(len(digits) - 1))


def _randomize_code_if_needed(ii: Dict[str, Any], value: Dict[str, Any]) -> Dict[str, Any]:
    test_case = ii.get("testCase", "")
    if not isinstance(test_case, str) or not test_case.isdigit():
        return ii
    field_name = str(value.get("fieldName", "") or "").lower()
    field_desc = str(value.get("fieldDesc", "") or "").lower()
    data_rule = str(value.get("dataRule", "") or "").lower()
    is_code = (
        ("验证码" in field_name)
        or ("验证码" in field_desc)
        or ("验证码" in data_rule)
        or ("code" in field_name)
        or ("code" in field_desc)
        or ("verification" in field_desc)
        or ("安全码" in field_name)
        or ("安全码" in field_desc)
        or ("安全码" in data_rule)
        or ("cvv" in field_name)
        or ("cvv" in field_desc)
        or ("cvc" in field_name)
        or ("cvc" in field_desc)
        or ("支付密码" in field_name)
        or ("支付密码" in field_desc)
        or ("支付密码" in data_rule)
        or ("交易密码" in field_name)
        or ("交易密码" in field_desc)
        or ("交易密码" in data_rule)
        or ("付款密码" in field_name)
        or ("付款密码" in field_desc)
        or ("付款密码" in data_rule)
        or ("paypwd" in field_name)
        or ("paypwd" in field_desc)
        or ("paypass" in field_name)
        or ("paypass" in field_desc)
    )
    if is_code and _is_monotonic_digits(test_case):
        length = len(test_case)
        ii["testCase"] = "".join(str(random.randint(0, 9)) for _ in range(length))
    return ii


def _random_alnum(n: int) -> str:
    chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    return "".join(random.choice(chars) for _ in range(max(1, int(n or 1))))


def _programmatic_true_value(input_js: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Try generate a "correct" value without LLM, based on type/length/dataRule/example.
    Returns: {"fieldName": str, "pointValue": Any} or None if not handled.
    """
    try:
        field_name = str(input_js.get("fieldName", "") or "").strip()
        if not field_name:
            return None
        field_type = str(input_js.get("type", "") or "").strip().lower()
        length_val = _safe_int(input_js.get("length", ""), None)
        data_rule = str(input_js.get("dataRule", "") or "").strip()
        example = input_js.get("example", None)

        # Prefer explicit example if present (assume it's correct)
        if example not in (None, ""):
            return {"fieldName": field_name, "pointValue": example}

        # Common pattern: "8位随机字母+数字" / "8位随机字母数字"
        m = re.search(r"(\d+)\s*位.*随机.*(?:字母\+?数字|字母数字|数字\+?字母|数字字母)", data_rule)
        if m:
            n = int(m.group(1))
            return {"fieldName": field_name, "pointValue": _random_alnum(n)}

        # Random digits: "8位随机数字"
        m = re.search(r"(\d+)\s*位.*随机.*数字", data_rule)
        if m:
            n = int(m.group(1))
            digits = "".join(random.choice("0123456789") for _ in range(max(1, n)))
            if "int" in field_type or _is_numeric_type(input_js):
                try:
                    return {"fieldName": field_name, "pointValue": int(digits)}
                except Exception:
                    return {"fieldName": field_name, "pointValue": digits}
            return {"fieldName": field_name, "pointValue": digits}

        # Numeric range: "1到100"
        if _is_numeric_type(input_js):
            rng = _parse_numeric_range(data_rule)
            if rng is not None:
                low, high = rng
                if _is_int_type(input_js):
                    return {"fieldName": field_name, "pointValue": random.randint(int(low), int(high))}
                # float
                v = low + (high - low) * random.random()
                return {"fieldName": field_name, "pointValue": round(v, 6)}

        # Fallback by type/length
        if "string" in field_type or (not field_type and not _is_numeric_type(input_js)):
            n = 8
            if length_val and length_val > 0:
                n = min(max(1, length_val), 32)
            return {"fieldName": field_name, "pointValue": _random_alnum(n)}

        if _is_int_type(input_js):
            # generate up to `length` digits if provided
            if length_val and length_val > 0:
                n = max(1, min(length_val, 9))
                v = random.randint(10 ** (n - 1), 10 ** n - 1) if n > 1 else random.randint(0, 9)
                return {"fieldName": field_name, "pointValue": v}
            return {"fieldName": field_name, "pointValue": random.randint(0, 999999)}

        if _is_numeric_type(input_js):
            return {"fieldName": field_name, "pointValue": round(random.random() * 100, 6)}
    except Exception:
        return None
    return None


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

    if rid == "enum":
        enum_list = _parse_enum_list(value.get("enumValue", ""))
        if not enum_list:
            return None
        in_val = enum_list[0]
        if _is_numeric_type(value):
            try:
                enum_nums = [float(x) for x in enum_list]
                base = enum_nums[0]
                out_val = base + 1
                if out_val in enum_nums:
                    out_val = base - 1
                if out_val in enum_nums:
                    out_val = base + 999
                if _is_int_type(value) or ("整数" in str(value.get("dataRule", "") or "")):
                    in_val = int(float(in_val))
                    out_val = int(out_val)
                else:
                    in_val = float(in_val)
                    out_val = float(out_val)
            except Exception:
                out_val = "abc"
        else:
            out_val = f"{in_val}_X"
            if out_val in enum_list:
                out_val = f"{in_val}OUT"
        items = [
            {"ruleDesc": "枚举值检查-枚举外", "testCase": out_val, "expectedResult": "错误"},
            {"ruleDesc": "枚举值检查-枚举内", "testCase": in_val, "expectedResult": "正确"},
        ]
        return items[:cnt or len(items)]

    if rid == "invalid_value":
        enum_list = _parse_enum_list(value.get("enumValue", ""))
        ok = _programmatic_true_value(value if isinstance(value, dict) else {}) or {}
        ok_val = ok.get("pointValue", _random_alnum(8))
        if _is_required(value):
            bad_val = ""
        elif enum_list:
            bad_val = f"{enum_list[0]}_X"
            if bad_val in enum_list:
                bad_val = f"{enum_list[0]}OUT"
        elif _is_numeric_type(value):
            rng = _parse_value_range(value.get("valueRange", "")) or _parse_numeric_range(str(value.get("dataRule", "") or ""))
            if rng is not None:
                low, high = rng
                bad_val = int(high) + 1 if _is_int_type(value) else (high + 1)
            else:
                bad_val = "abc"
        else:
            bad_val = "invalid"
        items = [
            {"ruleDesc": "无效值检查-正确样例", "testCase": ok_val, "expectedResult": "正确"},
            {"ruleDesc": "无效值检查-错误样例", "testCase": bad_val, "expectedResult": "错误"},
        ]
        if _is_required(value):
            items.append({"ruleDesc": "无效值检查-空值", "testCase": "", "expectedResult": "错误"})
        if enum_list:
            out_val = f"{enum_list[0]}_X"
            if out_val in enum_list:
                out_val = f"{enum_list[0]}OUT"
            items.append({"ruleDesc": "无效值检查-不满足枚举值", "testCase": out_val, "expectedResult": "错误"})
        rng = _parse_value_range(value.get("valueRange", "")) or _parse_numeric_range(str(value.get("dataRule", "") or ""))
        if rng is not None:
            low, high = rng
            bad_rng = int(high) + 1 if _is_int_type(value) else (high + 1)
            items.append({"ruleDesc": "无效值检查-不满足数据规则", "testCase": bad_rng, "expectedResult": "错误"})
        return _dedupe_items(items)

    # range (numeric bounds) using dataRule (e.g. 1到100)
    if rid == "range" and _is_numeric_type(value):
        rng = _parse_value_range(value.get("valueRange", "")) or _parse_numeric_range(str(value.get("dataRule", "") or ""))
        scale = _parse_decimal_scale(str(value.get("dataRule", "") or ""))
        if rng is None and scale:
            base_more = random.uniform(0.1, 10.0)
            base_eq = random.uniform(0.1, 10.0)
            base_less = random.uniform(0.1, 10.0)
            more_factor = 10 ** (scale + 1)
            equal_factor = 10 ** scale
            more_val = base_more + random.randint(1, 9) / more_factor
            equal_val = base_eq + random.randint(1, 9) / equal_factor
            if scale > 1:
                less_factor = 10 ** (scale - 1)
                less_val = base_less + random.randint(1, 9) / less_factor
            else:
                less_val = base_less + random.randint(1, 9)
            fmt_more = "{:." + str(scale + 1) + "f}"
            fmt_eq = "{:." + str(scale) + "f}"
            fmt_less = "{:." + str(max(scale - 1, 0)) + "f}"
            label_more = _format_decimal_scale_label(scale + 1, str(value.get("dataRule", "") or ""))
            label_eq = _format_decimal_scale_label(scale, str(value.get("dataRule", "") or ""))
            label_less = _format_decimal_scale_label(max(scale - 1, 0), str(value.get("dataRule", "") or ""))
            items = [
                {"ruleDesc": f"数值边界检查，小数点后{label_more}位", "testCase": float(fmt_more.format(more_val)), "expectedResult": "错误"},
                {"ruleDesc": f"数值边界检查，小数点后{label_eq}位", "testCase": float(fmt_eq.format(equal_val)), "expectedResult": "正确"},
                {"ruleDesc": f"数值边界检查，小数点后{label_less}位", "testCase": float(fmt_less.format(less_val)), "expectedResult": "错误"},
            ]
            use_cnt = cnt if cnt > 0 else len(items)
            return items[:use_cnt]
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
            # float-ish
            def _decimals(x: float) -> int:
                s = str(x)
                if "e" in s or "E" in s:
                    s = f"{x:.12f}".rstrip("0").rstrip(".")
                if "." in s:
                    return len(s.split(".")[1])
                return 0

            dec = max(_decimals(low), _decimals(high))
            if scale:
                step = 10 ** (-scale)
            else:
                step = 10 ** (-dec) if dec > 0 else 0.01
            candidates = [low - step, low, low + step, high - step, high, high + step]
            if scale:
                fmt = "{:." + str(scale) + "f}"
                candidates = [float(fmt.format(v)) for v in candidates]
            for v in candidates:
                er = "正确" if (low <= v <= high) else "错误"
                items.append({"ruleDesc": "数值边界检查", "testCase": v, "expectedResult": er})
        use_cnt = cnt if cnt > 0 else len(items)
        return items[:use_cnt]

    return None


def _call_llm_json(
    schema_name: str,
    schema_obj: Dict[str, Any],
    messages: List[Dict[str, Any]],
    temperature: float = 0,
    max_tokens: Optional[int] = None,
):
    """Call LLM with json_schema response_format and parse JSON content to python object."""
    t0 = time.time()
    print(f"[GenerateMessage] LLM开始 schema={schema_name} 模型={MODEL_GENERATE_MESSAGE} url={BASE_URL} 消息数={len(messages)}")
    try:
        client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=LLM_TIMEOUT_SECONDS)
        completion = client.chat.completions.create(
            model=MODEL_GENERATE_MESSAGE,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema_obj},
            },
            messages=messages,
            stream=False,
        )
        print("===========提示词===========", messages)
        print("===========响应结果===========", completion.model_dump_json())
        rst = json.loads(completion.model_dump_json())["choices"][0]["message"]["content"]
        print(f"[GenerateMessage] LLM结束 schema={schema_name} 耗时={time.time()-t0:.3f}s")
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
def cop_result(fieldName , ture_json,inference_json, interfaceId: str = ""):
    """
    组合测试结果
    Args:
        fieldName: 字段名
        ture_json: 正确的JSON数据
        inference_json: 推理结果
    Returns:
        组合后的测试结果
    """
    
    rule_desc = str(inference_json.get("ruleDesc", "") or "")
    exp = str(inference_json.get("expectedResult", "") or "")
    test_case = inference_json.get("testCase", "")
    value_for_json = test_case
    if isinstance(test_case, str) and test_case.strip().lower() == "null":
        value_for_json = None
    final_json = {}
    if not (("字段缺失" in rule_desc) and (exp == "错误")):
        final_json[fieldName] = value_for_json
    rst = {
        "interfaceId": interfaceId,
        "fieldName" : fieldName,
        "pointValue": test_case,
        "pointResult": exp,
        "pointJson": json.dumps(final_json,ensure_ascii=False),
        # "{\"requestID\": \"SQ1234567\", \"channelNo\": \"ABCDEFGHIGKLMNOPQRRQ\", \"operator\": \"E-12345678\", \"requestTimesamp\": \"20240501123005123321\", \"userID\": \"A1b2C3d4\", \"password\": \"9e107d9d372bb6826bd81d3542a4db6996bd4a2453d18db6286bb273d9d701e996bd4a2453d18db6286bb273d9d701e996bd\", \"mode\": \"OA\"}",
        "pointRule": rule_desc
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
        ft = str((input_js or {}).get("type", "") or "").strip().lower()
        if ft in {"array", "object"}:
            fn = str((input_js or {}).get("fieldName", "") or "").strip()
            if fn:
                result[fn] = _sample_non_empty_by_type(ft)
            continue
        enum_list = _parse_enum_list((input_js or {}).get("enumValue", ""))
        if enum_list:
            fn = str((input_js or {}).get("fieldName", "") or "").strip()
            if fn:
                fieldLength = (input_js or {}).get("length", "")
                pv = enum_list[0]
                if _is_numeric_type(input_js):
                    try:
                        pv = int(float(pv)) if (_is_int_type(input_js) or ("整数" in str((input_js or {}).get("dataRule", "") or ""))) else float(pv)
                    except Exception:
                        pv = pv
                else:
                    try:
                        if fieldLength:
                            pv = str(pv)[:int(fieldLength)]
                    except Exception:
                        pv = str(pv)
                result[fn] = pv
                continue

        # Try generate true value without LLM (fast path)
        prog = _programmatic_true_value(input_js if isinstance(input_js, dict) else {})
        if isinstance(prog, dict) and prog.get("fieldName"):
            fn = str(prog.get("fieldName"))
            pv = prog.get("pointValue")
            # Apply type/length shaping similar to old logic
            fieldtype = str((input_js or {}).get("type", "") or "")
            fieldLength = (input_js or {}).get("length", "")
            if fieldtype == "String":
                try:
                    if fieldLength:
                        pv = str(pv)[:int(fieldLength)]
                except Exception:
                    pv = str(pv)
            elif fieldtype == "int":
                try:
                    pv = int(pv)
                except Exception:
                    pv = str(pv)
            result[fn] = pv
            continue

        line = [input_js.get(i, '') for i in
                 ['fieldChn','fieldName','type','length','required','fieldDesc','dataRule','pointRule']]
        data_in = '\t'.join(line[:-1])
        messages = message_true_messages + [{"role":"user","content":message_true_query.format(data_in)}]
        try:
            logger.info("[GenerateMessage] 正确值 messages=%s last=%s", len(messages), str((messages[-1] or {}).get("content", ""))[:200])
        except Exception:
            pass
        try:
            rst_js = _call_llm_json(
                "MessageTrue",
                make_message_true_schema(),
                messages,
                temperature=0,
                max_tokens=LLM_MAX_TOKENS_TRUE,
            )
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
    ii["testCase"] = ii.get("testCase", "")
    enum_list = _parse_enum_list(value.get("enumValue", ""))
    data_rule = value.get("dataRule", "")
    length_val = value.get("length", "")
    rule_desc = str(ii.get("ruleDesc", "") or "")
    is_num = _is_numeric_type(value)

    has_rule = bool(str(data_rule).strip())
    try:
        has_length = (not is_num) and (int(str(length_val).strip()) > 0)
    except Exception:
        has_length = False

    _has_length_phrase = ("长度检查" in rule_desc) or ("字符串长度检查" in rule_desc) or ("长度等于" in rule_desc) or ("长度小于" in rule_desc) or ("长度大于" in rule_desc)
    if (not is_num) and _has_length_phrase and str(length_val).strip():
        try:
            ii["testCase"] = fun_sigle_length(rule_desc, str(ii["testCase"]), int(str(length_val).strip()))
        except Exception:
            pass

    if enum_list and ("枚举" in rule_desc):
        if is_num:
            ii["expectedResult"] = "正确" if str(ii["testCase"]) in enum_list else "错误"
        else:
            ii["expectedResult"] = "正确" if str(ii["testCase"]) in enum_list else "错误"
        return ii

    ok_rule = _satisfy_data_rule(ii["testCase"], data_rule) if has_rule else True
    ok_len = _satisfy_length(ii["testCase"], length_val) if has_length else True

    fixed = False
    if ("空值检查" in rule_desc) or ("必填检查" in rule_desc):
        ii["expectedResult"] = "正确" if (not _is_empty_value(ii["testCase"])) else "错误"
        fixed = True
    elif "数据格式检查" in rule_desc:
        if _is_special_format_field(str(value.get("fieldName", "") or ""), str(data_rule or "")):
            ok_fmt = _satisfy_format_by_field(f"{value.get('fieldName','')} {data_rule}", ii["testCase"])
            ii["expectedResult"] = "正确" if (ok_rule and ok_fmt) else "错误"
        elif not str(ii.get("expectedResult", "") or "").strip():
            ii["expectedResult"] = "正确" if ok_len else "错误"
        fixed = True
    elif ("数据类型检查" in rule_desc) or ("字段类型检查" in rule_desc):
        if not str(ii.get("expectedResult", "") or "").strip():
            ii["expectedResult"] = "正确" if ("非" not in rule_desc) else "错误"
        fixed = True
    elif ("长度检查" in rule_desc) or ("字符串长度检查" in rule_desc) or ("长度等于" in rule_desc) or ("长度小于" in rule_desc) or ("长度大于" in rule_desc):
        if ("等于" in rule_desc) or ("长度为" in rule_desc):
            ii["expectedResult"] = "正确"
        elif ("小于" in rule_desc) or ("大于" in rule_desc):
            ii["expectedResult"] = "错误"
        else:
            ii["expectedResult"] = "正确" if ok_len else "错误"
        fixed = True
    elif "特殊字符检查" in rule_desc:
        ii["expectedResult"] = "错误" if _has_special_characters(ii["testCase"]) else "正确"
        fixed = True
    elif ("字段缺失" in rule_desc) or ("字段存在" in rule_desc):
        if "字段存在" in rule_desc:
            ii["expectedResult"] = "正确"
        elif "字段缺失" in rule_desc:
            ii["expectedResult"] = "错误"
        fixed = True
    elif "无效值检查" in rule_desc:
        if not str(ii.get("expectedResult", "") or "").strip():
            ii["expectedResult"] = "错误"
        fixed = True
    elif "数值边界检查" in rule_desc:
        rng = _parse_value_range(value.get("valueRange", "")) or _parse_numeric_range(str(data_rule or ""))
        if rng is not None:
            try:
                v = float(ii["testCase"])
                low, high = rng
                ii["expectedResult"] = "正确" if (low <= v <= high) else "错误"
                ii["testCase"] = int(v) if _is_int_type(value) else v
            except Exception:
                ii["expectedResult"] = "错误"
            fixed = True
    elif ("枚举" in rule_desc) and enum_list:
        ii["expectedResult"] = "正确" if str(ii["testCase"]) in enum_list else "错误"
        fixed = True

    if not fixed:
        if has_rule and has_length:
            ii["expectedResult"] = "正确" if (ok_rule and ok_len) else "错误"
        elif has_rule and (not has_length):
            ii["expectedResult"] = "正确" if ok_rule else "错误"
        elif (not has_rule) and has_length:
            ii["expectedResult"] = "正确" if ok_len else "错误"
        else:
            ii["expectedResult"] = "正确"

    if (not is_num) and value.get("length", 0):
        try:
            if has_length and (len(str(ii["testCase"])) > int(str(length_val).strip())):
                ii["testCase"] = str(ii["testCase"])[: int(str(length_val).strip())]
        except Exception:
            pass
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

        ft = str(value.get("type", "") or "").strip().lower()
        if ft in {"array", "object"}:
            for rule in matched_rules or []:
                rid = str(rule.get("id", ""))
                if rid == "empty":
                    ll.extend(
                        [
                            {"ruleDesc": "空值检查，字段非空", "testCase": _sample_non_empty_by_type(ft), "expectedResult": "正确"},
                            {"ruleDesc": "空值检查，字段为空", "testCase": ([] if ft == "array" else {}), "expectedResult": "错误"},
                        ]
                    )
                elif rid == "missing_field":
                    ll.extend(
                        [
                            {"ruleDesc": "字段缺失检查，字段存在", "testCase": _sample_non_empty_by_type(ft), "expectedResult": "正确"},
                            {"ruleDesc": "字段缺失检查，字段缺失", "testCase": "", "expectedResult": "错误"},
                        ]
                    )
            ll = _dedupe_items(ll)
            for ii in ll:
                ii = _randomize_code_if_needed(ii, value)
                ii = type_check(ii, value)
                js = cop_result(value["fieldName"], copy.deepcopy(true_json), ii, str(value.get("interfaceId", "") or ""))
                result_list.append(js)
            continue

        if matched_rules:
            for rule in matched_rules:
                rid = str(rule.get("id", ""))
                cnt = int(rule.get("count", 0) or 0)
                if cnt <= 0:
                    continue

                # try programmatic generation first (same params only)
                prog = _programmatic_rule_items(rule, value)
                print(f"[GenerateMessage] 规则检查 字段={value.get('fieldName')} 规则={rid} 本地生成={prog is not None}")
                if prog is not None:
                    if rid == "invalid_value":
                        ll.extend(prog)
                    else:
                        ll.extend(prog[:cnt])
                    continue

                # fallback to LLM for this rule
                extra_instr = _build_rule_instruction(rule, value)
                content = message_inference_query.format(data_in) + "\n" + extra_instr
                messages = message_inference_messages + [{"role": "user", "content": content}]
                try:
                    obj = _call_llm_json(
                        "MessageInference",
                        make_message_inference_schema(),
                        messages,
                        temperature=0.3,
                        max_tokens=LLM_MAX_TOKENS_INFERENCE,
                    )
                    arr = _normalize_llm_items(obj)
                    arr = _dedupe_items(arr)[:cnt]
                    ll.extend(arr)
                    print(f"[GenerateMessage] 规则LLM完成 字段={value.get('fieldName')} 规则={rid} 条数={len(arr)}")
                except Exception:
                    raise
        else:
            # no matched rules -> one-shot generation
            messages = message_inference_messages + [{"role": "user", "content": message_inference_query.format(data_in)}]
            obj = _call_llm_json(
                "MessageInference",
                make_message_inference_schema(),
                messages,
                temperature=0,
                max_tokens=LLM_MAX_TOKENS_INFERENCE,
            )
            ll = _normalize_llm_items(obj)

        ll = _dedupe_items(ll)
        print(f"[GenerateMessage] 规则收集完成 字段={value.get('fieldName')} 合计用例={len(ll)}")

        print(f"[GenerateMessage] 开始处理用例 总数={len(ll)}")
        for idx, ii in enumerate(ll, 1):
            print(f"[GenerateMessage] 处理用例 {idx}/{len(ll)} 原始={ii}")
            # TODO 长度检查使用true_json['fieldName']修改生成测试点
            # 格式类型检查
            print(f"[GenerateMessage] type_check 前 idx={idx}")
            ii = _randomize_code_if_needed(ii, value)
            ii = type_check(ii,value)
            print(f"[GenerateMessage] type_check 后 idx={idx} 结果={ii}")
            # 结果组合
            print(f"[GenerateMessage] cop_result 前 idx={idx}")
            js = cop_result(value['fieldName'], copy.deepcopy(true_json), ii, str(value.get("interfaceId", "") or ""))
            print(f"[GenerateMessage] cop_result 后 idx={idx} 结果={js}")
            result_list.append(js)
            print(f"[GenerateMessage] 已生成测试点 {len(result_list)}")

    print(f"[GenerateMessage] 批量推理完成 总测试点={len(result_list)}")
    return result_list

#字符串镜像填充
def mirror_pad_string(s, n):
    s = str(s)
    if n is None:
        return s
    if len(s) == 0:
        # 保持空字符串，避免镜像填充死循环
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
    input_length = int(input_length)
    if '小于{}'.format(input_length) in ruleDesc:
        target_len = max(input_length - 1, 0)
        testcase = mirror_pad_string(testcase, target_len)
    elif '等于{}'.format(input_length) in ruleDesc:
        testcase = mirror_pad_string(testcase, input_length)
    elif '大于{}'.format(input_length) in ruleDesc:
        testcase = mirror_pad_string(testcase, input_length + 1)
    else:
        m = re.search(r'长度为(\d+)$', ruleDesc)
        if m:
            testcase = mirror_pad_string(testcase, int(m.groups()[0]))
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


