''''
20260108
针对qwen25vl模型进行调整

'''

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
from pathlib import Path

import pandas as pd
from langchain.prompts import PromptTemplate
from langchain.memory import ConversationBufferMemory
from langchain.chains import LLMChain
from langchain_openai import ChatOpenAI
# 导入 OpenAI
from openai import OpenAI
import yaml

# 项目根目录与配置文件
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_CONFIG_PATH = _PROJECT_ROOT / "config.yml"


def _load_llm_config() -> dict:
    """直接从 config.yml 加载 LLM 配置"""
    try:
        with _CONFIG_PATH.open("r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        return cfg.get("LLM", {}) or {}
    except Exception as e:
        logging.error("加载 LLM 配置失败: %s", e)
        return {}


LLM_CONFIG = _load_llm_config()
MODEL_BASE, MODEL_CHAT, MODEL_SUMMARY = LLM_CONFIG.get('model_name', ''), LLM_CONFIG.get('model_chat',
                                                                                         ''), LLM_CONFIG.get(
    'model_summary', '')
URL_BASE = LLM_CONFIG.get('url', '')
API_KEY = LLM_CONFIG.get('api_key', '')

header = {'Content-Type': 'application/json',
          'Authorization': f'Bearer {API_KEY}'
          }



# 连接大模型，通过对上述函数的输出进行模型分析，得到最终结果
class llm_dashscope:
    def __init__(self):
        self.llm_prompt = self._result_prompt()
        # 使用配置文件中的 LLM 地址和密钥
        self.client = OpenAI(api_key=API_KEY, base_url=URL_BASE, timeout=180.0)

    @staticmethod
    def _make_test_result_schema() -> dict:
        return {
            "type": "object",
            "properties": {"content": {"type": "string"}},
            "required": ["content"],
            "additionalProperties": False,
        }

    def llm_generate(self, prompt: str)-> str:
        t0 = time.time()
        model = MODEL_BASE or "qwen3vl"
        try:
            logging.debug("llm_generate start model=%s prompt_len=%s", model, len(prompt or ""))
        except Exception:
            pass
        try:
            completion = self.client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "你是一个测试经理，你需要根据数据生成一个结果报告，用于展示给用户。仅输出JSON：{\"content\":\"...\"}，不要包含其他字段。"},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                # top_p=1.0, #与temperature选一个使用
                # top_k=-1, #无此参数
                # repetition_penalty=1.2, #重复度惩罚参数，报错无此参数
                frequency_penalty=1.1, #频率惩罚值，取值范围[-2.0, 2.0]，默认值为0。正值会根据新生成的词汇在文本中目前的频率来进行惩罚，减少模型重复同样话语的可能性。
                # presence_penalty=1.8, #[-2.0, 2.0]，qwen2.5-vl系列默认值为1.5。
                max_tokens=4096,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "test_result_report",
                        "schema": self._make_test_result_schema(),
                    },
                },
            )
            logging.info("完整提示词：%s", prompt)
            logging.info("完整响应：%s", completion.model_dump_json())
        except Exception as e:
            try:
                logging.exception("llm_generate request failed model=%s cost=%.3fs err=%s", model, time.time() - t0, str(e))
            except Exception:
                pass
            raise
        try:
            usage = getattr(completion, "usage", None)
            if usage is not None:
                pt = getattr(usage, "prompt_tokens", None)
                ct = getattr(usage, "completion_tokens", None)
                tt = getattr(usage, "total_tokens", None)
                if pt is None and isinstance(usage, dict):
                    pt = usage.get("prompt_tokens")
                    ct = usage.get("completion_tokens")
                    tt = usage.get("total_tokens")
                print(f"llm_usage prompt_tokens={pt} completion_tokens={ct} total_tokens={tt}")
                logging.debug("llm_usage prompt_tokens=%s completion_tokens=%s total_tokens=%s", pt, ct, tt)
        except Exception:
            pass
        try:
            logging.debug("llm_generate done model=%s cost=%.3fs raw_len=%s", model, time.time() - t0, len(completion.choices[0].message.content or ""))
        except Exception:
            pass
        obj = json.loads(completion.choices[0].message.content or "{}")
        content = str(obj["content"])
        s = content.lstrip()
        if s[:4].lower() == "json" and (len(s) == 4 or s[4].isspace()):
            s = s[4:].lstrip()
        if s.startswith("```"):
            lines = s.splitlines()
            if lines and lines[0].startswith("```"):
                s = "\n".join(lines[1:])
            s = s.strip()
            if s.endswith("```"):
                s = s[:-3].strip()
        if "\\n" in s and "\n" not in s:
            s = (
                s.replace("\\\\r\\\\n", "\n")
                .replace("\\\\n", "\n")
                .replace("\\r\\n", "\n")
                .replace("\\n", "\n")
                .replace("\\\\r", "\n")
                .replace("\\r", "\n")
                .replace("\\\\t", "\t")
                .replace("\\t", "\t")
            )
        if "\r" in s:
            s = s.replace("\r", "\n")
        if "\n" in s and "\n\n" not in s and ("#目的" in s or "- " in s):
            s = s.replace("\n", "\n\n")
        try:
            logging.debug("llm_generate postprocess done model=%s total_cost=%.3fs out_len=%s", model, time.time() - t0, len(s or ""))
        except Exception:
            pass
        return s

    def _result_prompt(self:str)-> str:
        """
        生成结果提示
        """
        prompt = PromptTemplate(
            input_variables=["context","query"],
            template="""根据下面 **原始数据**（list格式），结合 **问题**，生成一份 **测试结果分析报告**。严格遵守输出格式要求，填充各个部分的具体内容（报告标题、数据分析内容、质量分析内容、后续改进建议内容）。
### 【原始数据】 
{context}
### 【问题】
{query}
如果提供了原始数据，请基于原始数据进行分析；如果没有原始数据，请直接根据你的知识进行分析。
---

## 报告要求（必须严格遵守）

1. **自行解析** LIST内的JSON 数组（它们是合法 JSON）。
2. **如果数据有如下指标，请自行统计**：
   - 每个负责人的缺陷总数
   - 严重程度 a/b/c/d/e 分别代表：致命、严重、一般、建议、改进
   - 状态分布：新建、打开、已修复 等
   - 整体已修复率、致命+严重缺陷占比
3. **重点突出**：
   - 用户 `query` 中提到的任何内容
4. **不要输出语义重复的内容**
5. **输出格式**：
报告标题：[项目-输入描述]测试结果分析报告
一、数据分析内容
#目的：客观描述数据事实，进行基本计算和分布统计。
二、质量分析内容
#目的：基于数据，解读其背后的质量状况、趋势和风险。
三、后续改进建议内容
#目的：针对分析中发现的问题，提出具体、可操作的行动方案。
#【输出格式要求】
1、严格使用“一、数据分析内容”、“二、质量分析内容”、“**三、后续改进建议内容”作为一级标题。
   - 一级标题及其分析内容各出现且只出现一次，重复内容需自动去重
   - 若发现自己生成了重复段落，应只保留首个版本
2、关键数据使用**加粗**处理，重要结论可使用项目符号列表。
3、语言专业、简洁、客观
请严格按照输出格式输出""",
        )
        return prompt

    def result_analysis(self, context: list, query: str)-> str:
        try:
            logging.debug("result_analysis start context_len=%s query_len=%s", len(context) if isinstance(context, list) else -1, len(query or ""))
        except Exception:
            pass
        result = self.llm_generate(self.llm_prompt.format(context=context,query=query)).strip()
        try:
            logging.debug("result_analysis done out_len=%s", len(result or ""))
        except Exception:
            pass
        return result

    def optimize_report(self,
                        history_report: str,
                        query: str,
                        context: List[Dict],
                        ) -> str:

        # 构造优化 Prompt（使用 f-string 或直接字符串）
        optimize_prompt = """
    你现在是 **高级测试经理**，需要结合历史报告和本次数据，生成一份优化后的完整测试分析报告。

    ---

    ### 【原始输入数据】（请自行解析 json_str 字段）
    {context}

    ### 【历史报告】
    {history_report}

    ### 【本次用户问题】
    {query}

    ---

    ### 第一步：解析数据（必须做！）
    1. `context` 是 JSON 格式的字符串，解析后是一个列表。
    2. 每个元素是字典，包含 `"json_str"` 键。
    3. `"json_str"` 的值是一个 **合法 JSON 字符串**，内容是缺陷统计。
    4. 你必须：
       - 提取所有 `"json_str"`
       - 用 `json.loads()` 解析
       - 合并成一个大列表

    ---

    ### 第二步：生成优化报告
    * 修改、补充、删除历史报告内容
    * 新增本次数据分析
    * **遗留问题** 用 `**遗留**` 加粗标记
    * 所有结论必须有数据支撑

    ---

    请直接输出 **完整报告**，严格遵循：
    - 标题：[项目-xxx]测试结果分析报告
    - 一、数据分析内容
    - 二、质量分析内容
    - **三、后续改进建议内容**
    """

        # 关键：先转成字符串！
        context_str = json.dumps(context, ensure_ascii=False, indent=2)

        optimized = self.llm_generate(optimize_prompt.format(
            context=context_str,
            query=query,
            history_report=history_report
        )).strip()
        return optimized


