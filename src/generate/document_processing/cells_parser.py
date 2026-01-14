import json
import re
from typing import List, Tuple

from pathlib import Path
import requests

# 复用 generate.utils.config_loader，读取项目根目录下的 config.yml
from src.generate.utils.config_loader import load_config  # type: ignore
from src.prompts.demand_list_prompt import DEMAND_TABLE_CELLS_PROMPT


#########################################
# 2. 从 LLM 输出中提取 JSON
#########################################

def extract_json(text: str):
    m = re.search(r'\{.*\}|\[.*\]', text, re.S)
    if not m:
        return None
    return json.loads(m.group(0))


#########################################
# 3. 你的大模型调用（请自己改）
#########################################


def _read_llm_config() -> Tuple[str, str, str]:
    """从 config.yml 的 LLM 段读取模型配置"""
    cfg = load_config()
    llm = cfg.get("LLM", {}) if isinstance(cfg, dict) else {}
    url = str(llm.get("url", "")).strip().rstrip("/")
    model = str(llm.get("model_name", "")).strip()
    api_key = str(llm.get("api_key", "")).strip()
    if not url or not model:
        raise RuntimeError("配置缺失: LLM.url 或 LLM.model_name 未设置")
    return url, model, api_key


_LLM_SERVER, _LLM_MODEL, _LLM_API_KEY = _read_llm_config()


def call_llm(prompt: str) -> str:
    """调用 config.yml 中 LLM.url / LLM.model_name 指定的文本模型"""
    url = f"{_LLM_SERVER}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if _LLM_API_KEY and _LLM_API_KEY.lower() != "no_api_key":
        headers["Authorization"] = f"Bearer {_LLM_API_KEY}"

    payload = {
        "model": _LLM_MODEL,
        "messages": [
            {
                "role": "user",
                "content": prompt,
            }
        ],
        "temperature": 0,
    }

    resp = requests.post(url, headers=headers, data=json.dumps(payload), timeout=120)
    if resp.status_code != 200:
        raise RuntimeError(f"llm http {resp.status_code}")
    data = resp.json()

    if isinstance(data, dict):
        choices = data.get("choices") or []
        if choices:
            msg = (choices[0].get("message") or {})
            return str(msg.get("content", "")).strip()
        return ""

    # 兜底：非 dict 响应，直接转成字符串
    return str(data)


#########################################
# 4. 主函数：按类型解析 cells（由 LLM 自行判断类型）
#########################################

def llm_parse_cells(cells: List[List[str]]):
    prompt = DEMAND_TABLE_CELLS_PROMPT.replace(
        "{{cells_json}}", json.dumps(cells, ensure_ascii=False, indent=2)
    )

    resp = call_llm(prompt)
    js = extract_json(resp)
    return js


#########################################
# 5. 示例（循环测试 5 个用例，写入 parse_cell.json）
#########################################

if __name__ == "__main__":

    # --- 1) key_value（不同于示例） ---
    cells1 = [
        ["用户编号", "U10233", "状态", "启用"],
        ["用户名", "zhangsan"],
        ["所属部门", "研发中心"],
        ["联系方式", "13812345678", "邮箱", "zhangsan@company.com"],
        ["备注", "核心开发人员"],
    ]

    # --- 2) horizontal（不同于示例） ---
    cells2 = [
        ["角色名称", "权限级别", "可见范围"],
        ["管理员", "高", "全部"],
        ["项目经理", "中", "所属项目"],
        ["测试人员", "低", "关联模块"],
    ]

    # --- 3) grouped（不同于示例） ---
    cells3 = [
        ["模块", "功能点", "描述"],
        ["用户管理", "用户新增", "创建新用户"],
        ["", "用户查询", "按条件查询用户"],
        ["权限管理", "角色设置", "配置角色权限"],
        ["", "授权分配", "给用户分配权限"],
    ]

    # --- 4) rectangular（不同于示例） ---
    cells4 = [
        ["参数", "值", "单位"],
        ["最大连接数", "100", "个"],
        ["超时时间", "30", "秒"],
        ["重试次数", "3", "次"],
    ]

    # --- 5) other（多级表头，不同于示例） ---
    cells5 = [
        ["", "Q1", "Q1", "Q2", "Q2"],
        ["产品", "销量", "收入", "销量", "收入"],
        ["A", "120", "5.2", "150", "6.0"],
        ["B", "80", "3.1", "90", "3.5"],
    ]

    test_cases = {
        "case1_key_value": cells1,
        "case2_horizontal": cells2,
        "case3_grouped": cells3,
        "case4_rectangular": cells4,
        "case5_other": cells5,
    }

    results = {}

    for name, cells in test_cases.items():
        print(f"\n▶ 解析：{name}")
        try:
            result = llm_parse_cells(cells)
        except Exception as e:
            print(f"❌ 解析失败：{e}")
            result = None

        results[name] = result

    # 写到脚本同级目录的 parse_cell.json
    out_path = Path(__file__).resolve().with_name("parse_cell.json")
    out_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("\n=== 已写入 parse_cell.json ===")
