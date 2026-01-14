from __future__ import annotations
from typing import List, Dict, Tuple, Optional
from pathlib import Path
import re


def _strip_heading_prefix(title: str) -> str:
    if not title:
        return ""
    s = (title or "").strip()
    s = re.sub(r'^\s*\d+(?:\.\d+)*\s*[\.)、，．]?\s*', '', s)
    s = re.sub(r'^\s*[、，．\.]+\s*', '', s)
    return s


def parse_pdf_structure(pdf_path: str) -> Dict:
    """
    使用 PyMuPDF 的 TOC 构建与 doc_parser.parse_doc_structure 等价的结构：
      返回字段包括：
        - headings: List[Tuple[idx, level, text]]（按文档顺序，idx 为递增序号）
        - parent, children, level_map, text_map
        - min_level, max_level, top_level_nodes
        - is_one_level_all_chapters, is_two_level_all_chapters
        - operational_roots（若特例：为所有章；否则：选“子标题最多”的章）
        - leaf_nodes, leaf_nodes_in_scope
        - page_map: Dict[idx, page_number]
    仅在 PDF 含 TOC 情况下工作；无 TOC 则抛出异常。
    """
    import fitz  # 延迟导入

    doc = fitz.open(str(pdf_path))
    try:
        toc = doc.get_toc(simple=True)  # [[level, title, page], ...]
    finally:
        doc.close()

    if not toc:
        raise ValueError("PDF has no TOC; parse_pdf_structure requires TOC present")

    # 1) 组装 headings_all（顺序即为 idx），清洗标题文本，并记录每个 idx 的起始页
    headings_all: List[Tuple[int, int, str]] = []
    page_map: Dict[int, int] = {}
    for i, (lvl, title, page) in enumerate(toc):
        if not title or not isinstance(lvl, int):
            # 跳过异常条目
            continue
        cleaned = _strip_heading_prefix(str(title))
        if not cleaned:
            continue
        headings_all.append((i, int(lvl), cleaned))
        page_map[i] = int(page or 1)

    if not headings_all:
        return {
            "headings": [], "parent": {}, "children": {}, "leaf_nodes": [],
            "text_map": {}, "level_map": {},
            "min_level": None, "max_level": None, "top_level_nodes": [],
            "is_one_level_all_chapters": False,
            "is_two_level_all_chapters": False,
            "operational_roots": [], "leaf_nodes_in_scope": [],
            "page_map": {},
        }

    head_idxs_all = [i for (i, _, _) in headings_all]
    level_abs_all: Dict[int, int] = {i: l for (i, l, _) in headings_all}
    text_map_all: Dict[int, str] = {i: t for (i, _, t) in headings_all}

    min_level = min(level_abs_all.values())
    max_level = max(level_abs_all.values())
    top_level_nodes: List[int] = [i for (i, l, _) in headings_all if l == min_level]

    # 父子关系（基于层级栈）
    parent_all: Dict[int, Optional[int]] = {}
    children_all: Dict[int, List[int]] = {i: [] for i in head_idxs_all}
    stack: List[int] = []
    for i, lvl, _ in headings_all:
        while stack and level_abs_all[stack[-1]] >= lvl:
            stack.pop()
        if stack:
            parent_all[i] = stack[-1]
            children_all[stack[-1]].append(i)
        else:
            parent_all[i] = None
        stack.append(i)

    def has_no_children(idx: int) -> bool:
        return len(children_all.get(idx, [])) == 0

    # 特例判定
    is_one_level_all_chapters = (max_level == min_level and len(top_level_nodes) > 0)
    is_two_level_all_chapters = (
        (max_level == min_level + 1)
        and len(top_level_nodes) > 0
        and all(len(children_all[r]) > 0 and all(has_no_children(ch) for ch in children_all[r]) for r in top_level_nodes)
    )

    # 作用域选择：特例 -> 全部章；否则 -> 选“子标题最多”的章
    def _is_in_subtree(idx: int, root: int) -> bool:
        p = idx
        while p is not None:
            if p == root:
                return True
            p = parent_all.get(p)
        return False

    if is_one_level_all_chapters:
        operational_roots = list(top_level_nodes)
        op_indices = list(top_level_nodes)
    elif is_two_level_all_chapters:
        operational_roots = list(top_level_nodes)
        op_indices = list(head_idxs_all)
    else:
        # 选子标题（所有层级子孙）最多的一级目录项
        best_root = None
        best_count = -1
        for r in top_level_nodes or head_idxs_all[:1]:
            cnt = sum(1 for i in head_idxs_all if _is_in_subtree(i, r))
            if cnt > best_count:
                best_count = cnt
                best_root = r
        if best_root is None:
            best_root = head_idxs_all[0]
        operational_roots = [best_root]
        op_indices = [i for i in head_idxs_all if _is_in_subtree(i, best_root)]

    # 作用域内有效标题集合与映射
    headings_effective = [(i, level_abs_all[i], text_map_all[i]) for i in op_indices]
    head_idxs = [i for (i, _, _) in headings_effective]
    text_map: Dict[int, str] = {i: text_map_all[i] for i in head_idxs}
    level_abs: Dict[int, int] = {i: level_abs_all[i] for i in head_idxs}

    parent: Dict[int, Optional[int]] = {}
    children: Dict[int, List[int]] = {i: [] for i in head_idxs}
    for i in head_idxs:
        p = parent_all[i]
        parent[i] = p if (p in head_idxs) else None
        children[i] = [ch for ch in children_all.get(i, []) if ch in head_idxs]

    min_level_eff = min(level_abs.values())
    level_map: Dict[int, int] = {i: (level_abs[i] - min_level_eff) for i in head_idxs}

    # 叶子识别：与 doc_parser 相同策略
    if is_one_level_all_chapters:
        leaf_nodes = list(operational_roots)
    elif is_two_level_all_chapters:
        leaf_nodes = [i for i in head_idxs if not children[i]]
    else:
        from collections import Counter, defaultdict

        def _strip_no_prefix(text: str) -> str:
            if not text:
                return ""
            return re.sub(r'^\s*\d+(?:\.\d+)*[\.)]?\s*', '', text)

        def _norm_title(i: int) -> str:
            base = _strip_no_prefix(text_map[i] or "")
            return re.sub(r"\s+", "", base).lower()

        sig_to_parents: Dict[tuple, List[int]] = defaultdict(list)
        parent_to_titles: Dict[int, List[str]] = {}
        second_level_parents: List[int] = []

        for p in head_idxs:
            direct_children = children.get(p, []) or []
            if not direct_children:
                continue
            if not all(len(children.get(ch, [])) == 0 for ch in direct_children):
                continue
            titles = [_norm_title(ch) for ch in direct_children]
            titles = [t for t in titles if t]
            if not titles:
                continue
            second_level_parents.append(p)
            parent_to_titles[p] = titles
            sig = tuple(sorted(Counter(titles).items()))
            sig_to_parents[sig].append(p)

        repeated_parent_nodes: List[int] = []
        duplicated_titles: set = set()
        for sig, parents_with_sig in sig_to_parents.items():
            if len(parents_with_sig) >= 2:
                repeated_parent_nodes.extend(parents_with_sig)
                for t, _c in sig:
                    duplicated_titles.add(t)

        default_leaf_set = {i for i in head_idxs if not children[i]}
        leaf_nodes_set = set(repeated_parent_nodes)
        for p in second_level_parents:
            if p in leaf_nodes_set:
                continue
            titles = parent_to_titles.get(p, [])
            if any(t in duplicated_titles for t in titles):
                leaf_nodes_set.add(p)
                for ch in children.get(p, []) or []:
                    if ch in default_leaf_set:
                        default_leaf_set.discard(ch)

        leaf_nodes = sorted(leaf_nodes_set | default_leaf_set)
        if not leaf_nodes:
            two_level_parents = [
                p for p in head_idxs
                if children[p] and all(len(children[ch]) == 0 for ch in children[p])
            ]
            if two_level_parents:
                leaf_nodes = sorted(set(two_level_parents))

    op_set = set(op_indices)
    leaf_nodes_in_scope = [i for i in leaf_nodes if i in op_set]

    return {
        "headings": [(i, level_abs[i], text_map[i]) for i in head_idxs],
        "parent": parent,
        "children": children,
        "leaf_nodes": leaf_nodes,
        "text_map": text_map,
        "level_map": level_map,
        "min_level": min_level,
        "max_level": max_level,
        "top_level_nodes": top_level_nodes,
        "is_one_level_all_chapters": is_one_level_all_chapters,
        "is_two_level_all_chapters": is_two_level_all_chapters,
        "operational_roots": operational_roots,
        "leaf_nodes_in_scope": leaf_nodes_in_scope,
        "page_map": {i: page_map[i] for i in head_idxs if i in page_map},
    }


