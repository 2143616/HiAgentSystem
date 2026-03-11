# src/test_generate_stystem.py
import sys
import os
import logging
import re
import json
import time

# # 动态添加路径
# current_dir = os.path.dirname(os.path.abspath(__file__))
# rag_qa_path = os.path.dirname(current_dir)
# project_root = os.path.dirname(rag_qa_path)
# sys.path.insert(0, rag_qa_path)
# sys.path.insert(0, project_root)

from result_generate import llm_dashscope


class TestResultReport:
    def __init__(self):
        self.llm = llm_dashscope()

    def generate_answer(self, business_data: list, user_input: str) -> tuple[str, float]:
        answer = None
        processing_time = 0
        start_time = time.time()

        # logging.info(f"开始处理查询：'{query['user_input']}'")

        # user_input = query["user_input"]
        # context_data = query["business_data"]
        try:
            bd_len = len(business_data) if isinstance(business_data, list) else -1
            first_json_str_len = None
            if isinstance(business_data, list) and business_data and isinstance(business_data[0], dict):
                js = business_data[0].get("json_str")
                if isinstance(js, str):
                    first_json_str_len = len(js)
            logging.debug("generate_answer start business_data_len=%s first_json_str_len=%s user_input_len=%s", bd_len, first_json_str_len, len(user_input or ""))
        except Exception:
            pass
        answer = self.llm.result_analysis(query=user_input, context=business_data)
        if not answer or not isinstance(answer, str):
            logging.warning("LLM 返回空或非字符串结果")
            answer = ""

        processing_time = time.time() - start_time
        logging.info(f"查询完成 (耗时: {processing_time:.2f}s)")
        try:
            logging.debug("generate_answer done cost=%.3fs answer_len=%s", processing_time, len(answer or ""))
        except Exception:
            pass

        return answer, processing_time


    def generate_optimize_answer(self, business_data: list, user_input: str, history_report: str) -> tuple[str, float]:
        answer = None
        processing_time = 0
        start_time = time.time()

        # logging.info(f"开始处理查询：'{query['user_input']}'")

        # user_input = query["user_input"]
        # context_data = query["business_data"]
        try:
            bd_len = len(business_data) if isinstance(business_data, list) else -1
            first_json_str_len = None
            if isinstance(business_data, list) and business_data and isinstance(business_data[0], dict):
                js = business_data[0].get("json_str")
                if isinstance(js, str):
                    first_json_str_len = len(js)
            logging.debug("generate_optimize_answer start business_data_len=%s first_json_str_len=%s user_input_len=%s history_report_len=%s", bd_len, first_json_str_len, len(user_input or ""), len(history_report or ""))
        except Exception:
            pass
        answer = self.llm.optimize_report(query=user_input, context=business_data, history_report=history_report)
        if not answer or not isinstance(answer, str):
            logging.warning("LLM 返回空或非字符串结果")
            answer = ""

        processing_time = time.time() - start_time
        logging.info(f"查询完成 (耗时: {processing_time:.2f}s)")
        try:
            logging.debug("generate_optimize_answer done cost=%.3fs answer_len=%s", processing_time, len(answer or ""))
        except Exception:
            pass

        return answer, processing_time


def extract_report_title(text: str) -> str:
    """
    从 AI 生成的中括号的内容
    """
    if not text or not isinstance(text, str):
        raise ValueError("输入文本为空或不是字符串")

    try:
        s = text.strip()
        if s.startswith("```"):
            lines = s.splitlines()
            if len(lines) >= 2 and lines[-1].strip().startswith("```"):
                s = "\n".join(lines[1:-1]).strip()

        def _pick_from_obj(o: dict):
            nonlocal text
            if "content" in o and isinstance(o["content"], str):
                text = o["content"]
            elif "报告标题" in o and isinstance(o["报告标题"], str):
                text = o["报告标题"]

        def _try_json_loads(ss: str):
            try:
                return json.loads(ss)
            except Exception:
                return None

        parsed = _try_json_loads(s)
        if isinstance(parsed, dict):
            _pick_from_obj(parsed)
        elif isinstance(parsed, str):
            inner = parsed.strip()
            parsed2 = _try_json_loads(inner)
            if isinstance(parsed2, dict):
                _pick_from_obj(parsed2)

        if text == s and ("\\\"" in s or "\\n" in s) and ("报告标题" in s or '"content"' in s):
            s2 = s.encode("utf-8").decode("unicode_escape").strip()
            parsed = _try_json_loads(s2)
            if isinstance(parsed, dict):
                _pick_from_obj(parsed)
            elif isinstance(parsed, str):
                inner = parsed.strip()
                parsed2 = _try_json_loads(inner)
                if isinstance(parsed2, dict):
                    _pick_from_obj(parsed2)
    except Exception:
        pass

    # NOTE: 有些 LLM 输出会把换行写成字面量 "\\n"（而不是实际 '\n'）。
    # 这样 splitlines()/正则中的 '\n' 都无法生效，容易把整段文本误判为“标题”。
    t = text
    if "\\n" in t and "\n" not in t:
        t = t.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    # 去掉可能影响展示/匹配的控制字符（如 RLO: \u202e）
    t = t.replace("\u202e", "").strip()

    match = re.search(r'报告标题\s*[:：]\s*(.+)', t)
    if match:
        title = match.group(1).splitlines()[0].strip().strip('*').strip()
        title = title.rstrip('。.,，')
        return title.strip()

    match = re.search(r'^[#\s\*]*([^\n]*测试[^\n]*报告)\s*(?:\n|$)', t, flags=re.MULTILINE)
    if match:
        title = match.group(1).strip().strip('*').strip()
        title = title.rstrip('。.,，')
        return title.strip()

    pattern = r'\*{3}\[([^\]]+)\]测试[^ ]*报告\*{3}'
    match = re.search(pattern, t)

    if match:
        title = match.group(1).strip()
        # 清理可能的尾部标点或多余空格
        title = title.rstrip('。.,，')
        return title.strip()
    else:
        # 兜底：只取第一行（同时兼容真实换行和字面量 "\\n"）
        first = t.split("\n", 1)[0].strip()
        if "\\n" in first:
            first = first.split("\\n", 1)[0].strip()
        return first


