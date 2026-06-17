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
import yaml
import importlib
from typing import Any, Dict, List, Optional
from langchain_core.tools import BaseTool, ToolException
from pydantic import BaseModel, Field, create_model
# 添加项目根目录到路径
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

#LazyTool 懒加载：Agent 初始化只注册工具信息，真正 LLM 调用函数时才动态 import 代码，减少项目启动耗时；
class LazyTool(BaseTool):
    """
    懒加载工具包装器。
    初始化时仅加载元数据，实际执行时才导入模块和方法，实现渐进式披露。
    """
    name: str
    description: str
    registry_ref: Any = None
    module_path: str = ""
    function_name: str = ""
    args_schema: Optional[type[BaseModel]] = None  # 添加参数 schema 支持

    def _run(self, *args, **kwargs) -> str:
        try:
            # 运行时动态导入，实现代码级的渐进式披露
            module = importlib.import_module(self.module_path)
            func = getattr(module, self.function_name)
            return func(*args, **kwargs)
        except Exception as e:
            raise ToolException(f"Skill {self.name} execution failed: {str(e)}")

    async def _arun(self, *args, **kwargs) -> str:
        # 同步阻塞示例，生产环境建议实现异步
        return self._run(*args, **kwargs)


class SkillRegistry:
    def __init__(self, config_path: str or list):
        self.config_path = config_path
        self.skills_meta: Dict[str, Dict] = {}
        self._load_manifest()

    def _load_manifest(self):
        """加载 YAML 配置并验证依赖"""
        # 支持单个路径或路径列表
        config_paths = self.config_path if isinstance(self.config_path, list) else [self.config_path]
        
        for path in config_paths:
            if not os.path.exists(path):
                raise FileNotFoundError(f"Registry config not found: {path}")
            
            with open(path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
            
            for skill in data.get("skills", []):
                for dep in skill.get("dependencies", []):
                    if dep not in [s["name"] for s in data.get("skills", [])]:
                        print(f"Warning: Dependency {dep} for {skill['name']} not found.")
                
                self.skills_meta[skill["name"]] = skill
                print(f"[Registry] Loaded skill metadata: {skill['name']} v{skill['version']}")

    def get_skill_metadata(self, skill_name: str) -> Optional[Dict]:
        return self.skills_meta.get(skill_name)

    def _build_args_schema(self, func_meta: Dict) -> type[BaseModel]:
        """
        根据函数元数据动态构建 Pydantic 参数模型
        这是关键：让 LLM 知道每个工具需要什么参数
        """
        #拿 yaml 里args_schema；没有参数字典 → 生成无任何字段的空 Pydantic 模型。
        args_schema = func_meta.get("args_schema", {})
        if not args_schema:
            # 默认空参数
            return create_model(
                f"{func_meta['name']}_args",
                __base__=BaseModel
            )

        #不靠注解，纯靠yaml里写的描述文字自动推断数据类型
        fields = {}
        for param_name, param_desc in args_schema.items():
            # 解析参数描述，提取类型信息
            param_type = str
            is_required = "required" in param_desc.lower()
            
            if "object" in param_desc.lower() or "dict" in param_desc.lower():
                param_type = dict
            elif "string" in param_desc.lower():
                param_type = str
            elif "int" in param_desc.lower():
                param_type = int
            elif "bool" in param_desc.lower():
                param_type = bool
            # 使用 Field 添加描述
            # 组装 Pydantic 字段规则
            if is_required:
                fields[param_name] = (param_type, Field(..., description=param_desc))
            else:
                fields[param_name] = (Optional[param_type], Field(None, description=param_desc))
        
        # 动态创建 Pydantic 模型
        #返回一个动态生成的 Pydantic Model 类（type [BaseModel]）
        model_name = f"{func_meta['name']}_args"
        return create_model(model_name, __base__=BaseModel, **fields)

    #按标签过滤技能配置，自动批量生成 LazyTool 工具实例，返回工具列表，直接丢进 BaseAgent 的 tools 参数，给 ReAct 智能体挂载可用工具。
    def get_tools_by_tags(self, tags: List[str]) -> List[BaseTool]:
        """根据标签筛选并返回懒加载工具列表"""
        tools = []
        for name, meta in self.skills_meta.items():
            if any(tag in meta.get("tags", []) for tag in tags):
                for func in meta.get("functions", []):
                    # 构建动态参数模型
                    args_schema = self._build_args_schema(func)
                    
                    tool = LazyTool(
                        name=f"{meta['name']}_{func['name']}",
                        description=f"{func['description']}\n参数说明: {func.get('args_schema', {})}",
                        registry_ref=self,
                        module_path=meta["module_path"],
                        function_name=func["name"],
                        args_schema=args_schema  # 关键：提供参数 schema 让 LLM 理解如何调用
                    )
                    tools.append(tool)
        return tools

    #用DFS 深度优先 + 后序入栈做简易拓扑排序，算出「目标技能需要的全部依赖技能，且依赖在前、自身在后」的加载顺序列表，保证先加载依赖，再加载本体。
    def resolve_dependencies(self, skill_name: str) -> List[str]:
        """解析技能依赖链"""
        # 简化版拓扑排序逻辑
        visited = set()
        stack = []
        def dfs(name):
            if name in visited: return
            visited.add(name)
            meta = self.skills_meta.get(name)
            if meta:
                for dep in meta.get("dependencies", []):
                    dfs(dep)
                stack.append(name)
        dfs(skill_name)
        return stack

