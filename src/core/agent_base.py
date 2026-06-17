#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgentDev
Author  : huxing
Date    : 2026-03-26
"""
import os
import sys
import yaml
from typing import List, Optional

# 路径设置 (保持与你提供的代码一致)
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
sys.path.insert(0, ROOT_DIR)

from src.log_set import LogManager
# agent_base.py第20行还原
from langchain.chat_models import init_chat_model
#from langchain.agents import create_agent
from langgraph.prebuilt import create_react_agent
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage


class BaseAgent:
    def __init__(self, name: str, tools: list, system_prompt: Optional[str] = None):
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info(f"BaseAgent [{name}] 初始化...")
        
        self.name = name
        self.system_prompt = system_prompt or "You are a helpful assistant."
        self.tools = tools
        
        # 加载 LLM 配置
        try:
            config_file = os.path.join(ROOT_DIR, "config.yml")
            with open(config_file, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)
            
            self.model = init_chat_model(
                model=config["LLM"]["model_name"],
                model_provider="openai",
                base_url=config["LLM"]["url"],
                api_key=config["LLM"]["api_key"],
                temperature=0.0,
                max_tokens=16384,
                max_retries=3
            )
            
            # 使用 LangGraph 的 create_react_agent 构建支持工具调用的 Agent
            checkpointer = MemorySaver()
            
            # 通过 prompt 参数注入系统提示词，确保 LLM 优先遵循工具调用指令
            self.agent = create_react_agent(
                model=self.model,
                tools=self.tools,
                checkpointer=checkpointer,
                prompt=SystemMessage(content=self.system_prompt)
            )
            
            self.logger.debug("Agent 引擎初始化成功")
            
        except Exception as e:
            self.logger.error(f"BaseAgent 初始化失败...Error:{e}")
            raise e

    def invoke(self, user_input: str, history: Optional[List] = None):
        """
        调用 Agent（system prompt 已通过 create_react_agent 的 prompt 参数注入）
        """
        messages = []

        # 存在历史对话就循环遍历历史记录；
        if history:
            for msg in history:
                if isinstance(msg, dict):
                    if msg.get("role") == "user":
                        messages.append(HumanMessage(content=msg["content"]))
                    elif msg.get("role") == "assistant":
                        messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=user_input))
        
        try:
            config = {"configurable": {"thread_id": "default"}}

            # 这里的 thread_id 配合MemorySaver（检查点存储器）使用：
            # - LangGraph 每次 invoke 结束后，会自动把整个对话状态快照保存到 MemorySaver 中
            # - 下次再以同一个 thread_id 调用时，会自动加载之前的上下文，实现跨轮次记忆
            # - 不同用户/会话用不同 thread_id 就能做到记忆隔离

            result = self.agent.invoke(
                {"messages": messages},
                config=config
            )
            return result["messages"][-1]
        except Exception as e:
            self.logger.error(f"Agent 执行失败：{e}")
            return None

    def stream(self, user_input: str, history: Optional[List] = None):
        """流式输出（system prompt 已通过 create_react_agent 的 prompt 参数注入）"""
        messages = []

        if history:
            for msg in history:
                if isinstance(msg, dict):
                    if msg.get("role") == "user":
                        messages.append(HumanMessage(content=msg["content"]))
                    elif msg.get("role") == "assistant":
                        messages.append(AIMessage(content=msg["content"]))
        messages.append(HumanMessage(content=user_input))
        
        try:
            config = {"configurable": {"thread_id": "default"}}
            
            # LangGraph 流式输出
            # chunk 1: [SystemMessage, HumanMessage, AIMessage("让我查一下天气...")]     ← LLM 开始回复
            # chunk 2: [..., AIMessage(tool_calls=[get_weather])]                     ← LLM 决定调工具
            # chunk 3: [..., ToolMessage("北京：晴 25°C")]                              ← 工具返回结果
            # chunk 4: [..., AIMessage("北京今天晴天，25°C")]                            ← LLM 整理最终回答

            for chunk in self.agent.stream(
                {"messages": messages},
                config=config,
                stream_mode="values"
                #stream_mode="values" 的含义：每次 Agent 状态发生变化（LLM 输出了一句话、工具执行完毕返回了结果...），
                #LangGraph 就把当前完整消息列表作为一个 chunk 抛出来。
            ):
                #每次取最后一条
                if "messages" in chunk:
                    latest_message = chunk["messages"][-1]
                    yield latest_message
                    
        except Exception as e:
            self.logger.error(f"Agent 流式执行失败：{e}")
            yield type('obj', (object,), {
                'content': f"执行失败: {str(e)}",
                'tool_calls': None,
                'type': 'error'
            })()


if __name__ == '__main__':
    from src.tools.test_tool import get_weather
    agent = BaseAgent(
        name="myAgent",
        tools=[get_weather]
    )

    for chunk in agent.stream("查询北京、南京、天津的天气"):
        if hasattr(chunk, 'content') and chunk.content:
            print(f"智能体：{chunk.content}")
        if hasattr(chunk, 'tool_calls') and chunk.tool_calls:
            print(f"正在调用工具：{chunk.tool_calls}")