if __name__ == '__main__':
    # import load_data
    llm = llm_dashscope()
    # data = {"缺陷总数": 152,"严重缺陷总数":42,"A等级的缺陷数":22, "B等级的缺陷数":20,"C等级的缺陷数":10,"D等级的缺陷数":20,"E等级的缺陷数":80,"当前新建的bug数":45,"当前修复的bug数":57,"当前打开的bug数":50}
    # json_data = json.dumps(data, ensure_ascii=False)
    # data_list,user_input = load_data.read_json_file(r'D:\test_result_generate\data\data.json')
    # print(llm.result_analysis(query=user_input,context=data_list))
    history_report = "### 报告标题：[项目-用户登录功能]测试结果分析报告\n\n---\n\n#### 一、数据分析内容\n\n本次测试共执行了2个用例，以下是详细的数据分析：\n\n1. **用例执行情况**：\n   - 总用例数：**2**\n   - 通过用例数：**1**（TC001）\n   - 失败用例数：**1**（TC002）\n\n2. **状态分布**：\n   - PASS：**1**（50%）\n   - FAIL：**1**（50%）\n\n3. **用例时长**：\n   - TC001：**1.23秒**\n   - TC002：**1.05秒**\n\n4. **失败原因**：\n   - TC002：**提示信息未出现**\n\n5. **日志记录**：\n   - TC001：打开登录页 -> 输入admin/password -> 点击登录 -> 进入首页\n   - TC002：打开登录页 -> 输入admin/wrong -> 点击登录\n\n---\n\n#### 二、质量分析内容\n\n1. **整体通过率**：\n   - 本次测试的整体通过率为**50%**，表明当前版本的用户登录功能存在一定的稳定性问题。\n\n2. **失败原因分析**：\n   - TC002失败的原因是**提示信息未出现**，这可能意味着系统在处理错误凭证时未能正确显示提示信息，影响用户体验。\n\n3. **风险评估**：\n   - **致命缺陷**：无\n   - **严重缺陷**：无\n   - **一般缺陷**：1（提示信息未出现）\n   - **建议/改进**：无\n\n4. **趋势分析**：\n   - 从本次测试的结果来看，虽然TC001通过了正确的凭证验证，但TC002的失败表明系统在处理错误凭证时存在问题。这可能会影响用户的正常使用体验，尤其是在用户输入错误凭证时无法获得明确的反馈。\n\n---\n\n#### 三、后续改进建议内容\n\n1. **立即修复**：\n   - 针对TC002中提示信息未出现的问题，开发团队应尽快修复此缺陷，确保系统在处理错误凭证时能够正确显示提示信息。\n\n2. **加强测试覆盖**：\n   - 增加更多测试用例以覆盖不同的登录场景，包括但不限于：\n     - 不同类型的错误凭证（如空值、特殊字符等）\n     - 边界条件（如超时、网络中断等）\n\n3. **用户体验优化**：\n   - 在用户输入错误凭证时，提供更清晰、友好的提示信息，帮助用户快速定位问题并采取相应措施。\n\n4. **持续监控**：\n   - 在修复完成后，进行回归测试以确保问题已彻底解决，并持续监控系统的稳定性和用户体验。\n\n通过以上措施，可以有效提升用户登录功能的稳定性和用户体验，确保系统在实际应用中的可靠性。"
    data_list = [
             {
                 "json_str": '[{\"严重\":\"10\",\"项目\":\"测管\",\"建议\":\"32\",\"致命\":\"19\",\"改进\":\"9\"},{\"严重\":\"10\",\"项目\":\"测管AI\",\"建议\":\"3\",\"致命\":\"1\",\"改进\":\"4\"},{\"严重\":\"3\",\"项目\":\"测管性能\",\"建议\":\"21\",\"致命\":\"12\",\"改进\":\"3\"}]'
             }
         ]
    user_input = "请添加补充的信息，形成一个新的报告"
    print(llm.optimize_report(query=user_input,context=data_list,history_report=history_report))


