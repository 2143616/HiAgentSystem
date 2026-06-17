# XMind Converter Skill

## 描述
提供 XMind 文件与 JSON 数据的双向转换能力，支持 Agent 进行需求大纲的持久化存储。

## 依赖
- Python Package: `XMind` (https://pypi.org/project/XMind/)
- 环境：Python 3.8+

## 功能列表
1. `xmind_to_json`: 读取 `.xmind` 文件，提取内容结构为 JSON。
2. `json_to_xmind`: 接收标准 JSON 结构，保存为 `.xmind` 文件。
3. `check_file_exists`: 检查文件是否存在并获取详细信息。

## 使用示例
```python
from skills.xmind_skill import json_to_xmind
data = {"root": {"title": "Demo"}}
json_to_xmind(data, "output.xmind")
