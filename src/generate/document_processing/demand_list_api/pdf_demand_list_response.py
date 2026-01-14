from __future__ import annotations
import json
import re
import uuid
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional, Union

from src.generate.utils.config_loader import get_demand_list_config

def _clean_text(text: str) -> str:
    t = re.sub(r"[ \t]+", " ", text or "")
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _strip_number_prefix(title: str) -> str:
    if not title:
        return ""
    t = title.strip()
    t = re.sub(r"^\s*\d+(?:\.\d+)*[\.)]?\s*", "", t)
    return t


def _smart_split_sentences(text: str) -> List[str]:
    if not text:
        return []
    t = re.sub(r"\s*\n+\s*", "。", text)
    parts = re.split(r"(?<=[。！？；.!?;])", t)
    parts = [p.strip() for p in parts if p and p.strip()]
    return parts


def _merge_connector_fragments(sentences: List[str]) -> List[str]:
    CONNECTIVE_START_WORDS = ("并","且","而","然后","随后","之后","接着","同时","最后",
                              "因此","所以","若","如果","当","否则","即","即可","进而","从而")
    merged: List[str] = []
    for s in sentences:
        if not merged:
            merged.append(s); continue
        is_connector = any(s.startswith(w) for w in CONNECTIVE_START_WORDS)
        is_very_short = len(s) <= 12
        if is_connector or is_very_short:
            merged[-1] = (merged[-1] + s).strip()
        else:
            merged.append(s)
    return merged


def _summarize_bm25_rule(title: str, content: str, max_len: int = 100) -> str:
    sents = _merge_connector_fragments(_smart_split_sentences(content))
    if not sents:
        return ""
    title_keywords = set(re.findall(r"[\u4e00-\u9fa5a-zA-Z]+", (title or "").lower()))
    op_kw = {'点击','选择','输入','确认','保存','编辑','删除','添加','新建','导入','导出',
             '刷新','提交','审批','查看','搜索','查询','下载','上传','返回','关闭','打开',
             '配置','审核','启用','停用','分配','更新'}
    scored: List[Tuple[int, float, str]] = []
    total = len(sents)
    for i, s in enumerate(sents):
        sc = 0.0
        s_lower = s.lower()
        for k in title_keywords:
            if k and k in s_lower:
                sc += 2.0
        if any(k in s for k in op_kw):
            sc += 1.0
        L = len(s)
        if L <= 50:
            sc += 1.0
        elif L <= 100:
            sc += 0.5
        if L < 16:
            sc -= 2.0
        sc += (total - i) / max(total, 1)
        scored.append((i, sc, s))
    scored.sort(key=lambda x: x[1], reverse=True)
    best = scored[0][2] if scored else ""
    if best and len(best) < 16:
        for _, _, cand in scored:
            if len(cand) >= 16:
                best = cand; break
    if len(best) > max_len:
        best = best[:max_len].rstrip("，。；,;") + "..."
    return best


def _extract_lines_from_pdf(pdf_path: Union[str, Path]) -> List[str]:
    """保留：备用的逐行文本提取（当前主逻辑转向基于 TOC 的解析）。"""
    import fitz
    doc = fitz.open(str(pdf_path))
    lines: List[str] = []
    try:
        for page in doc:
            text = page.get_text("text") or ""
            for ln in text.splitlines():
                ln = (ln or "").strip()
                if ln:
                    lines.append(ln)
    finally:
        doc.close()
    return lines


def _detect_headings(lines: List[str]) -> List[Tuple[int, int, str]]:
    """
    基于编号前缀检测标题：
      形如 1 / 1.2 / 3.4.5) / 2.3.1、 Title
    返回列表：(行索引, 级别, 标题文本)
    """
    headings: List[Tuple[int, int, str]] = []
    pat = re.compile(r"^\s*(\d+(?:\.\d+){0,6})[\.)、，．]?\s+(.+?)\s*$")
    for idx, ln in enumerate(lines):
        m = pat.match(ln)
        if not m:
            continue
        num = m.group(1)
        title = m.group(2)
        level = len(num.split('.'))
        # 清洗残留编号
        title = _strip_number_prefix(title)
        if title:
            headings.append((idx, level, title))
    return headings


