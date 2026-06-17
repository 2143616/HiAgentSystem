#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : HiAgentSystem
Tool    : doc2json — Word 文档解析，基于 python-docx 提取标题和正文，输出紧凑 JSON
Author  : hyl
Date    : 2026-06-17

依赖: pip install python-docx
"""

import json
import logging
import os
import re
import sys
from typing import Any

from docx import Document

logger = logging.getLogger(__name__)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


# ================================================================
#  工具函数
# ================================================================

def _heading_level(style_name: str) -> int | None:
    """从段落样式名中提取标题级别，非标题返回 None。"""
    # 匹配英文 Heading N 或中文 标题 N（可能嵌套在长样式名中，如 "样式 标题 2 + 宋体"）
    m = re.search(r'(?:[Hh]eading|标题)\s*(\d+)', style_name)
    # 三元表达式：匹配对象存在则转数字返回，否则返回None
    return int(m.group(1)) if m else None


# ================================================================
#  章节树构建
# ================================================================

def _build_sections(paragraphs) -> list[dict[str, Any]]:
    """遍历 docx 段落，构建 {title, content} 章节树。"""
    sections: list[dict[str, Any]] = []     # 最终根章节列表，顶层一级标题都存在这里
    stack: list[dict[str, Any]] = []        # 栈：保存当前所有祖先标题节点（路径链）
    levels: list[int] = []                  # 栈对应每个标题的层级，和stack一一对应

    #遍历所有段落，跳过空文本
    for para in paragraphs:
        text = para.text.strip()
        if not text:
            continue
        #判断是否为标题以及标题等级
        level = _heading_level(para.style.name)
        if level is not None:
            # --- 标题节点 ---
            node: dict[str, Any] = {"title": text, "content": []}
            # 循环弹出栈中层级 >= 当前level的标题（同级/上级全部出栈）
            while levels and levels[-1] >= level:
                levels.pop()
                stack.pop()
            if stack:# 栈非空：当前标题作为栈顶标题的子节点
                stack[-1]["content"].append(node)
            else:# 栈为空：当前标题是顶层一级标题，放入根sections
                sections.append(node)
            stack.append(node)
            levels.append(level)
        else:
            # --- 普通段落 ---
            leaf = {"text": text}
            if stack:# 1. 存在标题栈：挂到最后一级标题的content里
                stack[-1]["content"].append(leaf)
            elif sections:# 2. 栈空但已有顶层章节：追加到最后一个顶层章节末尾
                sections[-1].setdefault("content", []).append(leaf)
            else:# 3. 完全没有任何标题：自动创建「前言」顶层章节存放正文
                sections.append({"title": "前言", "content": [leaf]})

    # 清理空 content
    def _clean(nodes):
        for n in nodes:
            if not n.get("content"):
                n.pop("content", None)
            else:
                _clean(n["content"])

    _clean(sections)
    return sections


# ================================================================
#  主函数 & 文件输出
# ================================================================

def _validate_docx(path: str):
    if not os.path.exists(path):
        raise FileNotFoundError(f"File not found: {path}")
    if not path.lower().endswith(".docx"):
        raise ValueError(f"Not a .docx file: {path}")


def convert_docx_to_json(file_path: str) -> dict[str, Any]:
    """将 .docx 转换为结构化 JSON。"""
    _validate_docx(file_path)
    doc = Document(file_path)
    return {"sections": _build_sections(doc.paragraphs)}


def docx_to_json_file(file_path: str, output_path: str = None) -> str:
    """将 .docx 转为 JSON 并写入文件。默认输出到 files/JSON/。"""
    result = convert_docx_to_json(file_path)
    if output_path is None:
        output_path = os.path.join(ROOT, "files", "JSON",
                                   f"{os.path.splitext(os.path.basename(file_path))[0]}.json")
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    logger.info("JSON 已写入: %s", output_path)
    return output_path


# ================================================================
#  测试入口
# ================================================================

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    test_file = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        ROOT, "files", "doc", "业务需求说明书-测试资产中心建设需求2.docx")

    print(f"📄 {test_file}")
    result = convert_docx_to_json(test_file)
    s = result["sections"]
    print(f"章节: {len(s)}")
    if s:
        print("章节:", " → ".join(x["title"] for x in s[:10]),
              f"...共{len(s)}个" if len(s) > 10 else "")

    out = docx_to_json_file(test_file,
                            sys.argv[sys.argv.index("-o") + 1] if "-o" in sys.argv else None)
    print(f"✅ {out}")
