#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文件工具 Skill - 提供文件系统相关操作
"""
from langchain_core.tools import tool
import os
import yaml
CURRENT_FILE = os.path.abspath(__file__)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(CURRENT_FILE)))
CONFIG_PATH = os.path.join(ROOT_DIR, "config.yml")

with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)

@tool
def check_file_exists(file_type: str, file_name: str) -> str:
    """
    检查指定路径的文件是否存在
    
    参数:
        file_type (str): 文件类型，如 "xmind"，对应文件在 file 目录下的子目录
        file_name (str): 文件名，如 "test.xmind"
    
    返回:
        str: 检查结果描述
             - 文件存在时返回文件详细信息（大小、修改时间等）
             - 文件不存在时返回明确的未找到提示
    
    使用示例:
        >>> check_file_exists("xmind", "test_260330.xmind")
        '文件存在: file/xmind/test_260330.xmind\\n大小: 15.2 KB\\n修改时间: 2026-03-30 19:30:00'
    """
    # 规范化路径（以项目根目录为基准，避免 CWD 变化导致路径错误）
    file_dir = os.path.join(ROOT_DIR, config["FileUrl"]["base_dir"], file_type)
    file_path = os.path.abspath(os.path.join(file_dir, file_name))

    # 兜底：file_name 不带扩展名时自动补上
    if not os.path.exists(file_path) and not file_name.endswith(f".{file_type}"):
        alt_path = os.path.abspath(os.path.join(file_dir, f"{file_name}.{file_type}"))
        if os.path.exists(alt_path):
            file_path = alt_path

    if os.path.exists(file_path):
        if os.path.isfile(file_path):
            # 获取文件信息
            size = os.path.getsize(file_path)
            size_str = f"{size / 1024:.1f} KB" if size > 1024 else f"{size} bytes"
            mtime = os.path.getmtime(file_path)
            from datetime import datetime
            mtime_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
            
            return (
                f"✅ 文件存在: {file_path}\\n"
                f"   大小: {size_str}\\n"
                f"   修改时间: {mtime_str}"
            )
        else:
            return f"⚠️ 路径存在但不是文件: {file_path}"
    else:
        # 检查父目录是否存在，给出更友好的提示
        parent_dir = os.path.dirname(file_path)
        if parent_dir and not os.path.exists(parent_dir):
            return (
                f"❌ 文件不存在: {file_path}\\n"
                f"   原因: 父目录 '{os.path.dirname(file_path)}' 也不存在"
            )
        return f"❌ 文件不存在: {file_path}"

@tool
def list_directory(file_type: str) -> str:
    """
    列出指定目录下的文件列表
    
    参数:
        file_type (str): 文件类型，如 "xmind"，对应文件在 file 目录下的子目录
    
    返回:
        str: 目录内容列表
    """
    dir_path = os.path.join(ROOT_DIR, config["FileUrl"]["base_dir"], file_type)
    if not os.path.exists(dir_path):
        return f"目录不存在: {dir_path}"
    
    if not os.path.isdir(dir_path):
        return f"路径不是目录: {dir_path}"
    
    files = os.listdir(dir_path)
    if not files:
        return f"目录为空: {dir_path}"
    
    result = f"📁 目录: {dir_path}\\n"
    for i, f in enumerate(files, 1):
        full_f = os.path.join(dir_path, f)
        if os.path.isfile(full_f):
            size = os.path.getsize(full_f)
            size_str = f"{size / 1024:.1f} KB" if size > 1024 else f"{size} B"
            result += f"   {i}. 📄 {f} ({size_str})\\n"
        else:
            result += f"   {i}. 📂 {f}/\\n"
    
    return result.strip()


if __name__ == "__main__":
    # 测试文件存在性
    file_type = "xmind"
    file_name = "test_260330.xmind"
    print(list_directory(file_type))
    print()
    print(check_file_exists(file_type, file_name))
    
    
