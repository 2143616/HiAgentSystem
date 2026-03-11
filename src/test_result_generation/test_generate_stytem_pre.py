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

    def generate_answer(self, businesss_data: list, user_input: str) -> tuple[str, float]:
        answer = None
        processing_time = 0
        start_time = time.time()

        # logging.info(f"开始处理查询：'{query['user_input']}'")

        # user_input = query["user_input"]
        # context_data = query["businesss_data"]

        try:
            answer = self.llm.result_analysis(query=user_input, context=businesss_data)

            if not answer or not isinstance(answer, str):
                logging.warning("LLM 返回空或非字符串结果")
                answer = ""

        except json.JSONDecodeError as e:
            logging.error(f"JSON 解析失败: {e}")
            answer = ""
        except Exception as e:
            logging.error(f"调用 LLM 失败: {e}")
            answer = ""

        processing_time = time.time() - start_time
        logging.info(f"查询完成 (耗时: {processing_time:.2f}s)")

        return answer, processing_time


def extract_full_title(text: str) -> str:
    """
    从 AI 生成的报告文本中提取 '报告标题：' 后面的完整标题内容
    """
    if not text or not isinstance(text, str):
        raise ValueError("输入文本为空或不是字符串")

    # 正则匹配：报告标题： + 任意非空内容 + 直到换行或结束
    pattern = r'报告标题：\s*([^\n]+)'
    match = re.search(pattern, text)

    if match:
        title = match.group(1).strip()
        # 清理可能的尾部标点或多余空格
        title = title.rstrip('。.,，')
        return title.strip()
    else:
        raise ValueError("未找到 '报告标题：' 字段")


# ================ 主程序 ================
if __name__ == '__main__':
    # query = {
    #     "mode": 0,
    #     "user_input": "演示项目缺陷严重程度分布图分析",
    #     "session_id": "1",
    #     "businesss_data": [
    #         {
    #             "json_str": '[{\"严重\":\"10\",\"项目\":\"测管\",\"建议\":\"32\",\"致命\":\"19\",\"改进\":\"9\"},{\"严重\":\"10\",\"项目\":\"测管AI\",\"建议\":\"3\",\"致命\":\"1\",\"改进\":\"4\"},{\"严重\":\"3\",\"项目\":\"测管性能\",\"建议\":\"21\",\"致命\":\"12\",\"改进\":\"3\"}]'
    #         }
    #     ]
    # }

    user_input = "演示项目缺陷严重程度分布图分析"
    businesss_data = [
        {
            "json_str": '[{\"严重\":\"10\",\"项目\":\"测管\",\"建议\":\"32\",\"致命\":\"19\",\"改进\":\"9\"},{\"严重\":\"10\",\"项目\":\"测管AI\",\"建议\":\"3\",\"致命\":\"1\",\"改进\":\"4\"},{\"严重\":\"3\",\"项目\":\"测管性能\",\"建议\":\"21\",\"致命\":\"12\",\"改进\":\"3\"}]'
        }
    ]

    reporter = TestResultReport()

    # 正确解包返回结果
    answer, proc_time = reporter.generate_answer(businesss_data, user_input)
    print("生成的报告内容：")
    print(answer)
    print(f"\n处理耗时: {proc_time:.2f}s")

    # 提取标题
    theme = extract_full_title(answer)
    print(f"\n提取的标题：'{theme}'")
