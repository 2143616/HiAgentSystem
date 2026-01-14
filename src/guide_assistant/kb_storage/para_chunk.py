"""YC Guide 段落分块（仅按空行分段）。

用法：
- python para_chunk.py --source_dir <dir> [--out_json <file>]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

try:
    from langchain.schema import Document  # type: ignore
except Exception:
    class Document:  # type: ignore
        def __init__(self, page_content: str, metadata: Optional[dict] = None):
            self.page_content = page_content
            self.metadata = metadata or {}


_PARA_SPLIT_RE = re.compile(r"\n\s*\n+", flags=re.MULTILINE)


def split_by_paragraphs(text: str) -> List[str]:
    """仅按空行分段。会丢弃空段，并做 strip。"""
    if text is None:
        return []
    t = str(text).replace("\r\n", "\n").replace("\r", "\n")
    parts = _PARA_SPLIT_RE.split(t)
    return [p.strip() for p in parts if p and p.strip()]


def _read_docx_text_with_loader(docx_path: Path) -> Optional[str]:
    """优先用项目内 loader 抽取 docx 文本；失败返回 None。"""
    try:
        from src.generate.knowledge_base.document_loaders.mydocloader import (  # type: ignore
            RapidOCRDocLoader,
        )
    except Exception:
        return None

    try:
        loader = RapidOCRDocLoader(file_path=str(docx_path))
        docs = loader.load() or []
        texts = []
        for d in docs:
            content = getattr(d, "page_content", "") or ""
            if content:
                texts.append(str(content))
        joined = "\n\n".join(texts).strip()
        return joined or None
    except Exception:
        return None


def _read_docx_text_with_python_docx(docx_path: Path) -> Optional[str]:
    """兜底：使用 python-docx 抽取段落文本。"""
    try:
        from docx import Document as _DocxDocument  # type: ignore
    except Exception:
        return None

    try:
        doc = _DocxDocument(str(docx_path))
        paras = []
        for p in getattr(doc, "paragraphs", []) or []:
            txt = (p.text or "").strip()
            if txt:
                paras.append(txt)
        joined = "\n\n".join(paras).strip()
        return joined or None
    except Exception:
        return None


def read_text(file_path: Path) -> str:
    """
    抽取文件文本内容。当前重点支持 .docx；其余格式可按需扩展。
    """
    suffix = file_path.suffix.lower()
    if suffix in {".txt", ".md"}:
        return file_path.read_text(encoding="utf-8", errors="ignore")

    if suffix == ".docx":
        text = _read_docx_text_with_loader(file_path)
        if text:
            return text
        text = _read_docx_text_with_python_docx(file_path)
        if text:
            return text
        raise RuntimeError(f"无法抽取 docx 文本（缺少依赖或解析失败）: {file_path}")

    raise ValueError(f"不支持的文件格式: {suffix} ({file_path})")


def iter_files(source_dir: Path, allowed_suffixes: Sequence[str]) -> Iterable[Path]:
    for p in source_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in allowed_suffixes:
            yield p


def build_paragraph_documents(
    source_dir: str,
    allowed_suffixes: Sequence[str] = (".docx", ".txt", ".md"),
    document_type: str = "yc_guide_paragraph",
) -> List[Document]:
    """
    读取目录并生成按段落分块后的 Document 列表。
    """
    base = Path(source_dir).expanduser().resolve()
    if not base.exists():
        raise FileNotFoundError(f"目录不存在: {base}")

    out: List[Document] = []
    for fp in iter_files(base, allowed_suffixes=allowed_suffixes):
        text = read_text(fp)
        paras = split_by_paragraphs(text)
        for idx, para in enumerate(paras):
            out.append(
                Document(
                    page_content=para,
                    metadata={
                        "source_file": str(fp),
                        "chunk_index": idx,
                        "chunk_size": len(para),
                        "document_type": document_type,
                    },
                )
            )
    return out


def _documents_to_jsonable(docs: List[Document]):
    arr = []
    for d in docs:
        arr.append(
            {
                "page_content": getattr(d, "page_content", ""),
                "metadata": getattr(d, "metadata", {}) or {},
            }
        )
    return arr


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="YC Guide 段落分块（仅按空行）")
    parser.add_argument(
        "--source_dir",
        type=str,
        required=True,
        help="源目录（递归扫描 .docx/.txt/.md）",
    )
    parser.add_argument(
        "--out_json",
        type=str,
        default="",
        help="可选：输出 JSON 文件路径（便于验收）",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    docs = build_paragraph_documents(source_dir=args.source_dir)
    print(f"files_dir={args.source_dir}")
    print(f"documents={len(docs)}")
    if docs:
        preview = docs[0].page_content[:200].replace("\n", "\\n")
        print(f"preview[0]={preview}...")

    if args.out_json:
        out_path = Path(args.out_json).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = _documents_to_jsonable(docs)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote={out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

