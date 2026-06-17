import os
import sys
import json
from langchain_core.messages import HumanMessage

# 设置路径
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
sys.path.insert(0, ROOT_DIR)
# 导入基础模块 ReAct Agent 引擎
from src.core.agent_base import BaseAgent
# 导入注册模块 文件检查工具
from src.tools.file_utils_tools import check_file_exists
# 导入工具模块 YAML → LazyTool 注册中心
from src.core.skill_registry import SkillRegistry
# 导入提示词模块
from src.prompts.test_outline_prompts import system_prompt

# 直接调用父类 BaseAgent 的构造函数
# 父类会做三件事：
#   1. 从 config.yml 读取 LLM 配置（DashScope qwen-max）
#   2. 用 create_react_agent(model, tools) 创建 ReAct Agent
#      → Agent 自带"思考→调用工具→拿结果→再思考"能力
#   3. 注入 system_prompt 作为角色设定
class TestOutlineAgent(BaseAgent):
    def __init__(self, tools: list):
        super().__init__(name="TestOutlineAgent", tools=tools, system_prompt=system_prompt)

# ReAct Agent的核心思想：
# 思考（Reasoning）→ 行动（Acting）→ 观察（Observation）→ 再思考...


def main():
    print("=== 启动 测试大纲 Agent ===")

    # 1. 初始化注册中心
    registry = SkillRegistry([
        os.path.join(ROOT_DIR, "src", "skills", "config", "xmind_skill.yml"),
    ])
    #     ↓ 内部流程：
    #     ↓   读取 xmind_skill.yml → 解析 skills 列表
    #     ↓   存入 registry.skills_meta = {
    #     ↓       "xmind_converter": {
    #     ↓           "module_path": "src.skills.general.xmind.xmind_skill",
    #     ↓           "functions": [
    #     ↓               {"name": "xmind_to_json", "args_schema": {...}},
    #     ↓               {"name": "json_to_xmind", "args_schema": {...}},
    #     ↓           ]
    #     ↓       }
    #     ↓   }

    # 2. 获取工具
    tools = registry.get_tools_by_tags(["xmind"])
    #     ↓ 内部流程：
    #     ↓   遍历 skills_meta，找 tags 包含 "xmind" 的技能
    #     ↓   为每个 function 创建 LazyTool 实例：
    #     ↓     LazyTool(name="xmind_converter_json_to_xmind",
    #     ↓              module_path="src.skills.general.xmind.xmind_skill",
    #     ↓              function_name="json_to_xmind",
    #     ↓              args_schema=<Pydantic Model>)
    #     ↓   返回 [xmind_to_json工具, json_to_xmind工具]
    tools.append(check_file_exists)
    #     tools = [xmind_converter_xmind_to_json,
    #              xmind_converter_json_to_xmind,
    #              check_file_exists]
    print(f"已加载工具元数据：{[t.name for t in tools]}")

    # 3. 实例化 Agent
    agent = TestOutlineAgent(tools=tools)
    #     ↓ BaseAgent.__init__ 内部：
    #     ↓   1. init_chat_model() → 连接 DashScope qwen-max
    #     ↓   2. create_react_agent(model, tools, checkpointer)
    #     ↓      生成 ReAct 引擎：LLM 遇到问题时自动决定调用哪个工具

    # 4. 读取 JSON 文档，直接使用原始数据生成测试大纲（不提取章节树）
    json_path = os.path.join(ROOT_DIR, "files", "JSON", "业务需求说明书-测试资产中心建设需求2.json")
    with open(json_path, "r", encoding="utf-8") as f:
        doc = json.load(f)

    # def strip_tree(nodes):
    #     """递归提取章节树，title → title（仅含题，不含正文段落）。"""
    #     result = []
    #     for n in nodes:
    #         item = {"title": n["title"]}
    #         children = [c for c in n.get("content", []) if "title" in c]
    #         if children:
    #             item["children"] = strip_tree(children)
    #         result.append(item)
    #     return result
    #
    # task_input_r = strip_tree(doc["sections"])
    input_str = (
        "使用下面的 JSON 数据，生成.xmind格式的测试大纲：\n\n"
        + json.dumps(doc["sections"], ensure_ascii=False)
    )
    print(f"输入大小: {len(input_str)} 字符")

    print("\n=== 开始执行任务 ===")

    # 5. 直接传【纯字符串】，不要包列表、不要传消息对象
    try:
        for message in agent.stream(input_str):
            if hasattr(message, 'content') and message.content:
                print(f"Agent: {message.content}")
            elif hasattr(message, 'tool_calls') and message.tool_calls:
                tool_names = [tc['name'] for tc in message.tool_calls]
                print(f"\n[系统] 检测到工具调用，正在加载技能实现：{tool_names}")

    except Exception as e:
        print(f"执行出错：{e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
    # 输出的user_info.xmind中 user_info 是 LLM 自己起的名字，不是代码里写的。

    # 代码里传给 Agent 的是：
    #
    # task_input_r = {"name": "小明", "age": 20, "hobby": ["看书", "运动"]}
    # input_str = json.dumps(task_input_r, ensure_ascii=False)
    # → '{"name": "小明", "age": 20, "hobby": ["看书", "运动"]}'
    #
    # 系统提示词（test_outline_prompts.py）只告诉 LLM：
    #
    # 调用 json_to_xmind 工具，传入 file_name 参数（不含扩展名）
    #
    # LLM 看到内容是姓名/年龄/爱好，认为这是"用户信息"，于是自己决定 file_name="user_info"。你换输入 {"name": "李四"}，LLM 可能起名叫 lisi_info 或 user_info，取决于它自己的判断。