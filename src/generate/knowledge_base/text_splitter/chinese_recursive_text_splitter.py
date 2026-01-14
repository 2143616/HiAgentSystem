"""
中文递归文本分割器

基于self-chatchat的ChineseRecursiveTextSplitter实现
针对中文文档特点进行优化的递归文本分割
"""

import logging
import re
from typing import Any, List, Optional

from langchain.text_splitter import RecursiveCharacterTextSplitter


def _split_text_with_regex_from_end(
    text: str, separator: str, keep_separator: bool
) -> List[str]:
    """
    使用正则表达式从文本末尾开始分割
    
    Args:
        text: 待分割的文本
        separator: 分隔符
        keep_separator: 是否保留分隔符
        
    Returns:
        List[str]: 分割后的文本列表
    """
    # 现在我们有了分隔符，分割文本
    if separator:
        if keep_separator:
            # 模式中的括号在结果中保留分隔符
            _splits = re.split(f"({separator})", text)
            splits = ["".join(i) for i in zip(_splits[0::2], _splits[1::2])]
            if len(_splits) % 2 == 1:
                splits += _splits[-1:]
        else:
            splits = re.split(separator, text)
    else:
        splits = list(text)
    return [s for s in splits if s != ""]


class ChineseRecursiveTextSplitter(RecursiveCharacterTextSplitter):
    """
    中文递归文本分割器
    
    继承自LangChain的RecursiveCharacterTextSplitter，
    针对中文文档的特点进行优化，提供更好的分割效果
    
    主要特点：
    1. 针对中文标点符号优化分割逻辑
    2. 支持保留分隔符
    3. 递归分割处理长文本
    4. 自动清理多余换行符
    """
    
    def __init__(
        self,
        separators: Optional[List[str]] = None,
        keep_separator: bool = True,
        is_separator_regex: bool = True,
        **kwargs: Any,
    ) -> None:
        """
        初始化中文递归文本分割器
        
        Args:
            separators: 分隔符列表，默认使用中文优化的分隔符
            keep_separator: 是否保留分隔符
            is_separator_regex: 分隔符是否为正则表达式
            **kwargs: 其他参数传递给父类
        """
        super().__init__(keep_separator=keep_separator, **kwargs)
        
        # 针对中文文档优化的分隔符层次结构（从粗到细）
        # 说明：不要仅用双换行，避免无\n\n时无法分块
        self._separators = separators or [
            "\n\n",        # 段落分隔
            "\n",          # 行分隔
            "。|！|？",     # 中文句读
            "；",           # 分号
            "，",           # 逗号
        ]
            
        self._is_separator_regex = is_separator_regex

    def _split_text(self, text: str, separators: List[str]) -> List[str]:
        """
        分割输入文本并返回文本块
        
        Args:
            text: 输入文本
            separators: 分隔符列表
            
        Returns:
            List[str]: 分割后的文本块列表
        """
        final_chunks = []
        # 获取合适的分隔符
        separator = separators[-1]
        new_separators = []
        
        for i, _s in enumerate(separators):
            _separator = _s if self._is_separator_regex else re.escape(_s)
            if _s == "":
                separator = _s
                break
            if re.search(_separator, text):
                separator = _s
                new_separators = separators[i + 1 :]
                break

        _separator = separator if self._is_separator_regex else re.escape(separator)
        splits = _split_text_with_regex_from_end(text, _separator, self._keep_separator)

        # 合并文本块，递归分割较长的文本
        _good_splits = []
        _separator = "" if self._keep_separator else separator
        
        for s in splits:
            if self._length_function(s) < self._chunk_size:
                _good_splits.append(s)
            else:
                if _good_splits:
                    merged_text = self._merge_splits(_good_splits, _separator)
                    final_chunks.extend(merged_text)
                    _good_splits = []
                    
                if not new_separators:
                    final_chunks.append(s)
                else:
                    other_info = self._split_text(s, new_separators)
                    final_chunks.extend(other_info)
                    
        if _good_splits:
            merged_text = self._merge_splits(_good_splits, _separator)
            final_chunks.extend(merged_text)
            
        # 清理结果：去除多余换行符和空白文本块
        return [
            re.sub(r"\n{2,}", "\n", chunk.strip())
            for chunk in final_chunks
            if chunk.strip() != ""
        ]


if __name__ == "__main__":
    """
    测试代码示例
    """
    text_splitter = ChineseRecursiveTextSplitter(
        keep_separator=True, 
        is_separator_regex=True, 
        chunk_size=200, 
        chunk_overlap=20
    )
    
    # 测试文本
#     test_text = """平台公共服务[publicService]
# 平台公共服务是使用平台提供的基础公共服务，包括使用平台的用户管理，项目使用过程中涉及到的各种模板的管理。

# 用户管理[publicService, CltUserList]
# 用户管理，用于添加用户信息、修改用户信息、启用/禁用用户、关联用户角色、重置密码等操作。"""
    

    # 从data/temp目录加载实际文档进行测试
    import os
    from pathlib import Path
    
    # 获取项目根目录
    current_dir = Path(__file__).parent
    project_root = current_dir.parent.parent.parent.parent
    temp_file_path = project_root / "data" / "temp" / "doc_parse_商票系统业务知识01（自己积累）.txt"
    # 读取文件并提取page_content
    content = temp_file_path.read_text(encoding='utf-8')
    # 简单提取page_content内容
    start = content.find("page_content='") + 14
    end = content.rfind("')")
    test_text = content[start:end].replace('\\n', '\n')
    
    print(f"加载文档成功，内容长度: {len(test_text)} 字符")
    print(f"文档前100字符预览: {test_text[:100]}...")

    chunks = text_splitter.split_text(test_text)
    print("分割结果：")
    for i, chunk in enumerate(chunks, 1):
        print(f"\n=== 文本块 {i} ===")
        print(chunk)
        print(f"长度: {len(chunk)} 字符") 