def _build_tree_from_headings(lines: List[str], headings: List[Tuple[int, int, str]]) -> List[Dict[str, Any]]:
    if not headings:
        return []

    # 计算父子关系（基于层级栈）
    head_idxs = [i for (i, _, _) in headings]
    level_abs: Dict[int, int] = {i: l for (i, l, _) in headings}
    text_map: Dict[int, str] = {i: t for (i, _, t) in headings}
    min_level = min(level_abs.values())

    parent: Dict[int, Optional[int]] = {}
    children: Dict[int, List[int]] = {i: [] for i in head_idxs}
    stack: List[int] = []
    for i, lvl, _ in headings:
        while stack and level_abs[stack[-1]] >= lvl:
            stack.pop()
        if stack:
            parent[i] = stack[-1]
            children[stack[-1]].append(i)
        else:
            parent[i] = None
        stack.append(i)

    level_map: Dict[int, int] = {i: (level_abs[i] - min_level) for i in head_idxs}

    # 提取每个标题的小节正文（从该标题所在行下一行到下一个标题行前一行）
    def section_text(start_idx: int, current_level: int) -> str:
        # 找到下一个同级或更高层级标题作为结束
        for j in range(start_idx + 1, len(lines)):
            if j in level_abs and level_abs[j] <= current_level:
                end = j
                break
        else:
            end = len(lines)
        parts: List[str] = []
        for k in range(start_idx + 1, end):
            if k in level_abs:
                # 跳过标题行
                continue
            t = (lines[k] or "").strip()
            if t:
                parts.append(t)
        return _clean_text("\n".join(parts))

    # 构建节点记录
    uuid_by_idx: Dict[int, str] = {i: uuid.uuid4().hex for i in head_idxs}
    node_rec_by_idx: Dict[int, Dict[str, Any]] = {}
    for i in head_idxs:
        p = parent.get(i)
        parent_id = (uuid_by_idx[p] if p is not None else "TOP")
        # 本节正文与摘要
        full_text = section_text(i, level_abs[i])
        demand_description = _summarize_bm25_rule(text_map[i], full_text, max_len=100)
        if demand_description:
            demand_description = re.sub(r'^\s*[\d一二三四五六七八九十百千〇零两]+、\s*', '', demand_description)
            demand_description = re.sub(r'^\s*[（(]\d+[)）]\s*', '', demand_description)
            demand_description = re.sub(r'[，,、。．；;！!？?:：…·\.]+\s*$', '', demand_description).strip()
            demand_description = re.sub(r'[，、。．；;！!？?\s]*无\s*$', '', demand_description).strip()

        # 路径
        def path_indices(idx: int) -> List[int]:
            path = []
            q = idx
            while q is not None:
                path.append(q)
                q = parent.get(q)
            path.reverse()
            return path

        pidxs = path_indices(i)
        name_path = "/" + "/".join([_strip_number_prefix(text_map[x]) for x in pidxs])
        id_path = "/" + "/".join([uuid_by_idx[x] for x in pidxs if x in uuid_by_idx])

        node_rec_by_idx[i] = {
            "demand_id": uuid_by_idx[i],
            "demand_name": _strip_number_prefix(text_map[i]),
            "demand_description": demand_description,
            "is_leaf": False,  # 暂设，后续按 children 结果回填
            "level": level_map[i] + 1,  # 对齐 docx 输出，从 1 开始
            "parent_id": parent_id,
            "name_path": name_path,
            "id_path": id_path,
            "children": [],
        }

    # 构建树并设定叶子
    def build_tree(idx: int) -> Dict[str, Any]:
        node = node_rec_by_idx[idx].copy()
        direct_children = list(children.get(idx, []) or [])
        direct_children.sort(key=lambda x: head_idxs.index(x))
        node["children"] = [build_tree(ch) for ch in direct_children]
        node["is_leaf"] = (len(node["children"]) == 0)
        return node

    roots = [i for i in head_idxs if parent.get(i) is None]
    result = [build_tree(i) for i in roots]
    return result


