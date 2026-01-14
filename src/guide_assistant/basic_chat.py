"""
基础对话模块
实现简单的大模型对话功能，包含总结用户输入字段
流式输出可选，默认关闭
"""

import json
import requests
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field

# 加载LLM模型配置
from src.generate.utils.config_loader import get_LLM_config
from src.log_set import LogManager
logger = LogManager.get_logger("BasicChat")
llm_config = get_LLM_config()

# 获取配置文件中的API_KEY, model_name, url
API_KEY = llm_config.get('api_key', '')
MODEL_BASE = MODEL_CHAT = MODEL_SUMMARY = llm_config.get('model_name', '')
# MODEL_CHAT = llm_config.get('model_chat', '')
# MODEL_SUMMARY = llm_config.get('model_summary', '')
URL_BASE = llm_config.get('url', '') + '/chat/completions'

header = {'Content-Type': 'application/json',
                  'Authorization': f'Bearer {API_KEY}'
                }

# 基础对话的提示词
BASIC_CHAT_MESSAGES = [
    {
        "role": "system",
        "content": "你是一个有用的AI助手，请根据用户的问题提供准确、有帮助的回答。"
    }
]

class ChatRequest(BaseModel):
    """聊天请求模型"""
    model: str = Field(default=MODEL_CHAT, description="使用的模型名称")
    user_input: str = Field(default="你好", description="用户输入的问题", max_length=1000)
    summary_user_input: bool = Field(True, description="是否总结用户输入")
    stream: bool = Field(False, description="是否流式输出")
    

class ChatResponse(BaseModel):
    """聊天响应模型"""
    code: str = Field(..., description="响应状态码")
    data: dict = Field(..., description="响应数据")
    message: str = Field(..., description="响应消息")


