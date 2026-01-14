# doc_parser.py
import re
from typing import List, Dict, Optional, Tuple
from docx import Document

# ----------------- 工具函数 -----------------
def heading_level_from_style(style_name: str) -> Optional[int]:
    if not style_name:
        return None
    s = style_name.strip().lower()
    m = re.match(r"heading\s*(\d+)", s) or re.match(r"heading(\d+)", s)
    if m: return int(m.group(1))
    m = re.match(r"标题\s*(\d+)", s) or re.match(r"标题(\d+)", s)
    if m: return int(m.group(1))
    return None


# ----------------- 主逻辑：解析文档结构 -----------------
def parse_doc_structure(docx_path: str):
    """
    统一的文档解析逻辑：
      1) 遍历整篇，收集所有标题
      2) 找出“子标题数量最多”的一级标题，作为根章节
      3) 在该章节内建树（父子关系）
      4) 叶子识别（DUP3 + 二级兜底）
    返回 dict 包含：
      headings, parent, children, leaf_nodes, text_map, level_map
    """
    doc = Document(docx_path)

    # 1) 收集所有标题
    headings: List[Tuple[int, int, str]] = []
    for i, para in enumerate(doc.paragraphs):
        lvl = heading_level_from_style(getattr(para.style, "name", "") or "")
        if lvl is None: continue
        txt = (para.text or "").strip()
        if not txt: continue
        headings.append((i, lvl, txt))

    if not headings:
        return {
            "headings": [], "parent": {}, "children": {},
            "leaf_nodes": [], "text_map": {}, "level_map": {}
        }

    # 2) 找一级标题范围 & 选“目录最多”的一章
    level1 = [h for h in headings if h[1] == 1]
    best_start, best_end, max_count = None, len(doc.paragraphs), -1
    for idx, (i, lvl, txt) in enumerate(level1):
        start = i
        end = level1[idx+1][0] if idx+1 < len(level1) else len(doc.paragraphs)
        # 子标题数量
        sub_count = sum(1 for (j, l, _) in headings if j > start and j < end and l > lvl)
        if sub_count > max_count:
            max_count = sub_count
            best_start, best_end = start, end

    # 只保留该章节内的标题
    headings = [h for h in headings if best_start <= h[0] < best_end]

    head_idxs = [i for (i, _, _) in headings]
    # 绝对层级映射（用于父子关系判定）
    level_abs_map = {i: lvl for (i, lvl, _) in headings}
    text_map = {i: txt for (i, _, txt) in headings}

    # 3) 父子关系
    parent: Dict[int, Optional[int]] = {}
    children: Dict[int, List[int]] = {i: [] for i in head_idxs}
    st: List[int] = []
    for i, lvl, _ in headings:
        while st and level_abs_map[st[-1]] >= lvl:
            st.pop()
        if st:
            parent[i] = st[-1]
            children[st[-1]].append(i)
        else:
            parent[i] = None
        st.append(i)

    # 生成相对层级映射（从 0 开始）
    min_level = min(level_abs_map.values())
    level_map = {i: (level_abs_map[i] - min_level) for i in head_idxs}

    # 4) 叶子识别（基于相对层级）
    deepest = max(level_map.values())
    deepest_nodes = [i for i in head_idxs if level_map[i] == deepest]

    def _norm_title(i: int) -> str:
        return re.sub(r"\s+", "", (text_map[i] or "")).lower()

    dup3 = False
    if deepest_nodes:
        from collections import Counter
        c = Counter(_norm_title(i) for i in deepest_nodes if _norm_title(i))
        dup3 = any(v >= 3 for v in c.values())

    if dup3:
        leaf_nodes = sorted({parent[i] for i in deepest_nodes if parent[i] is not None})
    else:
        leaf_nodes = [i for i in head_idxs if not children[i]]

    # 二级兜底
    two_level_parents = [
        p for p in head_idxs
        if children[p] and all(len(children[ch]) == 0 for ch in children[p])
    ]
    if two_level_parents:
        drop_children = set()
        for p in two_level_parents:
            drop_children.update(children[p])
        leaf_nodes = sorted((set(leaf_nodes) - drop_children) | set(two_level_parents))

    return {
        "headings": headings,
        "parent": parent,
        "children": children,
        "leaf_nodes": leaf_nodes,
        "text_map": text_map,
        "level_map": level_map,
    }