def extract_function_points_pdf(pdf_path: Union[str, Path], pdf_name: str, out_json: Union[str, Path, None] = None) -> List[Dict[str, Any]]:
    """
    解析 PDF（优先基于 TOC）并输出与 DOCX 版本一致结构的 JSON：
      - 字段：demand_id/demand_name/demand_description/is_leaf/level/parent_id/name_path/id_path/children
      - 不处理表格/图片/OCR
    """
    from src.generate.document_processing.pdf_parser import parse_pdf_structure

    pdf_path = str(pdf_path)
    if out_json is None:
        cfg = get_demand_list_config() or {}
        base_dir = cfg.get("demand_list_response_dir")
        if base_dir:
            base = Path(str(base_dir))
            stem = Path(str(pdf_name)).stem
            ext = Path(str(pdf_name)).suffix.lstrip(".").lower() or "pdf"
            out_json = base / f"demand_list_response_{stem}_{ext}.json"
    out_json_path: Optional[Path] = Path(out_json) if out_json is not None else None

    parsed = parse_pdf_structure(pdf_path)
    headings: List[Tuple[int, int, str]] = parsed["headings"]
    parent: Dict[int, Optional[int]] = parsed["parent"]
    children: Dict[int, List[int]] = parsed["children"]
    text_map: Dict[int, str] = parsed["text_map"]
    level_map: Dict[int, int] = parsed["level_map"]

    if not headings:
        if out_json_path is not None:
            out_json_path.parent.mkdir(parents=True, exist_ok=True)
            out_json_path.write_text("[]", encoding="utf-8")
        return []

    # 对齐 word_demand_list_response：计算作用域、有效节点与根，章为 TOP（不输出章本身）
    head_order: Dict[int, int] = {idx: k for k, (idx, _, _) in enumerate(headings)}
    head_idxs = [i for (i, _, _) in headings]

    is_one = bool(parsed.get("is_one_level_all_chapters", False))
    is_two = bool(parsed.get("is_two_level_all_chapters", False))
    op_roots: List[int] = list(parsed.get("operational_roots", []))

    # 作用域子树
    def _is_in_op(idx: int) -> bool:
        p = idx
        while p is not None:
            if p in op_roots:
                return True
            p = parent.get(p)
        return False

    op_subtree = [i for i in head_idxs if _is_in_op(i)]
    op_set = set(op_subtree)

    # 全局叶子集合
    global_leaves = set(parsed.get("leaf_nodes_in_scope") or parsed.get("leaf_nodes") or [])

    # deeper_nodes（章本身为 TOP，不输出章级别）
    if op_roots:
        chapter_level = min(level_map[r] for r in op_roots if r in level_map)
    else:
        chapter_level = min(level_map.values())
    deeper_nodes = [i for i in op_subtree if level_map[i] > chapter_level]

    # 有效节点与根
    if is_one:
        effective_nodes = sorted(op_roots, key=lambda x: head_order[x])
        roots = effective_nodes
    elif is_two:
        effective_nodes = sorted(set(op_roots) | set(deeper_nodes), key=lambda x: head_order[x])
        roots = sorted(op_roots, key=lambda x: head_order[x])
    else:
        to_exclude = set()
        for L in global_leaves:
            for ch in children.get(L, []):
                if ch in op_set:
                    to_exclude.add(ch)
        effective_nodes = [i for i in deeper_nodes if i not in to_exclude]
        effective_set = set(effective_nodes)
        roots = [i for i in effective_nodes if (parent.get(i) not in effective_set)]
        roots.sort(key=lambda x: head_order[x])

    effective_set = set(effective_nodes)

    # UUID 分配仅给有效节点
    import uuid as _uuid
    uuid_by_idx: Dict[int, str] = {i: _uuid.uuid4().hex for i in effective_nodes}

    # 路径
    def path_indices(idx: int) -> List[int]:
        path = []
        p = idx
        while p is not None:
            path.append(p)
            p = parent.get(p)
        path.reverse()
        return path

    # 节点记录（PDF 先对齐结构，不提取正文摘要）
    node_rec_by_idx: Dict[int, Dict[str, Any]] = {}
    for i in effective_nodes:
        lvl_out = level_map[i]
        parent_id: Optional[str] = None

        if is_one:
            lvl_out = 1
            parent_id = "TOP"
        elif is_two:
            if i in op_roots:
                lvl_out = 1
                parent_id = "TOP"
            else:
                lvl_out = lvl_out + 1
        else:
            if parent.get(i) not in effective_set:
                parent_id = "TOP"
            else:
                parent_id = uuid_by_idx[parent[i]]

        pidxs = path_indices(i)
        name_path = "/" + "/".join([_strip_number_prefix(text_map[x]) for x in pidxs])
        id_path = "/" + "/".join([uuid_by_idx[x] for x in pidxs if x in uuid_by_idx])

        node_rec_by_idx[i] = {
            "demand_id": uuid_by_idx[i],
            "demand_name": _strip_number_prefix(text_map[i]),
            "demand_description": f"功能点名称：{_strip_number_prefix(text_map[i])} | 功能点目录：{name_path}",
            "is_leaf": bool(i in global_leaves),
            "level": lvl_out,
            "parent_id": parent_id,
            "name_path": name_path,
            "id_path": id_path,
            "children": [],
        }

    def build_tree(idx: int) -> Dict[str, Any]:
        node = node_rec_by_idx[idx].copy()
        direct_children = [ch for ch in children.get(idx, []) if ch in effective_set]
        direct_children.sort(key=lambda x: head_order[x])
        node["children"] = [build_tree(ch) for ch in direct_children]
        node["is_leaf"] = (len(node["children"]) == 0)
        return node

    roots_sorted = sorted(roots, key=lambda x: head_order[x])
    result = [build_tree(i) for i in roots_sorted]

    if out_json_path is not None:
        out_json_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_json_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    return result


