# demand_list_response.py
import json, re, uuid
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional, Union
from docx import Document

from src.generate.document_processing.doc_parser import parse_doc_structure, heading_level_from_style

# ---- 文本清洗 + 启发式摘要 ----
def clean_text(text: str) -> str:
    t = re.sub(r'[ \t]+', ' ', text or "")
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t.strip()

# 去掉标题前面的阿拉伯数字编号（如 5.3.1 或 5.3.1. ）
def strip_number_prefix(title: str) -> str:
    if not title:
        return ""
    t = title.strip()
    # 前缀形如 "5", "5.3", "5.3.1."、前后可能有空格
    t = re.sub(r'^\s*\d+(?:\.\d+)*[\.)]?\s*', '', t)
    return t

CONNECTIVE_START_WORDS = ("并","且","而","然后","随后","之后","接着","同时","最后",
                          "因此","所以","若","如果","当","否则","即","即可","进而","从而")

def _merge_connector_fragments(sentences: List[str]) -> List[str]:
    merged = []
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

def _smart_split_sentences(text: str) -> List[str]:
    if not text: return []
    t = re.sub(r'\s*\n+\s*', '。', text)
    parts = re.split(r'(?<=[。！？；.!?;])', t)
    parts = [p.strip() for p in parts if p and p.strip()]
    if not parts: return []
    return _merge_connector_fragments(parts)

def summarize_bm25_rule(title: str, content: str, max_len: int = 100) -> str:
    sents = _smart_split_sentences(content)
    if not sents: return ""
    title_keywords = set(re.findall(r'[\u4e00-\u9fa5a-zA-Z]+', (title or "").lower()))
    op_kw = {'点击','选择','输入','确认','保存','编辑','删除','添加','新建','导入','导出',
             '刷新','提交','审批','查看','搜索','查询','下载','上传','返回','关闭','打开',
             '配置','审核','启用','停用','分配','更新'}
    scored = []
    total = len(sents)
    for i, s in enumerate(sents):
        sc = 0.0
        s_lower = s.lower()
        for k in title_keywords:
            if k and k in s_lower: sc += 2.0
        if any(k in s for k in op_kw): sc += 1.0
        L = len(s)
        if L <= 50: sc += 1.0
        elif L <= 100: sc += 0.5
        if L < 16: sc -= 2.0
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

def section_end_index(doc: Document, start_heading_idx: int, current_level: int) -> int:
    for j in range(start_heading_idx + 1, len(doc.paragraphs)):
        style = getattr(doc.paragraphs[j].style, "name", "") or ""
        lvl = heading_level_from_style(style)
        if lvl is not None and lvl <= current_level:
            return j
    return len(doc.paragraphs)

