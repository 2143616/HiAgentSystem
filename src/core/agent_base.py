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
from langchain.chat_models import init_chat_model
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
                max_tokens=4096,
                max_retries=3
            )
            
            # 使用 LangGraph 的 create_react_agent 构建支持工具调用的 Agent
            checkpointer = MemorySaver()
            
            # ========== 修复：不传入 prompt 参数，使用默认方式 ==========
            # 这样不会与工具参数 schema 产生冲突
            self.agent = create_react_agent(
                model=self.model,
                tools=self.tools,
                checkpointer=checkpointer
                # 注意：不传入 prompt 参数
            )
            
            self.logger.debug("Agent 引擎初始化成功")
            
        except Exception as e:
            self.logger.error(f"BaseAgent 初始化失败...Error:{e}")
            raise e

    def invoke(self, user_input: str, history: Optional[List] = None):
        """
        调用 Agent，自动注入 System Prompt
        """
        # ========== 修复：手动构建消息列表，第一个消息是 SystemMessage ==========
        messages = [SystemMessage(content=self.system_prompt)]
        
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
            result = self.agent.invoke(
                {"messages": messages},
                config=config
            )
            return result["messages"][-1]
        except Exception as e:
            self.logger.error(f"Agent 执行失败：{e}")
            return None

    def stream(self, user_input: str, history: Optional[List] = None):
        """流式输出 - 逐步展示 Agent 的思考过程和工具调用"""
        # ========== 修复：手动构建消息列表，第一个消息是 SystemMessage ==========
        messages = [SystemMessage(content=self.system_prompt)]
        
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
            for chunk in self.agent.stream(
                {"messages": messages},
                config=config,
                stream_mode="values"
            ):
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