# ================ 主程序 ================
if __name__ == '__main__':
    # query = {
    #     "mode": 0,
    #     "user_input": "演示项目缺陷严重程度分布图分析",
    #     "session_id": "1",
    #     "business_data": [
    #         {
    #             "json_str": '[{\"严重\":\"10\",\"项目\":\"测管\",\"建议\":\"32\",\"致命\":\"19\",\"改进\":\"9\"},{\"严重\":\"10\",\"项目\":\"测管AI\",\"建议\":\"3\",\"致命\":\"1\",\"改进\":\"4\"},{\"严重\":\"3\",\"项目\":\"测管性能\",\"建议\":\"21\",\"致命\":\"12\",\"改进\":\"3\"}]'
    #         }
    #     ]
    # }

    user_input = "请对以上测试执行结果进行归纳与质量分析，并生成报告摘要"
    business_data = [
        {
            "case_id": "TC001",
            "title": "用户登录功能-正确凭证",
            "status": "PASS",
            "duration": 1.23,
            "logs": [
                "打开登录页",
                "输入admin/password",
                "点击登录",
                "进入首页"
            ]
        },
        {
            "case_id": "TC002",
            "title": "用户登录功能-错误凭证",
            "status": "FAIL",
            "duration": 1.05,
            "error": "提示信息未出现",
            "logs": [
                "打开登录页",
                "输入admin/wrong",
                "点击登录"
            ]
        }
    ]

    history_report = "### 报告标题：[项目-用户登录功能]测试结果分析报告\n\n---\n\n#### 一、数据分析内容\n\n本次测试共执行了2个用例，以下是详细的数据分析：\n\n1. **用例执行情况**：\n   - 总用例数：**2**\n   - 通过用例数：**1**（TC001）\n   - 失败用例数：**1**（TC002）\n\n2. **状态分布**：\n   - PASS：**1**（50%）\n   - FAIL：**1**（50%）\n\n3. **用例时长**：\n   - TC001：**1.23秒**\n   - TC002：**1.05秒**\n\n4. **失败原因**：\n   - TC002：**提示信息未出现**\n\n5. **日志记录**：\n   - TC001：打开登录页 -> 输入admin/password -> 点击登录 -> 进入首页\n   - TC002：打开登录页 -> 输入admin/wrong -> 点击登录\n\n---\n\n#### 二、质量分析内容\n\n1. **整体通过率**：\n   - 本次测试的整体通过率为**50%**，表明当前版本的用户登录功能存在一定的稳定性问题。\n\n2. **失败原因分析**：\n   - TC002失败的原因是**提示信息未出现**，这可能意味着系统在处理错误凭证时未能正确显示提示信息，影响用户体验。\n\n3. **风险评估**：\n   - **致命缺陷**：无\n   - **严重缺陷**：无\n   - **一般缺陷**：1（提示信息未出现）\n   - **建议/改进**：无\n\n4. **趋势分析**：\n   - 从本次测试的结果来看，虽然TC001通过了正确的凭证验证，但TC002的失败表明系统在处理错误凭证时存在问题。这可能会影响用户的正常使用体验，尤其是在用户输入错误凭证时无法获得明确的反馈。\n\n---\n\n#### 三、后续改进建议内容\n\n1. **立即修复**：\n   - 针对TC002中提示信息未出现的问题，开发团队应尽快修复此缺陷，确保系统在处理错误凭证时能够正确显示提示信息。\n\n2. **加强测试覆盖**：\n   - 增加更多测试用例以覆盖不同的登录场景，包括但不限于：\n     - 不同类型的错误凭证（如空值、特殊字符等）\n     - 边界条件（如超时、网络中断等）\n\n3. **用户体验优化**：\n   - 在用户输入错误凭证时，提供更清晰、友好的提示信息，帮助用户快速定位问题并采取相应措施。\n\n4. **持续监控**：\n   - 在修复完成后，进行回归测试以确保问题已彻底解决，并持续监控系统的稳定性和用户体验。\n\n通过以上措施，可以有效提升用户登录功能的稳定性和用户体验，确保系统在实际应用中的可靠性。"


    reporter = TestResultReport()

    # 正确解包返回结果
    # answer, proc_time = reporter.generate_answer(business_data, user_input)
    answer, proc_time = reporter.generate_optimize_answer(business_data, user_input, history_report)
    print("生成的报告内容：")
    print(answer)
    print(f"\n处理耗时: {proc_time:.2f}s")

    # 提取标题
    theme = extract_report_title(answer)
    print(f"\n提取的标题：'{theme}'")