# ---- 主实现 ----
def _extract_impl(docx_path: Union[str, Path], docx_name: str, out_json: Union[str, Path, None] = None) -> List[Dict[str, Any]]:
    docx_path = str(docx_path)
    # out_json 可为空，表示纯内存返回

    parsed = parse_doc_structure(docx_path)
    headings: List[Tuple[int, int, str]] = parsed["headings"]
    parent: Dict[int, Optional[int]] = parsed["parent"]
    children: Dict[int, List[int]] = parsed["children"]
    text_map: Dict[int, str] = parsed["text_map"]
    level_map: Dict[int, int] = parsed["level_map"]

    if not headings:
        if out_json is not None:
            out_json = Path(out_json)
            out_json.parent.mkdir(parents=True, exist_ok=True)
            out_json.write_text("[]", encoding="utf-8")
        return []

    doc = Document(docx_path)
    head_order: Dict[int, int] = {idx: k for k, (idx, _, _) in enumerate(headings)}
    head_idxs = [i for (i, _, _) in headings]

    is_one = bool(parsed.get("is_one_level_all_chapters", False))
    is_two = bool(parsed.get("is_two_level_all_chapters", False))
    op_roots: List[int] = list(parsed.get("operational_roots", []))

    # 作用域子树
    def is_in_op(idx: int) -> bool:
        p = idx
        while p is not None:
            if p in op_roots: return True
            p = parent.get(p)
        return False
    op_subtree = [i for i in head_idxs if is_in_op(i)]
    op_set = set(op_subtree)

    # 全局叶子集合
    global_leaves = set(parsed.get("leaf_nodes_in_scope") or parsed.get("leaf_nodes") or [])

    # deeper_nodes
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

    # UUID
    uuid_by_idx: Dict[int, str] = {i: uuid.uuid4().hex for i in effective_nodes}

    # 路径
    def path_indices(idx: int) -> List[int]:
        path = []
        p = idx
        while p is not None:
            path.append(p)
            p = parent.get(p)
        path.reverse()
        return path

    # 节点记录
    node_rec_by_idx: Dict[int, Dict[str, Any]] = {}
    for i in effective_nodes:
        lvl_out = level_map[i]
        parent_id = None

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
        # name_path 也需去掉标题编号前缀
        name_path = "/" + "/".join([strip_number_prefix(text_map[x]) for x in pidxs])
        id_path = "/" + "/".join([uuid_by_idx[x] for x in pidxs if x in uuid_by_idx])

        # 本节正文（不再生成摘要；保留逻辑但注释掉不调用）
        # start = i + 1
        # end = section_end_index(doc, i, level_map[i])
        # parts: List[str] = []
        # for j in range(start, end):
        #     style = getattr(doc.paragraphs[j].style, "name", "") or ""
        #     if heading_level_from_style(style) is not None:
        #         continue
        #     t = (doc.paragraphs[j].text or "").strip()
        #     if t: parts.append(t)
        # full_text = clean_text("\n".join(parts))
        # demand_description = summarize_bm25_rule(text_map[i], full_text, max_len=100)
        # # 清洗摘要里的前缀：数字+顿号 / 括号数字
        # if demand_description:
        #     demand_description = re.sub(r'^\s*[\d一二三四五六七八九十百千〇零两]+、\s*', '', demand_description)
        #     demand_description = re.sub(r'^\s*[（(]\d+[)）]\s*', '', demand_description)
        #     # 去掉末尾标点（含中英文冒号、句点、省略号等）
        #     demand_description = re.sub(r'[，,、。．；;！!？?：:…·\.]+\s*$', '', demand_description).strip()
        #     # 若结尾为“无”，且其前面紧邻为标点（或空白），连同前面的标点一起去掉
        #     demand_description = re.sub(r'[，、。．；;！!？?\s]*无\s*$', '', demand_description).strip()

        node_rec_by_idx[i] = {
            "demand_id": uuid_by_idx[i],
            "demand_name": strip_number_prefix(text_map[i]),
            "demand_description": f"功能点名称：{strip_number_prefix(text_map[i])} | 功能点目录：{name_path}",
            "is_leaf": bool(i in global_leaves),
            "level": lvl_out,
            "parent_id": parent_id,
            "name_path": name_path,
            "id_path": id_path,
            "children": []
        }

    # 仅递归构建并从根节点输出树形结构
    def build_tree(idx: int) -> Dict[str, Any]:
        node = node_rec_by_idx[idx].copy()
        direct_children = [ch for ch in children.get(idx, []) if ch in effective_set]
        direct_children.sort(key=lambda x: head_order[x])
        node["children"] = [build_tree(ch) for ch in direct_children]
        # 以最终 children 判定叶子，覆盖解析阶段的判定
        node["is_leaf"] = (len(node["children"]) == 0)
        return node

    roots_sorted = sorted(roots, key=lambda x: head_order[x])
    result = [build_tree(i) for i in roots_sorted]

    if out_json is not None:
        out_json = Path(out_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    return result

# 统一接口：支持纯内存（out_json=None）或落盘（提供 out_json）
def extract_function_points(
    docx_path: Union[str, Path],
    docx_name: Optional[str] = None,
    out_json: Optional[Union[str, Path]] = None,
) -> List[Dict[str, Any]]:
    return _extract_impl(docx_path, docx_name or Path(str(docx_path)).name, out_json)

# 兼容别名：历史代码使用 *_mem 时仍可工作
def extract_function_points_mem(docx_path: Union[str, Path], docx_name: Optional[str] = None) -> List[Dict[str, Any]]:
    return extract_function_points(docx_path, docx_name, None)
