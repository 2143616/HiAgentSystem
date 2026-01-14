# chunk.py —— 仅作为子模块被调用；不包含任何路径/默认常量
import json, re
from pathlib import Path
from typing import List, Dict, Any

try:
    from langchain_text_splitters import ChineseRecursiveTextSplitter as _Splitter
except Exception:
    from langchain_text_splitters import RecursiveCharacterTextSplitter as _Splitter

SEPARATORS: List[str] = ["\n\n", "\n", "。", "！", "？"]
_ONLY_PUNCT_RE = re.compile(r'^[\s，,；;。\.!！\?？、:：…—\-]+$')
_LEADING_PUNCT_RE = re.compile(r'^[\s，,；;。\.!！\?？、:：…—\-]+')

def _load_json(path: Path) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def _ensure_parent(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)

def _chunk_text(text: str, size: int, overlap: int) -> List[str]:
    splitter = _Splitter(chunk_size=size, chunk_overlap=overlap, separators=SEPARATORS)
    return splitter.split_text(text)

def _is_only_punct(s: str) -> bool:
    return bool(_ONLY_PUNCT_RE.fullmatch(s))

def _clean_leading_punct(s: str) -> str:
    return _LEADING_PUNCT_RE.sub("", s).strip()

def chunk_main(cfg) -> None:
    """
    使用集中配置 cfg：
      - 输入：cfg.OUT_JSON_FULL
      - 输出：cfg.CHUNKS_JSON
      - 参数：cfg.CHUNK_SIZE / cfg.CHUNK_OVERLAP
    """
    data = _load_json(cfg.OUT_JSON_FULL)
    items = [
        it for it in data
        if it.get("is_leaf", False) and (it.get("content") or "").strip()
    ]

    all_chunks: List[Dict[str, Any]] = []
    global_id = 1

    for it in items:
        # 表格类型直接透传为一个 chunk，保持完整性
        if (it.get("type") or "").lower() == "table":
            ch = (it.get("content") or "").strip()
            if not ch:
                continue
            all_chunks.append({
                "data_id": global_id,
                "chunk_text": ch,
                "chunk_len": len(ch),
                "demand_list_id": it.get("demand_id"),
                "demand_name": it.get("demand_name"),
                "is_part": False,
                "part_id": 0,
                "name_path": it.get("name_path"),
                "demand_doc_name": it.get("demand_doc_name"),
                "demand_url": it.get("demand_url"),
                "type": "table"
            })
            global_id += 1
            continue

        desc = (it.get("content") or "").strip()
        # 使用通用分块器（递归字符切分）+ 配置的 chunk_size/overlap
        pieces = _chunk_text(desc, cfg.CHUNK_SIZE, cfg.CHUNK_OVERLAP)

        cleaned: List[str] = []
        for p in pieces:
            p = (p or "").strip()
            if not p:
                continue
            p = _clean_leading_punct(p)
            if not p or _is_only_punct(p):
                continue
            cleaned.append(p)

        if not cleaned:
            continue

        # 如果被切成多个段，则标记为拆分；
        # 单段但文本被分块器裁剪（首块不等于原文）也视为拆分
        is_part_flag = (len(cleaned) > 1) or (cleaned[0] != desc)

        for part_i, ch in enumerate(cleaned):
            chunk_len = len(ch)
            if chunk_len > cfg.CHUNK_SIZE:
                print(f"[警告] data_id={global_id} 长度={chunk_len} 超过 CHUNK_SIZE={cfg.CHUNK_SIZE}，预览: {ch[:30]}...")

            all_chunks.append({
                "data_id": global_id,
                "chunk_text": ch,
                "chunk_len": chunk_len,
                "demand_list_id": it.get("demand_id"),
                "demand_name": it.get("demand_name"),
                "is_part": is_part_flag,
                "part_id": part_i,
                "name_path": it.get("name_path"),
                "demand_doc_name": it.get("demand_doc_name"),
                "demand_url": it.get("demand_url"),
            })
            global_id += 1

    _ensure_parent(cfg.CHUNKS_JSON)
    with open(cfg.CHUNKS_JSON, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    print(f"done. parts={len(all_chunks)} -> {cfg.CHUNKS_JSON}")
