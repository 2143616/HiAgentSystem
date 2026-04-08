#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgentDev
Author  : huxing
Date    : 2026-03-30
"""

import os
import sys
# 设置路径
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
sys.path.insert(0, ROOT_DIR)
# 导入基础模块
from src.core.agent_base import BaseAgent
# 导入工具模块
from src.tools.file_utils_tools import check_file_exists
# 导入注册模块
from src.core.skill_registry import SkillRegistry
# 导入提示词模块
from src.prompts.test_outline_prompts import system_prompt


class TestOutlineAgent(BaseAgent):
    def __init__(self, tools: list):
        # 设计系统提示词：显式工作流 + 渐进式任务

        super().__init__(name="TestOutlineAgent", tools=tools, system_prompt=system_prompt)


def main():
    print("=== 启动 测试大纲 Agent ===")
    
    # 1. 初始化注册中心 - 加载多个 skill 配置
    # 同时加载 xmind 和 file 工具
    registry = SkillRegistry([
        os.path.join(ROOT_DIR, "src", "skills", "config", "xmind_skill.yml"),
    ])
    
    # 2. 获取工具 (渐进式披露：此时只加载了元数据，未导入具体代码)
    # 加载 xmind 和 file 相关的工具
    tools = registry.get_tools_by_tags(["xmind"])
    tools.append(check_file_exists)
    print(f"已加载工具元数据：{[t.name for t in tools]}")
    
    # 3. 实例化需求 Agent
    agent = TestOutlineAgent(tools=tools)
    
    # 4. 构造输入任务
    task_input = """
    任务：编写一个电商后台管理系统的测试需求大纲。
    结构化需求：
    1. 用户管理 (登录，注册，权限)
    2. 商品管理 (上架，下架，库存)
    3. 订单管理 (查询，发货)
    
    测试大纲模板：
    - 功能测试
    - 性能测试
    - 安全测试
    
    请生成 xmind 文件 "test_260331"，然后检查文件是否生成成功。
    """
    
    print("\n=== 开始执行任务 ===")
    
    # 5. 流式执行
    try:
        for message in agent.stream(task_input):
            if hasattr(message, 'content') and message.content:
                print(f"Agent: {message.content}")
            elif hasattr(message, 'tool_calls') and message.tool_calls:
                # 此时才会真正触发 skill 的代码加载
                tool_names = [tc['name'] for tc in message.tool_calls]
                print(f"\n[系统] 检测到工具调用，正在加载技能实现：{tool_names}")
                
    except Exception as e:
        print(f"执行出错：{e}")

if __name__ == '__main__':
    main()