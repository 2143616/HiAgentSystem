from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

from langchain.schema import Document

# 尝试复用现有文档加载器以保持解析一致性（doc/docx 等）
try:
    from src.generate.knowledge_base.document_loaders.mydocloader import RapidOCRDocLoader  # type: ignore
except Exception:
    RapidOCRDocLoader = None  # type: ignore


def _load_texts_from_dir(source_dir: str) -> List[Tuple[str, str]]:
    """
    遍历目录，返回 (file_path, merged_text) 列表。
    - .txt 直接读取
    - 其他扩展名（如 .doc/.docx）在可用时用 RapidOCRDocLoader 解析后合并文本
    """
    texts: List[Tuple[str, str]] = []
    base = Path(source_dir or "").resolve()
    if not base.exists():
        return texts
    for p in base.rglob("*"):
        if not p.is_file():
            continue
        suffix = p.suffix.lower()
        try:
            if suffix in {".txt", ""}:
                content = p.read_text(encoding="utf-8", errors="ignore")
                texts.append((str(p), content))
            else:
                if RapidOCRDocLoader is None:
                    # 加载器不可用时跳过复杂格式
                    continue
                loader = RapidOCRDocLoader(file_path=str(p))
                docs = loader.load()  # List[Document]
                merged = "\n".join(d.page_content for d in (docs or []))
                if merged:
                    texts.append((str(p), merged))
        except Exception:
            # 单文件失败不影响整体
            continue
    return texts


def _paragraph_split(text: str) -> List[str]:
    parts = [seg.strip() for seg in (text or "").split("\n\n")]
    return [seg for seg in parts if seg]


def build_docs_by_paragraph(source_dir: str) -> List[Document]:
    """
    仅按“\\n\\n”段落切分，构造用于入库的 Document 列表。
    metadata:
      - source_file: 原文件路径
      - chunk_index: 段索引
      - chunk_size: 段长度
      - document_type: 固定为 'yc_guide_paragraph'
    """
    documents: List[Document] = []
    for file_path, text in _load_texts_from_dir(source_dir):
        chunks = _paragraph_split(text)
        for idx, chunk in enumerate(chunks):
            documents.append(
                Document(
                    page_content=chunk,
                    metadata={
                        "source_file": file_path,
                        "chunk_index": idx,
                        "chunk_size": len(chunk),
                        "document_type": "yc_guide_paragraph",
                    },
                )
            )
    return documents


