# pip install pymupdf
from __future__ import annotations
import re, json
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple


# 与 Word 版保持一致的描述清洗
PAT_RUTUO = re.compile(r'[，,、；;:\s]*如\s*下?\s*图\s*所\s*示\s*[:：]?', re.IGNORECASE)
def clean_desc(text: str) -> str:
    t = PAT_RUTUO.sub("", text or "")
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r'[，,、；;:：\s]+$', '', t)
    t = re.sub(r'\s+([。！？?!])$', r'\1', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return (t or "").strip()


def stable_u64(doc_name: str, path_indices: List[int]) -> int:
    import hashlib
    key = f"{doc_name}|{'/'.join(map(str, path_indices))}".encode("utf-8")
    digest = hashlib.blake2b(key, digest_size=8).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


def extract_function_points_pdf(cfg) -> None:
    """
    PDF 后台 Step1：
      - 依赖 pdf_parser.parse_pdf_structure 获取标题树与顺序
      - 叶子判定对齐 Word 后台（DUP3 + 二级结构兜底）
      - 正文：本叶子起始页到下一个叶子起始页前（按页粒度聚合），再做基础清洗
      - 资源：图片/表格占位空列表（后续可扩展）
      - 输出：与 Word Step1 完全一致的 full_info JSON
    需要 cfg 字段：DOCX_PATH, OUT_JSON_FULL, IMG_OUT_DIR, TABLE_OUT_DIR,
                 DEMAND_DOC_NAME, DEMAND_URL, IMG_URL_PREFIX, TABLE_URL_PREFIX
    """
    from src.generate.document_processing.pdf_parser import parse_pdf_structure
    import fitz  # 延迟导入 PyMuPDF

    PDF_PATH       = Path(getattr(cfg, "DOCX_PATH"))  # 复用字段名
    OUT_JSON_FULL  = Path(getattr(cfg, "OUT_JSON_FULL"))
    IMG_OUT_DIR    = Path(getattr(cfg, "IMG_OUT_DIR"))
    TABLE_OUT_DIR  = Path(getattr(cfg, "TABLE_OUT_DIR"))
    DEMAND_DOC_NAME = str(getattr(cfg, "DEMAND_DOC_NAME", ""))
    DEMAND_URL      = str(getattr(cfg, "DEMAND_URL", ""))
    IMG_URL_PREFIX  = str(getattr(cfg, "IMG_URL_PREFIX", ""))
    TABLE_URL_PREFIX= str(getattr(cfg, "TABLE_URL_PREFIX", ""))

    parsed = parse_pdf_structure(str(PDF_PATH))
    headings: List[Tuple[int, int, str]] = parsed.get("headings", [])
    parent: Dict[int, Optional[int]] = parsed.get("parent", {})
    children: Dict[int, List[int]] = parsed.get("children", {})
    text_map: Dict[int, str] = parsed.get("text_map", {})
    level_map_rel: Dict[int, int] = parsed.get("level_map", {})
    page_map: Dict[int, int] = parsed.get("page_map", {})

    if not headings:
        OUT_JSON_FULL.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON_FULL.write_text("[]", encoding="utf-8")
        return

    # 绝对层级映射（来自返回的 headings 列表第二个元素）
    head_order: Dict[int, int] = {idx: k for k, (idx, _lvl_abs, _t) in enumerate(headings)}
    level_abs: Dict[int, int] = {idx: lvl for (idx, lvl, _t) in headings}
    head_idxs: List[int] = [i for (i, _l, _t) in headings]

    # 章标题层级（最小层级）用于路径剔除章
    chapter_level_abs = min(level_abs.values())

    # 叶子判定：与 doc_parser.py 保持一致
    min_level_abs = min(level_abs.values())
    max_level_abs = max(level_abs.values())
    top_level_nodes = [i for i in head_idxs if level_abs[i] == min_level_abs]

    def has_no_children(idx: int) -> bool:
        return len(children.get(idx, [])) == 0

    is_one_level_all_chapters = (max_level_abs == min_level_abs and len(top_level_nodes) > 0)
    is_two_level_all_chapters = (
        (max_level_abs == min_level_abs + 1)
        and len(top_level_nodes) > 0
        and all(len(children.get(r, [])) > 0 and all(has_no_children(ch) for ch in children.get(r, []))
                for r in top_level_nodes)
    )

    if is_one_level_all_chapters:
        leaf_nodes = list(top_level_nodes)
    elif is_two_level_all_chapters:
        leaf_nodes = [i for i in head_idxs if not children.get(i)]
    else:
        # 普通：若"倒数第二级父节点"的末级子标题集合（去编号、忽略顺序、保留计数）在同级出现重复≥2，
        # 则该父节点视为叶；否则按"无子即叶"。再做"二级兜底"。

        def _strip_no_prefix(text: str) -> str:
            if not text:
                return ""
            return re.sub(r'^\s*\d+(?:\.\d+)*[\.)]?\s*', '', text)

        def _norm_title(i: int) -> str:
            base = _strip_no_prefix(text_map.get(i, "") or "")
            return re.sub(r"\s+", "", base).lower()

        from collections import Counter, defaultdict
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

        default_leaf_set = {i for i in head_idxs if not children.get(i)}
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
                if children.get(p) and all(len(children.get(ch, [])) == 0 for ch in children.get(p, []))
            ]
            if two_level_parents:
                leaf_nodes = sorted(set(two_level_parents))

    # 3.5) 叶子去重：若父被判为叶子，则剔除其全部子孙（与前端一致）
    if leaf_nodes:
        leaf_set_tmp = set(leaf_nodes)
        to_drop = set()
        def collect_descendants(root: int) -> None:
            stack = list(children.get(root, []) or [])
            while stack:
                n = stack.pop()
                to_drop.add(n)
                stack.extend(children.get(n, []) or [])
        for p in list(leaf_set_tmp):
            collect_descendants(p)
        leaf_nodes = sorted(list(leaf_set_tmp - to_drop), key=lambda x: head_order.get(x, 1 << 30))
    else:
        leaf_nodes = sorted(leaf_nodes, key=lambda x: head_order.get(x, 1 << 30))

    # 计算每个叶子的“下一个叶子”（按文档顺序）
    next_leaf_by_idx: Dict[int, Optional[int]] = {}
    for k, i in enumerate(leaf_nodes):
        next_leaf_by_idx[i] = leaf_nodes[k+1] if k+1 < len(leaf_nodes) else None

    # 标题文本在页面文本中的近似匹配
    def _find_heading_pos(hay: str, needle: str) -> Tuple[int, int]:
        if not hay or not needle:
            return (-1, -1)
        # 直接查找
        idx = hay.find(needle)
        if idx >= 0:
            return (idx, idx + len(needle))
        # 宽松：去掉空白后再找
        def _norm(s: str) -> str:
            return re.sub(r"\s+", "", s)
        h_norm = _norm(hay)
        n_norm = _norm(needle)
        j = h_norm.find(n_norm) if n_norm else -1
        if j < 0:
            return (-1, -1)
        # 将归一化下标回投到原串（近似）：退化为开头
        return (0, min(len(hay), max(0, len(needle))))

    # 行级清洗：移除目录行/页眉页脚/纯页码/标题行
    DIR_LINE = re.compile(r".*\.{2,}\s*\d+\s*$")
    PAGE_NO_LINE = re.compile(r"^\s*(第\s*\d+\s*页(\s*/\s*共\s*\d+\s*页)?|\d{1,4})\s*$")
    TOC_HINT = re.compile(r"^(目录|contents)\b", re.I)

    heading_text_set = set((text_map.get(i, "") or "").strip() for i in head_idxs)

    def _strip_heading_like_prefix(s: str) -> str:
        s2 = re.sub(r"^\s*\d+(?:\.\d+)*\s*[\.)、，．]?\s*", "", s or "")
        return s2.strip()

    def _clean_lines_keep_content(raw: str) -> str:
        lines = (raw or "").splitlines()
        out: List[str] = []
        for ln in lines:
            t = (ln or "").strip()
            if not t:
                continue
            if DIR_LINE.match(t) or PAGE_NO_LINE.match(t) or TOC_HINT.match(t):
                continue
            base = _strip_heading_like_prefix(t)
            if base in heading_text_set:
                # 跳过任何标题行
                continue
            out.append(t)
        # 合并断行与冗余空行
        txt = "\n".join(out)
        txt = re.sub(r"-\n", "", txt)          # 去连字符断行
        txt = re.sub(r"\n{3,}", "\n\n", txt)
        return clean_desc(txt)

    # 在页范围内，按标题锚点切分正文（起点：当前标题；终点：下一叶子标题）
    def extract_between_headings(doc: fitz.Document, start_page: int, end_page_inclusive: int, start_heading: str, next_heading: str | None) -> str:
        if start_page < 1:
            start_page = 1
        if end_page_inclusive < start_page:
            return ""
        parts: List[str] = []
        for pno in range(start_page - 1, end_page_inclusive):
            if pno < 0 or pno >= doc.page_count:
                continue
            text = doc.load_page(pno).get_text("text") or ""
            parts.append(text)
        whole = "\n".join(parts)
        # 起点：从当前标题文本之后开始
        s0, s1 = _find_heading_pos(whole, (start_heading or "").strip())
        start_idx = (s1 if s1 > 0 else 0)
        # 终点：下一个叶子标题出现位置
        end_idx = len(whole)
        if next_heading:
            e0, _e1 = _find_heading_pos(whole[start_idx:], (next_heading or "").strip())
            if e0 >= 0:
                end_idx = start_idx + e0
        raw = whole[start_idx:end_idx]
        return _clean_lines_keep_content(raw)

    results: List[Dict[str, Any]] = []

    # 内容聚合并写结果
    doc = fitz.open(str(PDF_PATH))
    try:
        for i in leaf_nodes:
            # 构造祖先路径（heading 索引链）
            path_idxs: List[int] = []
            p = i
            while p is not None:
                path_idxs.append(p)
                p = parent.get(p)
            path_idxs.reverse()

            # 稳定 ID
            did = stable_u64(DEMAND_DOC_NAME, path_idxs)

            # id_path：剔除章标题级别，仅保留章以下
            id_path_ids: List[str] = []
            for x in [x for x in path_idxs if level_abs.get(x, chapter_level_abs) > chapter_level_abs]:
                # 为路径节点单独构造其完整祖先链的稳定ID（与 Word 对齐）
                x_path: List[int] = []
                q = x
                while q is not None:
                    x_path.append(q)
                    q = parent.get(q)
                x_path.reverse()
                id_path_ids.append(str(stable_u64(DEMAND_DOC_NAME, x_path)))
            id_path = "/" + "/".join(id_path_ids)

            # parent_id（根用 0）
            if parent.get(i) is None:
                parent_id_int = 0
            else:
                parent_path: List[int] = []
                q = parent.get(i)
                while q is not None:
                    parent_path.append(q)
                    q = parent.get(q)
                parent_path.reverse()
                parent_id_int = stable_u64(DEMAND_DOC_NAME, parent_path)

            # name_path：剔除章标题级别
            name_path = "/" + "/".join([text_map.get(x, "") for x in path_idxs if level_abs.get(x, chapter_level_abs) > chapter_level_abs])

            # 文本范围：起始页到下一个叶子的起始页前一页
            start_page = int(page_map.get(i, 1))
            next_leaf = next_leaf_by_idx.get(i)
            if next_leaf is None:
                end_page = doc.page_count
            else:
                end_page = max(1, int(page_map.get(next_leaf, doc.page_count))) - 1
                if end_page < start_page:
                    # 同页或页序异常时，退化为仅本页
                    end_page = start_page

            # 更精细：按标题锚点切分，并清理目录/标题/页眉页脚
            next_heading_text = text_map.get(next_leaf) if next_leaf is not None else None
            content = extract_between_headings(doc, start_page, end_page, text_map.get(i, ""), next_heading_text)

            results.append({
                "data_id": len(results) + 1,
                "demand_id": int(did),
                "demand_name": text_map.get(i, ""),
                "content": content,
                "is_leaf": True,
                "level": level_abs.get(i, 0),
                "parent_id": int(parent_id_int),
                "name_path": name_path,
                "id_path": id_path,
                "children": "",
                "img_title": [],
                "img_url": [],
                "table_title": [],
                "table_url": [],
                "demand_doc_name": DEMAND_DOC_NAME,
                "demand_url": DEMAND_URL,
            })
    finally:
        doc.close()

    # 落盘
    OUT_JSON_FULL.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON_FULL, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"done(pdf). full={OUT_JSON_FULL}, leaves={len(results)}")


