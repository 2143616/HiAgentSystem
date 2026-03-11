import warnings as warnings
# 导入命令行参数进行模块解析
import argparse
# 导入json数据处理模块
import json
# 导入日志模块
import logging
# 导入时间模块
import time
# 导入os模块
import os
from typing import Optional, List, Dict
from datetime import datetime
import pandas as pd
from langchain.prompts import PromptTemplate
# 导入 OpenAI
from openai import OpenAI
import sys

# 定义日志格式
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
# logger = logging.getLogger(__name__)

# 获取当前文件的绝对路径,拿到当前脚本路径
current_file_path = os.path.abspath(__file__)
# 目录的绝对路径 test_result_generation的路径
current_dir_path = os.path.dirname(current_file_path)
# src的绝对路径
src_path = os.path.dirname(current_dir_path)
# rag项目的绝对路径

# RAGAgent_path的绝对路径
RAGAgent_path = os.path.dirname(src_path)

# TestAgentDev的绝对路径
TestAgent_path = os.path.dirname(RAGAgent_path)

# # 路径拼接
utils_file_path = os.path.join(RAGAgent_path, 'utils')
print(utils_file_path)
config_file_path = os.path.join(TestAgent_path, 'config.yml')
sys.path.insert(0, utils_file_path)
sys.path.insert(0, RAGAgent_path)
sys.path.insert(0, src_path)
sys.path.insert(0, TestAgent_path)
sys.path.insert(0, config_file_path)

# 加载LLM模型配置
from utils.config_loader import get_LLM_config_aliyun, get_LLM_config

LLM_CONFIG = get_LLM_config()
MODEL_BASE, MODEL_CHAT, MODEL_SUMMARY = LLM_CONFIG.get('model_name', ''), LLM_CONFIG.get('model_chat',
                                                                                         ''), LLM_CONFIG.get(
    'model_summary', '')
URL_BASE = LLM_CONFIG.get('url', '')
API_KEY = LLM_CONFIG.get('api_key', '')

header = {'Content-Type': 'application/json',
          'Authorization': f'Bearer {API_KEY}'
          }

print(f"模型的url是:{URL_BASE}，模型的api是:{API_KEY}，模型的名称为:{MODEL_SUMMARY}")


# 连接大模型，通过对上述函数的输出进行模型分析，得到最终结果
class llm_dashscope:
    def __init__(self):
        self.llm_prompt = self._result_prompt()
        # self.client = OpenAI(api_key=API_KEY, base_url=URL_BASE)
        self.client = OpenAI(api_key="xxxx", base_url="http://192.168.0.87:20202/v1")

    def llm_generate(self, prompt: str) -> str:
        try:
            completion = self.client.chat.completions.create(
                model="qwen3vl",
                messages=[
                    {"role": "system", "content": "你是一个测试经理，你需要根据数据生成一个结果报告，用于展示给用户。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1
            )
            content = completion.choices[0].message.content
            if content is None:
                logging.info("LLM返回content为None")
                return ""
            return content
        except Exception as e:
            logging.info(f"DashScope API 调用失败: {e}")
            import traceback
            traceback.print_exc()
            return "[LLM调用失败，请检查网络模型配置]"

    def _result_prompt(self: str) -> str:
        """
        生成结果提示
        """
        prompt = PromptTemplate(
            input_variables=["context", "query"],
            template="""
               你现在是 **高级测试经理**，需要根据下面 **原始数据**（list格式），结合 **问题**，生成一份 **测试结果分析报告**。
                ### 【原始数据】 
                {context}
                ### 【问题】
                {query}
                如果提供了原始数据，请基于原始数据回答；如果没有原始数据，请直接根据你的知识回答。
---

## 报告要求（必须严格遵守）

1. **自行解析** list内的JSON 数组（它们是合法 JSON）。
2. **如果数据有如下指标，请自行统计**：
   - 每个负责人的缺陷总数
   - 严重程度 a/b/c/d/e 分别代表：致命、严重、一般、建议、改进
   - 状态分布：新建、打开、已修复 等
   - 整体已修复率、致命+严重缺陷占比
3. **重点突出**：
   - 用户 `query` 中提到的任何内容
4. **输出格式**：
报告标题：[项目-输入描述]测试结果分析报告
一、数据分析内容
#目的：客观描述数据事实，进行基本计算和分布统计。
二、质量分析内容
#目的：基于数据，解读其背后的质量状况、趋势和风险。
三、后续改进建议内容
#目的：针对分析中发现的问题，提出具体、可操作的行动方案。
#【输出格式要求】
1、严格使用“一、数据分析内容”、“二、质量分析内容”、“**三、后续改进建议内容”作为一级标题。
2、关键数据使用**加粗**处理，重要结论可使用项目符号列表。
3、语言专业、简洁、客观，所有结论均需有上文的数据作为支撑
请严格按照输出格式输出""",
        )
        return prompt

    def result_analysis(self, context: list, query: str) -> str:
        result = self.llm_generate(self.llm_prompt.format(context=context, query=query)).strip()
        return result


if __name__ == '__main__':
    llm = llm_dashscope()

    user_input = "演示项目缺陷严重程度分布图分析"
    businesss_data = [
        {
            "json_str": '[{\"严重\":\"10\",\"项目\":\"测管\",\"建议\":\"32\",\"致命\":\"19\",\"改进\":\"9\"},{\"严重\":\"10\",\"项目\":\"测管AI\",\"建议\":\"3\",\"致命\":\"1\",\"改进\":\"4\"},{\"严重\":\"3\",\"项目\":\"测管性能\",\"建议\":\"21\",\"致命\":\"12\",\"改进\":\"3\"}]'
        }
    ]
    # data = {"缺陷总数": 152,"严重缺陷总数":42,"A等级的缺陷数":22, "B等级的缺陷数":20,"C等级的缺陷数":10,"D等级的缺陷数":20,"E等级的缺陷数":80,"当前新建的bug数":45,"当前修复的bug数":57,"当前打开的bug数":50}
    # json_data = json.dumps(data, ensure_ascii=False)
    print(llm.result_analysis(query=user_input, context=businesss_data))
