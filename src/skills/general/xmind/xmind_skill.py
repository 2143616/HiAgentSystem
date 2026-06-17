#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import os
import zipfile
from typing import Any
import xmind
import yaml
CURRENT_FILE = os.path.abspath(__file__)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_FILE)))))
CONFIG_PATH = os.path.join(ROOT_DIR, "config.yml")

with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)

def xmind_to_json(file_path: str) -> str:
    """
    输入原生 xmind 文件，解析为 json 格式
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    # 加载已有文件
    workbook = xmind.load(file_path)
    sheet = workbook.getPrimarySheet()
    data = _parse_sheet(sheet)
    return json.dumps(data, ensure_ascii=False, indent=2)

def _parse_sheet(sheet):
    # 递归解析逻辑简化版
    root_topic = sheet.getRootTopic()
    return {
        "title": root_topic.getTitle(),
        "children": [_parse_topic(t) for t in root_topic.getSubTopics() or []]
    }

def _parse_topic(topic):
    return {
        "title": topic.getTitle(),
        "children": [_parse_topic(t) for t in topic.getSubTopics() or []]
    }

def json_to_xmind(json_data: Any, file_name: str) -> str:
    """
    输入 json，生成原生格式的 xmind 文件
    """
    if isinstance(json_data, str):
        data = json.loads(json_data)
    else:
        data = json_data

    # 确保输出目录存在（使用 ROOT_DIR 拼接为绝对路径）
    xmind_output_dir = os.path.join(ROOT_DIR, config["FileUrl"]["base_dir"], "xmind")
    os.makedirs(xmind_output_dir, exist_ok=True)
    output_path = os.path.join(xmind_output_dir, file_name + ".xmind")

    # xmind.load() 会自动创建新文件如果路径不存在
    workbook = xmind.load(output_path)
    
    # 获取主画布
    sheet = workbook.getPrimarySheet()
    root = sheet.getRootTopic()
    
    # 构建主题结构
    _build_topic(root, data)
    
    # 保存文件
    xmind.save(workbook, path=output_path)

    # 补充 META-INF/manifest.xml（xmind 库对新建文件不会自动生成，缺失会导致 XMind 打开闪退）
    _inject_manifest(output_path)

    return output_path

MANIFEST_XML_CONTENT = """<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<manifest xmlns="urn:xmind:xmap:xmlns:manifest:1.0">
    <file-entry full-path="content.xml" media-type="text/xml"/>
    <file-entry full-path="META-INF/" media-type=""/>
    <file-entry full-path="META-INF/manifest.xml" media-type="text/xml"/>
    <file-entry full-path="styles.xml" media-type="text/xml"/>
    <file-entry full-path="comments.xml" media-type="text/xml"/>
</manifest>
"""


def _inject_manifest(xmind_path: str) -> None:
    """
    xmind 库保存新文件时不会写入 META-INF/manifest.xml，
    缺失该文件会导致 XMind 客户端打开后闪退。
    此函数在已生成的 xmind(zip) 中补充该文件。
    """
    if not os.path.exists(xmind_path):
        return
    with zipfile.ZipFile(xmind_path, "a", zipfile.ZIP_DEFLATED) as zf:
        if "META-INF/manifest.xml" not in zf.namelist():
            zf.writestr("META-INF/manifest.xml", MANIFEST_XML_CONTENT)


def _build_topic(parent_topic, data):
    if isinstance(data, dict):
        if "title" in data:
            parent_topic.setTitle(data["title"])
        # 兼容 content（doc2json 格式）和 children（xmind 标准格式）
        items = data.get("children") or data.get("content") or []
        for child in items:
            if isinstance(child, dict) and "text" in child and "title" not in child:
                # doc2json 叶子节点 {"text": "..."} → 转为 xmind 叶子
                child = {"title": child["text"]}
            sub = parent_topic.addSubTopic()
            _build_topic(sub, child)
    elif isinstance(data, str):
        parent_topic.setTitle(data)


if __name__ == "__main__":
    # 测试用例
    # 示例 1: 项目计划 - 多层嵌套结构
    project_data = {
        "title": "项目计划",
        "children": [
            {
                "title": "需求分析",
                "children": [
                    {"title": "用户调研"},
                    {"title": "竞品分析"},
                    {"title": "需求文档"}
                ]
            },
            {
                "title": "开发阶段",
                "children": [
                    {"title": "前端开发"},
                    {"title": "后端开发"},
                    {"title": "接口联调"}
                ]
            },
            {
                "title": "测试上线",
                "children": [
                    {"title": "功能测试"},
                    {"title": "性能测试"},
                    {"title": "正式发布"}
                ]
            }
        ]
    }
    output_path = json_to_xmind(project_data, "test_example")
    print(f"XMind 文件已生成: {output_path}")
