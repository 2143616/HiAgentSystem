# -*- coding: utf-8 -*-
"""
问询解析与规范化

功能：
- 从自然语言问句中抽取功能点名称、路径、数量等
- 生成规范化 prompt，并返回结构化结果

使用：
- 作为独立解析模块供外部调用
"""

from typing import Dict, Any, Optional, List
import re
import json
import requests

try:
    # 优先使用本目录下的配置加载器（相对导入）
    from .utils.config_loader import get_LLM_config
except Exception:
    try:
        # 兜底：绝对导入路径
        from src.RAG_workspace_public_forEval.utils.config_loader import get_LLM_config  # type: ignore
    except Exception:
        try:
            # 最后兜底：旧路径（非包前缀）
            from RAG_workspace_public_forEval.utils.config_loader import get_LLM_config  # type: ignore
        except Exception:
            get_LLM_config = None  # type: ignore

def _llm_parse_testpoint_query(
    prompt: str,
    sys_name: str = "",
    func_module: str = "",
    func_module_desc: str = "",
    func_module_path: str = "",
    else_desc: str = "",   # 额外描述
    testpoint_max_number: int = 10
) -> Optional[Dict[str, Any]]:
    """使用配置文件中的大模型进行结构化解析，返回规范化结果；失败返回 None。"""

    if not prompt:
        return {
            "sys_name": (sys_name or "").strip(),
            "func_module": (func_module or "").strip(),
            "func_module_desc": (func_module_desc or "").strip(),
            "func_module_path": (func_module_path or "").strip(),
            "prompt": "",
            "testpoint_max_number": testpoint_max_number,
        }

    try:
        cfg = get_LLM_config() if get_LLM_config else {}
        url = (cfg or {}).get("url", "") + '/chat/completions'
        model = (cfg or {}).get("model_name", "")
        api_key = (cfg or {}).get("api_key", "")
        if not url or not model:
            return None

        system_prompt = (
        """
            你是一个中文信息抽取助手，负责从用户询问中提取字段并以严格 JSON 返回。必须且仅返回 JSON，不要包含额外解释或多余文本。"
            字段：
            - sys_name        系统名，无则 ""
            - func_module     功能点名称（不可空）
            - func_module_desc 功能模块描述
            - func_module_path 功能路径，父级用" / "连接，无则 ""
            - testpoint_max_number  整数，问询中要求生成测试点数量；无时 null
            - else_desc 额外描述，不包括上述字段的内容，无则 ""
            - prompt          原始问询字符串

            分词规则：
            1. 连接符 "/"、"-"、空格等特殊符号可视为路径分段
            2. 功能点一般位于路径的末尾，如路径为"数据管理平台-数据集管理-所有人可见数据集-使用数据"，则功能点为"使用数据"
            2. 出现"条""个""份"等量词前的数字一般作为testpoint_max_number
            3. 如没有明显分词，则将整段文本作为func_module
            

            例1 输入：
            编写数据集管理-批量回收数据测试点
            输出：
            {"sys_name":"","func_module":"批量回收数据","func_module_desc":"","func_module_path":"数据集管理/批量回收数据","else_desc":"","testpoint_max_number":null,"prompt":"编写数据集管理-批量回收数据测试点"}

            例2 输入：
            编写50条数据集管理导入功能的正例测试点
            输出：
            {"sys_name":"","func_module":"数据集管理导入","func_module_desc":"","func_module_path":"数据集管理/数据集管理导入","else_desc":"正例测试点","testpoint_max_number":50,"prompt":"编写50条数据集管理导入功能的测试点"}

            例3 输入：
            为输入用户名和密码，验证是否可成功登入生成测试点
            输出：
            {"sys_name":"","func_module":"输入用户名和密码，验证是否可成功登入","func_module_desc":"","func_module_path":"","else_desc":"","testpoint_max_number":null,"prompt":"输入用户名和密码，验证是否可成功登入"}
        """
        )

        given_ctx: List[str] = []
        if sys_name:
            given_ctx.append(f"sys_name={sys_name}")
        if func_module:
            given_ctx.append(f"func_module={func_module}")
        if func_module_desc:
            given_ctx.append(f"func_module_desc={func_module_desc}")
        if func_module_path:
            given_ctx.append(f"func_module_path={func_module_path}")
        if else_desc:
            given_ctx.append(f"else_desc={else_desc}")
        given_ctx.append(f"testpoint_max_number={testpoint_max_number}")
        given_str = "，".join(given_ctx)

        user_prompt = (
            "请解析以下用户问询，提取上述字段，并严格返回 JSON：\n"
            f"文本：{prompt}\n"
            f"已知（除数量外如与文本冲突时以已知为准；数量以文本为准）：{given_str}"
        )

        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "temperature": 0.0
        }

        resp = requests.post(url, headers=headers, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        content = ((data or {}).get("message", {}) or {}).get("content", "")
        if not content:
            return None

        # 尝试解析为 JSON
        def _try_loads(s: str) -> Optional[Dict[str, Any]]:
            try:
                return json.loads(s)
            except Exception:
                pass
            # 兼容 ```json ... ``` 或混入文本的情况
            try:
                import re as _re
                m = _re.search(r"\{[\s\S]*\}", s)
                if m:
                    return json.loads(m.group(0))
            except Exception:
                return None
            return None

        parsed = _try_loads(content)
        if not parsed or not isinstance(parsed, dict):
            return None

        # 调试输出移除，避免干扰进度条与终端输出
        # 生成最终 normalized 结果（仅补全缺失字段）
        # 合并解析结果（仅补全缺失字段）
        normalized: Dict[str, Any] = {
            "sys_name": (sys_name or parsed.get("sys_name", "") or "").strip(),
            "func_module": (func_module or parsed.get("func_module", "") or "").strip(),
            "func_module_desc": (func_module_desc or parsed.get("func_module_desc", "") or "").strip(),
            "func_module_path": (func_module_path or parsed.get("func_module_path", "") or "").strip(),
            "else_desc": (else_desc or parsed.get("else_desc", "") or "").strip(),
            "prompt": (prompt or "").strip(),
            "testpoint_max_number": int(
                parsed.get("testpoint_max_number")
                if str(parsed.get("testpoint_max_number", "")).isdigit()
                else testpoint_max_number
            ),
        }

        # 构造规范化 prompt（拆解成功则不再重复原始文本）
        text = (prompt or "").strip()
        norm_segs: List[str] = []
        if normalized["func_module"]:
            if normalized["func_module_path"]:
                norm_segs.append(
                    f"为功能点【{normalized['func_module']}】生成测试点。功能路径：{normalized['func_module_path']}。"
                )
            else:
                norm_segs.append(f"为功能点【{normalized['func_module']}】生成测试点。")
        if normalized["else_desc"]:
            norm_segs.append(f"其他要求：{normalized['else_desc']}。")
        parsed_success = bool(normalized.get("func_module"))
        if (not parsed_success) and text and text not in " ".join(norm_segs):
            norm_segs.append(text)
        normalized["prompt"] = " ".join([seg for seg in norm_segs if seg]) or text

        return normalized
    except Exception:
        return None


def parse_testpoint_query(
    prompt: str,
    sys_name: str = "",
    func_module: str = "",
    func_module_desc: str = "",
    func_module_path: str = "",
    testpoint_max_number: int = 10,
    use_llm: bool = True,
) -> Dict[str, Any]:
    """优先通过大模型解析，失败时直接返回原始问询（不做规则解析）。"""
    if use_llm:
        llm_rst = _llm_parse_testpoint_query(
            prompt=prompt,
            sys_name=sys_name,
            func_module=func_module,
            func_module_desc=func_module_desc,
            func_module_path=func_module_path,
            testpoint_max_number=testpoint_max_number,
        )
        if isinstance(llm_rst, dict):
            return llm_rst
    return {
        "sys_name": (sys_name or "").strip(),
        "func_module": (func_module or "").strip(),
        "func_module_desc": (func_module_desc or "").strip(),
        "func_module_path": (func_module_path or "").strip(),
        "prompt": (prompt or "").strip(),
        "testpoint_max_number": testpoint_max_number,
    }




