#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Test Outline Agent Service
对接前端流式请求，调用现有 Agent 逻辑
"""
import os
import sys
from typing import AsyncGenerator
import asyncio
import json
import queue
import threading

# 路径设置
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
sys.path.insert(0, ROOT_DIR)

from langchain_core.messages import HumanMessage, SystemMessage
from src.core.agent_base import BaseAgent
from src.core.skill_registry import SkillRegistry
from src.tools.file_utils_tools import check_file_exists
from src.prompts.test_outline_prompts import system_prompt


class TestOutlineService:
    def __init__(self):
        self.agent = None
        self._initialized = False
        self.latest_xmind_file = None
    
    def initialize(self):
        """延迟初始化 Agent"""
        if self._initialized:
            return
        
        print("[Service] Initializing TestOutlineAgent...")

        #获取tools
        registry = SkillRegistry([
            os.path.join(ROOT_DIR, "src", "skills", "config", "xmind_skill.yml"),
        ])# 1.加载xmind技能配置yml
        tools = registry.get_tools_by_tags(["xmind"])# 2.按标签[xmind]自动加载yml配置的所有懒加载工具
        tools.append(check_file_exists)# 额外手动追加文件检查工具 check_file_exists，返回一些文件是否存在的额外信息

        #组装成 BaseAgent，内置 ReAct 工具调用能力，专门用来根据用户指令生成 XMind 思维导图
        self.agent = BaseAgent(
            name="TestOutlineAgent", 
            tools=tools, 
            system_prompt=system_prompt
        )
        
        self._initialized = True
        print("[Service] TestOutlineAgent initialized successfully")
    
    async def stream_execute(self, task_input: str) -> AsyncGenerator[str, None]:
        """
        流式执行 Agent，返回 SSE 格式数据
        使用队列桥接同步生成器与异步生成器，真正实现逐条流式输出
        经典方案：同步生成器 + 子线程 + 队列 → 包装成异步生成器，适配 FastAPI StreamingResponse SSE 接口。
        """
        # 这段代码的核心目标是：将一个同步的、阻塞的 LangChain Agent 流式调用，转换为 FastAPI 可用的异步流式 SSE（Server-Sent Events）响应。
        # 解法就是经典的 Thread + Queue + run_in_executor 三板斧：子线程跑同步代码 → 队列传递数据 → 异步协程消费队列并 yield，完美适配 FastAPI 的 StreamingResponse。
        self.initialize()
        self.latest_xmind_file = None

        q = queue.Queue()
        DONE_SENTINEL = object()

        def run_sync():
            try:
                for message in self.agent.stream(task_input):
                    # 过滤 HumanMessage 和 SystemMessage
                    if isinstance(message, (HumanMessage, SystemMessage)):
                        continue

                    # 工具返回消息（ToolMessage）不显示
                    if hasattr(message, 'type') and message.type == 'tool':
                        continue

                    # 3.检测到工具调用 → 向前端推送【正在调用工具】
                    tool_call_chunks = getattr(message, 'tool_call_chunks', None)
                    if tool_call_chunks:
                        for tc in tool_call_chunks:
                            if tc.get('name'):
                                q.put(f"data: {json.dumps({'type': 'tool_call', 'data': tc['name']}, ensure_ascii=False)}\n\n")
                        continue

                    # 4.AI正文内容，逐token流式下发
                    if hasattr(message, 'content') and message.content:
                        q.put(f"data: {json.dumps({'type': 'token', 'data': message.content}, ensure_ascii=False)}\n\n")
            except Exception as e:
                q.put(f"data: {json.dumps({'type': 'error', 'data': str(e)}, ensure_ascii=False)}\n\n")
            finally:
                q.put(DONE_SENTINEL)

        # 在独立线程运行同步 Agent，不阻塞事件循环
        #daemon 守护线程：主程序退出线程自动销毁；
        thread = threading.Thread(target=run_sync, daemon=True)
        thread.start()

        #异步协程循环消费队列，yield 流式返回
        loop = asyncio.get_event_loop()
        while True:
            chunk = await loop.run_in_executor(None, q.get)
            if chunk is DONE_SENTINEL:
                break
            yield chunk

        yield f"data: {json.dumps({'type': 'done', 'data': '生成完成'}, ensure_ascii=False)}\n\n"
    
    def get_latest_xmind_file(self) -> str:
        """获取最新生成的 xmind 文件路径（始终使用绝对路径）"""
        xmind_dir = os.path.join(ROOT_DIR, "files", "xmind")
        
        if not os.path.exists(xmind_dir):
            return None
        
        files = [
            os.path.join(xmind_dir, f) 
            for f in os.listdir(xmind_dir) 
            if f.endswith('.xmind')
        ]
        
        if not files:
            return None
        
        self.latest_xmind_file = max(files, key=os.path.getmtime)
        return self.latest_xmind_file


# 单例服务实例
service = TestOutlineService()
