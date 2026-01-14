# doc_parser.py
from __future__ import annotations
import re
from typing import List, Dict, Tuple, Optional
from docx import Document

def heading_level_from_style(style_name: str) -> Optional[int]:
    if not style_name:
        return None
    s = style_name.strip().lower()
    m = re.match(r"heading\s*(\d+)", s) or re.match(r"heading(\d+)", s)
    if m: return int(m.group(1))
    m = re.match(r"标题\s*(\d+)", s) or re.match(r"标题(\d+)", s)
    if m: return int(m.group(1))
    return None


def parse_doc_structure(docx_path: str) -> Dict:
    doc = Document(docx_path)

    # -------- 1) 收集全篇标题（按文档顺序） --------
    headings_all: List[Tuple[int, int, str]] = []
    
    def _get_outline_level(para) -> Optional[int]:
        try:
            pPr = para._p.pPr  # 段落属性
            if pPr is not None and getattr(pPr, 'outlineLvl', None) is not None:
                val = pPr.outlineLvl.val
                if val is not None:
                    # Word 的 outlineLvl 从 0 开始，对应 标题1
                    return int(val) + 1
        except Exception:
            pass
        return None

    for i, para in enumerate(doc.paragraphs):
        style_name = getattr(para.style, "name", "") or ""
        lvl = heading_level_from_style(style_name)
        if lvl is None:
            # 样式无法识别时，尝试读取“大纲级别”作为兜底
            lvl = _get_outline_level(para)
        if lvl is None:
            continue
        txt = (para.text or "").strip()
        if not txt:
            continue
        headings_all.append((i, lvl, txt))

    if not headings_all:
        return {
            "headings": [], "parent": {}, "children": {}, "leaf_nodes": [],
            "text_map": {}, "level_map": {},
            "min_level": None, "max_level": None, "top_level_nodes": [],
            "is_one_level_all_chapters": False,
            "is_two_level_all_chapters": False,
            "operational_roots": [], "leaf_nodes_in_scope": [],
        }

    # 先根据原始标题计算层级与父子关系判定所需量
    head_idxs_all = [i for (i, _, _) in headings_all]
    level_abs_all: Dict[int, int] = {i: l for (i, l, _) in headings_all}

    min_level = min(level_abs_all.values())
    max_level = max(level_abs_all.values())
    top_level_nodes: List[int] = [i for (i, l, _) in headings_all if l == min_level]

    # 一层 / 两层特例判定所需函数
    parent_all_tmp: Dict[int, Optional[int]] = {}
    children_all_tmp: Dict[int, List[int]] = {i: [] for i in head_idxs_all}
    stack: List[int] = []
    for i, lvl, _ in headings_all:
        while stack and level_abs_all[stack[-1]] >= lvl:
            stack.pop()
        if stack:
            parent_all_tmp[i] = stack[-1]
            children_all_tmp[stack[-1]].append(i)
        else:
            parent_all_tmp[i] = None
        stack.append(i)

    def has_no_children(idx: int) -> bool:
        return len(children_all_tmp.get(idx, [])) == 0

    # -------- 2) 特例判定 --------
    is_one_level_all_chapters = (max_level == min_level and len(top_level_nodes) > 0)
    is_two_level_all_chapters = (
        (max_level == min_level + 1)
        and len(top_level_nodes) > 0
        and all(len(children_all_tmp[r]) > 0 and all(has_no_children(ch) for ch in children_all_tmp[r])
                for r in top_level_nodes)
    )

    # -------- 3) 一层特例下：只清洗章标题（去掉“十一、”“十、”“一、”等前缀） --------
    if is_one_level_all_chapters:
        def strip_cn_ordinal(s: str) -> str:
            return re.sub(r'^\s*[一二三四五六七八九十百千零〇两]+、\s*', '', s)
        cleaned = []
        for (i, lvl, txt) in headings_all:
            if lvl == min_level:
                txt = strip_cn_ordinal(txt)
            cleaned.append((i, lvl, txt))
        headings_all = cleaned

    # 重新构建映射（因为可能清洗了标题文本）
    head_idxs_all = [i for (i, _, _) in headings_all]
    level_abs_all = {i: l for (i, l, _) in headings_all}
    text_map_all  = {i: t for (i, _, t) in headings_all}

    # -------- 4) 重建全篇父子关系（用于后续裁剪作用域）--------
    parent_all: Dict[int, Optional[int]] = {}
    children_all: Dict[int, List[int]] = {i: [] for i in head_idxs_all}
    stack = []
    for i, lvl, _ in headings_all:
        while stack and level_abs_all[stack[-1]] >= lvl:
            stack.pop()
        if stack:
            parent_all[i] = stack[-1]
            children_all[stack[-1]].append(i)
        else:
            parent_all[i] = None
        stack.append(i)

    # -------- 5) 决定“操作根”与作用域 --------
    def is_in_subtree(idx: int, root: int) -> bool:
        p = idx
        while p is not None:
            if p == root:
                return True
            p = parent_all[p]
        return False

    if is_one_level_all_chapters:
        operational_roots = list(top_level_nodes)
        op_indices = list(top_level_nodes)           # 只有章
    elif is_two_level_all_chapters:
        operational_roots = list(top_level_nodes)    # 全部章
        op_indices = list(head_idxs_all)             # 全篇
    else:
        if not top_level_nodes:
            op_root = head_idxs_all[0]
        else:
            # 选择“子标题最多”的章为作用根
            candidates = []
            for r in top_level_nodes:
                cnt = sum(1 for i in head_idxs_all if is_in_subtree(i, r))
                candidates.append((cnt, r))
            candidates.sort(key=lambda x: x[0], reverse=True)
            op_root = candidates[0][1]
        operational_roots = [op_root]
        op_indices = [i for i in head_idxs_all if is_in_subtree(i, op_root)]

    op_set = set(op_indices)
    headings_effective = [(i, level_abs_all[i], text_map_all[i]) for i in op_indices]

    # 作用域内 parent/children/level_map
    head_idxs = [i for (i, _, _) in headings_effective]
    # 标题文本标准化：去掉前缀编号与残留顿号/标点
    def _strip_heading_prefix(title: str) -> str:
        if not title:
            return ""
        s = (title or "").strip()
        # 去掉 1.2.3 / 3. / 3.9.1. / 3.9.1) / 3.9.1、 等编号+尾随标点
        s = re.sub(r'^\s*\d+(?:\.\d+)*\s*[\.)、，．]?\s*', '', s)
        # 若仍以中文顿号/逗号/句点等开头，继续清理
        s = re.sub(r'^\s*[、，．\.]+\s*', '', s)
        return s

    text_map: Dict[int, str] = {i: _strip_heading_prefix(t) for (i, _, t) in headings_effective}
    level_abs: Dict[int, int] = {i: l for (i, l, _) in headings_effective}

    parent: Dict[int, Optional[int]] = {}
    children: Dict[int, List[int]] = {i: [] for i in head_idxs}
    for i in head_idxs:
        p = parent_all[i]
        parent[i] = p if (p in head_idxs) else None
        children[i] = [ch for ch in children_all.get(i, []) if ch in head_idxs]

    min_level_eff = min(level_abs.values())
    level_map: Dict[int, int] = {i: (level_abs[i] - min_level_eff) for i in head_idxs}

    # -------- 6) 作用域内叶子识别 --------
    if is_one_level_all_chapters:
        # 章本身就是叶子
        leaf_nodes = list(operational_roots)
    elif is_two_level_all_chapters:
        # 二级标题（无子）为叶子
        leaf_nodes = [i for i in head_idxs if not children[i]]
    else:
        # 普通：若“父节点的直系子均为叶”且这些子标题集合（去编号、忽略顺序、保留计数）在同级出现重复≥2，
        # 则该父节点视为叶；否则按“无子即叶”。再做“二级兜底”。

        def _strip_no_prefix(text: str) -> str:
            if not text:
                return ""
            # 去掉类似 3 或 3.9 或 3.9.1. 等编号前缀
            return re.sub(r'^\s*\d+(?:\.\d+)*[\.)]?\s*', '', text)

        def _norm_title(i: int) -> str:
            base = _strip_no_prefix(text_map[i] or "")
            return re.sub(r"\s+", "", base).lower()

        from collections import Counter, defaultdict
        sig_to_parents: Dict[tuple, List[int]] = defaultdict(list)
        parent_to_titles: Dict[int, List[str]] = {}
        second_level_parents: List[int] = []

        for p in head_idxs:
            direct_children = children.get(p, []) or []
            if not direct_children:
                continue
            # 结构化判定“倒数第二级”：所有直系子都没有子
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

        # 第一步：按集合重复，父为叶，并记录重复集合中的末级标题名
        repeated_parent_nodes: List[int] = []
        duplicated_titles: set = set()
        for sig, parents_with_sig in sig_to_parents.items():
            if len(parents_with_sig) >= 2:
                repeated_parent_nodes.extend(parents_with_sig)
                for t, _c in sig:
                    duplicated_titles.add(t)

        # 默认叶子：无子节点者
        default_leaf_set = {i for i in head_idxs if not children[i]}

        # 先把“重复集合命中的父节点”加入叶子
        leaf_nodes_set = set(repeated_parent_nodes)

        # 第二步：其余倒数第二级父节点，如任一末级子标题出现在 duplicated_titles，
        # 则整体剔除其末级子并将父节点视为叶子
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

        # 二级结构兜底（仅在前面没有任何叶子时才启用）：
        # 父有子且所有子都无孙 -> 父为叶
        if not leaf_nodes:
            two_level_parents = [
                p for p in head_idxs
                if children[p] and all(len(children[ch]) == 0 for ch in children[p])
            ]
            if two_level_parents:
                leaf_nodes = sorted(set(two_level_parents))

    leaf_nodes_in_scope = [i for i in leaf_nodes if i in op_set]

    return {
        "headings": headings_effective,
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
    }