def _extract_llm_content(obj: Dict[str, Any]) -> str:
    """尽量兼容多种返回结构，提取文本内容。"""
    try:
        msg = obj.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            return msg.get("content", "")
        choices = obj.get("choices")
        if isinstance(choices, list) and choices:
            ch0 = choices[0]
            if isinstance(ch0, dict):
                if isinstance(ch0.get("message"), dict) and isinstance(ch0["message"].get("content"), str):
                    return ch0["message"].get("content", "")
                if isinstance(ch0.get("delta"), dict) and isinstance(ch0["delta"].get("content"), str):
                    return ch0["delta"].get("content", "")
        data = obj.get("data")
        if isinstance(data, dict):
            d_choices = data.get("choices")
            if isinstance(d_choices, list) and d_choices:
                ch0 = d_choices[0]
                if isinstance(ch0, dict):
                    if isinstance(ch0.get("message"), dict) and isinstance(ch0["message"].get("content"), str):
                        return ch0["message"].get("content", "")
                    if isinstance(ch0.get("delta"), dict) and isinstance(ch0["delta"].get("content"), str):
                        return ch0["delta"].get("content", "")
        for key in ("output", "text", "result"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val
    except Exception:
        pass
    return ""

def generate_user_summary(user_input: str) -> str:
    """
    总结用户输入
    Args:
        user_input: 用户输入的问题
    Returns:
        总结后的内容
    """
    try:
        summary_messages = [
            {
                "role": "system",
                "content": ("你是一个文本总结专家。请用简洁的语言总结用户的提问意图，不要解释问题本身，不要给出答案，只归纳用户想做什么，不超过20个字。直接返回总结内容，不要包含任何其他格式。"
                            "示例：\n"
                            "用户输入：请解释一下什么是人工智能\n"
                            "总结：人工智能定义\n"
                            "用户输入：天空为什么是蓝色的？\n"
                            "总结：天空颜色解释\n"
                            "用户输入：今天天气怎么样？\n"
                            "总结：今日天气询问\n"
                        )
            },
            {
                "role": "user",
                "content": f"请总结以下内容：{user_input}"
            }
        ]
        
        data = {
            # "model": MODEL_BASE,
            "model": MODEL_SUMMARY,
            "messages": summary_messages,
            "stream": False
        }
        
        logger.info(f"[BasicChat] 发送总结请求: url={URL_BASE}")
        response = requests.post(URL_BASE, headers=header, json=data)
        logger.info(f"[BasicChat] 总结响应: status={response.status_code}")
        if getattr(response, "status_code", None) != 200:
            raise RuntimeError(f"llm http {getattr(response, 'status_code', '')}")
        try:
            resp_json = response.json()
        except Exception:
            resp_json = {}
        result = _extract_llm_content(resp_json)
        
        # 清理结果，移除可能的JSON格式
        if result.startswith('{') and result.endswith('}'):
            try:
                summary_data = json.loads(result)
                return summary_data.get('summary', result)
            except:
                return result
        else:
            return result.strip()
            
    except Exception as e:
        logger.error(f"[BasicChat] 总结功能出错: {str(e)}")
        return f"总结失败: {str(e)}"

def basic_chat(chat_request: ChatRequest) -> dict:
    """
    基础对话功能
    Args:
        chat_request: 聊天请求对象
    Returns:
        聊天响应结果
    """
    try:
        # 构建对话消息
        messages = BASIC_CHAT_MESSAGES + [
            {
                "role": "user",
                "content": chat_request.user_input
            }
        ]
        
        # 准备请求数据 - 不使用format，直接获取回答
        data = {
            # "model": MODEL_BASE,
            "model": chat_request.model,
            "messages": messages,
            "stream": chat_request.stream
        }
        
        # 发送请求到模型
        logger.info(f"[BasicChat] 发送LLM请求: url={URL_BASE}, model={chat_request.model}, stream={chat_request.stream}")
        response = requests.post(URL_BASE, headers=header, json=data, stream=bool(chat_request.stream))
        logger.info(f"[BasicChat] LLM响应: status={response.status_code}")
        if getattr(response, "status_code", None) != 200:
            raise RuntimeError(f"llm http {getattr(response, 'status_code', '')}")
        
        # 根据是否流式输出处理响应
        if chat_request.stream:
            # 流式响应处理
            result = ""
            total_chars = 0
            for line in response.iter_lines():
                if line:
                    try:
                        line_str = line.decode('utf-8').strip()
                        if not line_str:
                            continue
                        if line_str.startswith('data:'):
                            line_str = line_str[len('data:'):].strip()
                        if line_str in ("[DONE]", "data: [DONE]"):
                            logger.info("[BasicChat] LLM流式标记完成")
                            break
                        chunk = json.loads(line_str)
                        content = _extract_llm_content(chunk)
                        if content:
                            total_chars += len(content)
                            result += content
                        if chunk.get('done') is True:
                            logger.info(f"[BasicChat] LLM流式完成，累计输出字符数: {total_chars}")
                            break
                    except json.JSONDecodeError as e:
                        logger.warning(f"[BasicChat] JSON解析失败: {e}, 行内容: {line}")
                        continue
            logger.info(f"[BasicChat] 流式完成，输出长度={len(result)}")
        else:
            # 非流式响应处理
            try:
                resp_json = response.json()
            except Exception:
                resp_text = response.text
                logger.warning(f"[BasicChat] LLM返回非JSON，长度={len(resp_text)}，前500字符=\n{resp_text[:500]}")
                resp_json = {}
            try:
                logger.info(f"[BasicChat] LLM返回JSON顶层键: {list(resp_json.keys())}")
            except Exception:
                pass
            result = _extract_llm_content(resp_json)
        
        # print("基础对话：",result)
        # 获取模型回答
        answer = result.strip() #strip() 方法会移除字符串两端的空白字符（包括空格、换行符 \n、制表符 \t 等）
        try:
            logger.info(f"[BasicChat] 非流式完成，输出长度={len(answer)}")
        except Exception:
            pass
        
        # 如果需要总结用户输入，单独调用总结功能
        user_summary = ""
        if chat_request.summary_user_input:
            user_summary = generate_user_summary(chat_request.user_input)
        
        # 构建响应结果
        response_data = {
            "model": chat_request.model,
            "answer": answer,
            "user_summary": user_summary,
            # "original_input": chat_request.user_input
        }
        try:
            logger.info("[BasicChat] 总结用户输入：%s", response_data.get("user_summary", ""))
        except Exception:
            pass

        return {
            "code": "000000",
            "data": response_data,
            "message": "success"
        }
        
    except Exception as e:
        logger.error(f"[BasicChat] 基础对话出错: {str(e)}")
        return {
            "code": "000001",
            "data": {},
            "message": f"对话失败: {str(e)}"
        }

# 简单的对话函数（不包含总结功能）
def simple_chat(user_input: str) -> str:
    """
    简单对话功能
    Args:
        user_input: 用户输入
    Returns:
        模型回答
    """
    try:
        messages = BASIC_CHAT_MESSAGES + [
            {
                "role": "user",
                "content": user_input
            }
        ]
        
        data = {
            "model": MODEL_BASE,
            "messages": messages,
            "stream": False
        }
        
        logger.info(f"[BasicChat] 发送简单对话: url={URL_BASE}, model={MODEL_BASE}")
        response = requests.post(URL_BASE, headers=header, json=data)
        logger.info(f"[BasicChat] 简单对话响应: status={response.status_code}")
        if getattr(response, "status_code", None) != 200:
            raise RuntimeError(f"llm http {getattr(response, 'status_code', '')}")
        try:
            resp_json = response.json()
        except Exception:
            resp_json = {}
        result = _extract_llm_content(resp_json)
        
        return result.strip()
        
    except Exception as e:
        logger.error(f"[BasicChat] 简单对话出错: {str(e)}")
        return f"对话失败: {str(e)}"