"""
YC Guide 知识处理器

职责：
- 从 data/raw/documents/yc_guide/content 读取文档
- 复用 general_knowledge 的分块方式（ChineseRecursiveTextSplitter + 可选标题增强）
- 返回用于向量化的 Document 列表
"""

from __future__ import annotations

from typing import List

from langchain.schema import Document

# 复用通用知识的处理逻辑
from src.generate.knowledge_base.general_knowledge.general_kb_processor import (
    GeneralKnowledgeProcessor,
)
from src.guide_assistant.kb_storage.kb_config import load_guide_assistant_config


def process_yc_guide_documents(
    source_dir: str,
    chunk_size: int = 200,
    chunk_overlap: int = 20,
    enable_title_enhance: bool = True,
    enable_desensitization: bool = False,
) -> List[Document]:
    """
    处理 YC Guide 文档目录，生成分块后的 Document 列表。

    Args:
        source_dir: 文档目录（必填）
        chunk_size: 分块大小
        chunk_overlap: 分块重叠
        enable_title_enhance: 是否启用标题增强
        enable_desensitization: 是否启用脱敏
    """
    dir_path = source_dir

    processor = GeneralKnowledgeProcessor(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        enable_title_enhance=enable_title_enhance,
        enable_desensitization=enable_desensitization,
    )

    documents = processor.load_documents_from_directory(dir_path)
    return documents


