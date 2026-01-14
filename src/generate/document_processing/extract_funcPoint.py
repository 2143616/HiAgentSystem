# pip install python-docx pillow
import re, io, json, logging, sys
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from docx import Document
from docx.oxml.ns import qn
import hashlib

try:
    from PIL import Image
    PIL_OK = True
except Exception:
    PIL_OK = False

# 初始化 Logger
# try:
#     logging.basicConfig(...)
#     logger = logging.getLogger("ExtractFuncPoint")
# except ImportError:
#     logger = logging.getLogger("ExtractFuncPoint")


# ---------- 工具 ----------
def heading_level_from_style(style_name: str) -> Optional[int]:
    if not style_name:
        return None
    s = style_name.strip().lower()
    m = re.match(r"heading\s*(\d+)", s) or re.match(r"heading(\d+)", s)
    if m: return int(m.group(1))
    m = re.match(r"标题\s*(\d+)", s) or re.match(r"标题(\d+)", s)
    if m: return int(m.group(1))
    return None

def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", name)

PAT_RUTUO = re.compile(r'[，,、；;:\s]*如\s*下?\s*图\s*所\s*示\s*[:：]?', re.IGNORECASE)
def clean_desc(text: str) -> str:
    t = PAT_RUTUO.sub("", text)
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r'[，,、；;:：\s]+$', '', t)
    t = re.sub(r'\s+([。！？?!])$', r'\1', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t.strip()

def save_images_as_jpg_in_range(
    doc: Document,
    start: int,
    end: int,
    base_title: str,
    out_dir: Path,
    global_counter: Optional[List[int]] = None,
) -> List[str]:
    titles: List[str] = []
    local_count = 0
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_base = sanitize_filename(base_title)
    for p in doc.paragraphs[start:end]:
        blips = p._element.xpath(".//a:blip")
        for blip in blips:
            rid = blip.get(qn("r:embed"))
            if not rid:
                continue
            part = doc.part.related_parts.get(rid)
            if not part:
                continue
            blob = part.blob
            if global_counter is not None and isinstance(global_counter, list) and len(global_counter) == 1:
                global_counter[0] += 1
                seq = global_counter[0]
            else:
                local_count += 1
                seq = local_count

            fname = f"{safe_base}_{seq}.jpg"
            out_path = out_dir / fname
            if PIL_OK:
                try:
                    im = Image.open(io.BytesIO(blob)).convert("RGB")
                    im.save(out_path, format="JPEG", quality=90)
                except Exception as e:
                    print(f"[WARN] PIL save failed for {fname}: {e}, fallback to raw.", flush=True)
                    with open(out_path, "wb") as f:
                        f.write(blob)
            else:
                with open(out_path, "wb") as f:
                    f.write(blob)
            titles.append(fname)
    return titles


def _compress_row_cells(cells: List[str]) -> List[str]:
    """
    对 python-docx 导出的行做简单“重复列压缩”，减少同一句话在一行中出现多次。
    规则：
      - 若整行文本都相同，例如 ["无", "无", "无"] -> ["无"]
      - 若从第二列开始都相同，例如 ["功能描述", X, X, X] -> ["功能描述", X]
      - 其它情况保持不变
    """
    if not cells:
        return cells

    stripped = [c.strip() for c in cells]

    # 整行内容完全相同
    if len(set(stripped)) == 1:
        return [stripped[0]]

    # 从第二列开始都相同（且非空），只保留一份
    if len(stripped) >= 2:
        rest = stripped[1:]
        if rest[0] and all(c == rest[0] for c in rest[1:]):
            return [stripped[0], rest[0]]

    return cells

def extract_tables_text_in_range(doc: Document, start: int, end: int) -> List[str]:
    """
    在段落索引区间 [start, end) 内，按文档流提取表格为文本。
    """
    from docx.table import Table as DocxTable

    table_text_list: List[str] = []
    para_idx = -1
    for child in doc._element.body.iterchildren():
        tag = child.tag
        if tag.endswith('}p'):
            para_idx += 1
            continue
        if tag.endswith('}tbl'):
            insert_idx = para_idx + 1
            if insert_idx < start or insert_idx >= end:
                continue
            tbl = DocxTable(child, doc)
            rows_text: List[str] = []
            for row in tbl.rows:
                cells: List[str] = []
                for c in row.cells:
                    # 将单元格内部的换行(\n/\r)和制表符统一替换为空格，避免同一格被拆成多行
                    raw = (c.text or "").replace("\r", "\n")
                    raw = raw.replace("\n", " ").replace("\t", " ")
                    ct = raw.strip()
                    cells.append(ct)
                # 行内重复列压缩，减少 "同一句话重复两三遍" 的情况
                cells = _compress_row_cells(cells)
                rows_text.append("\t".join(cells).rstrip())
            table_text = "\n".join(rows_text).strip()
            if table_text:
                table_text_list.append(table_text)
    return table_text_list


# ---------- 主函数：功能点提取 ----------
def extract_function_points(cfg) -> None:
    """
    提取文档功能点并生成 JSON。
    """
    # print("DEBUG: [extract_funcPoint] Starting...", flush=True)
    # --- 规范化 cfg 的路径类型 ---
    DOCX_PATH      = Path(getattr(cfg, "DOCX_PATH"))
    OUT_JSON_FULL  = Path(getattr(cfg, "OUT_JSON_FULL"))
    IMG_OUT_DIR    = Path(getattr(cfg, "IMG_OUT_DIR"))
    TABLE_OUT_DIR  = Path(getattr(cfg, "TABLE_OUT_DIR"))
    
    # [新增] 自动追加文档专属子目录，避免多文档图片混淆
    IMG_OUT_DIR = IMG_OUT_DIR / f"{DOCX_PATH.stem}_docx"

    DEMAND_DOC_NAME = str(getattr(cfg, "DEMAND_DOC_NAME", ""))
    DEMAND_URL      = str(getattr(cfg, "DEMAND_URL", ""))
    IMG_URL_PREFIX  = str(getattr(cfg, "IMG_URL_PREFIX", ""))
    TABLE_URL_PREFIX= str(getattr(cfg, "TABLE_URL_PREFIX", ""))

    RESPONSE_JSON   = Path(getattr(cfg, "RESPONSE_JSON", "")) if hasattr(cfg, "RESPONSE_JSON") else None

    response_root_name: Optional[str] = None
    response_leaf_meta: Dict[str, Dict[str, Any]] = {}

    if RESPONSE_JSON and RESPONSE_JSON.is_file():
        try:
            with open(RESPONSE_JSON, "r", encoding="utf-8") as f:
                resp_data = json.load(f) or []
        except Exception:
            resp_data = []

        def _iter_nodes(nodes):
            for n in nodes or []:
                if not isinstance(n, dict):
                    continue
                yield n
                children = n.get("children")
                if isinstance(children, list) and children:
                    for ch in _iter_nodes(children):
                        yield ch

        roots = [n for n in (resp_data or []) if isinstance(n, dict)]
        chapter_names: List[str] = []
        for n in roots:
            np = str(n.get("name_path") or "").lstrip("/")
            segs = [s for s in np.split("/") if s]
            if segs:
                chapter_names.append(segs[0])
        if chapter_names:
            from collections import Counter
            response_root_name = Counter(chapter_names).most_common(1)[0][0]

        for n in _iter_nodes(resp_data):
            if bool(n.get("is_leaf")) and isinstance(n.get("name_path"), str):
                response_leaf_meta[n["name_path"]] = n

    # print(f"DEBUG: [extract_funcPoint] Loading DOCX: {DOCX_PATH}", flush=True)
    doc = Document(str(DOCX_PATH))
    # print("DEBUG: [extract_funcPoint] DOCX loaded.", flush=True)

    # 收集全篇标题
    headings: List[Tuple[int, int, str]] = []
    for i, para in enumerate(doc.paragraphs):
        lvl = heading_level_from_style(getattr(para.style, "name", "") or "")
        if lvl is None: continue
        txt = (para.text or "").strip()
        if not txt: continue
        headings.append((i, lvl, txt))

    # 空文档兜底
    if not headings:
        OUT_JSON_FULL.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON_FULL.write_text("[]", encoding="utf-8")
        print(f"done. full={OUT_JSON_FULL} (empty)")
        return

    # 全篇索引/层级/文本映射
    head_idxs_all = [i for (i, _, _) in headings]
    level_abs_all = {i: lvl for (i, lvl, _) in headings}
    text_map_all  = {i: txt for (i, _, txt) in headings}

    # 父子关系
    parent_all: Dict[int, Optional[int]] = {}
    children_all: Dict[int, List[int]] = {i: [] for i in head_idxs_all}
    st: List[int] = []
    for i, lvl, _ in headings:
        while st and level_abs_all[st[-1]] >= lvl:
            st.pop()
        if st:
            parent_all[i] = st[-1]
            children_all[st[-1]].append(i)
        else:
            parent_all[i] = None
        st.append(i)

    # 一层/二层特例判定
    min_level = min(level_abs_all.values())
    max_level = max(level_abs_all.values())
    top_level_nodes = [i for i in head_idxs_all if level_abs_all[i] == min_level]

    def has_no_children(idx: int) -> bool:
        return len(children_all.get(idx, [])) == 0

    is_one_level_all_chapters = (max_level == min_level and len(top_level_nodes) > 0)
    is_two_level_all_chapters = (
        (max_level == min_level + 1)
        and len(top_level_nodes) > 0
        and all(len(children_all[r]) > 0 and all(has_no_children(ch) for ch in children_all[r])
                for r in top_level_nodes)
    )

    # 确定作用域
    def _is_in_subtree(idx: int, root: int) -> bool:
        p = idx
        while p is not None:
            if p == root:
                return True
            p = parent_all.get(p)
        return False

    override_scope = False
    if response_root_name:
        def _clean_chapter_title(title: str) -> str:
            if not title:
                return ""
            s = title.strip()
            s = re.sub(r'^\s*[\d一二三四五六七八九十百千]+(?:\.\d+)*\s*[\.)、，．]?\s*', '', s)
            return s

        target = _clean_chapter_title(response_root_name)
        matched_roots = [
            i for i in top_level_nodes
            if _clean_chapter_title(text_map_all.get(i, "")) == target
        ]
        if matched_roots:
            operational_roots = matched_roots
            op_indices = [i for i in head_idxs_all if any(_is_in_subtree(i, r) for r in operational_roots)]
            override_scope = True

    if not override_scope:
        if is_one_level_all_chapters:
            operational_roots = list(top_level_nodes)
            op_indices = list(top_level_nodes)
        elif is_two_level_all_chapters:
            operational_roots = list(top_level_nodes)
            op_indices = list(head_idxs_all)
        else:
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
    head_idxs = list(op_indices)
    def _strip_heading_prefix(title: str) -> str:
        if not title:
            return ""
        s = (title or "").strip()
        s = re.sub(r'^\s*\d+(?:\.\d+)*\s*[\.)、，．]?\s*', '', s)
        s = re.sub(r'^\s*[、，．\.]+\s*', '', s)
        return s

    text_map: Dict[int, str] = {i: _strip_heading_prefix(text_map_all[i]) for i in head_idxs}
    level_abs: Dict[int, int] = {i: level_abs_all[i] for i in head_idxs}

    parent: Dict[int, Optional[int]] = {}
    children: Dict[int, List[int]] = {i: [] for i in head_idxs}
    for i in head_idxs:
        p = parent_all[i]
        parent[i] = p if (p in head_idxs) else None
        children[i] = [ch for ch in children_all.get(i, []) if ch in head_idxs]

    min_level_eff = min(level_abs.values())
    level_map: Dict[int, int] = {i: (level_abs[i] - min_level_eff) for i in head_idxs}

    # 叶子节点识别
    if is_one_level_all_chapters:
        leaf_nodes = list(top_level_nodes)
    elif is_two_level_all_chapters:
        leaf_nodes = [i for i in head_idxs if not children[i]]
    else:
        # 正常 DUP3 逻辑
        def _strip_no_prefix(text: str) -> str:
            if not text:
                return ""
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

        # 三级兜底
        if not leaf_nodes:
            two_level_parents = [
                p for p in head_idxs
                if children[p] and all(len(children[ch]) == 0 for ch in children[p])
            ]
            if two_level_parents:
                leaf_nodes = sorted(set(two_level_parents))

    # 叶子节点去重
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
        leaf_nodes = sorted(list(leaf_set_tmp - to_drop))

    # 确定正文范围
    leaf_nodes = sorted(leaf_nodes)
    next_leaf_idx: Dict[int, int] = {}
    for k, idx in enumerate(leaf_nodes):
        next_leaf_idx[idx] = leaf_nodes[k+1] if k+1 < len(leaf_nodes) else len(doc.paragraphs)
    leaf_set = set(leaf_nodes)

    # 生成结果
    results: List[Dict[str, Any]] = []

    chapter_level = min(level_map.values())

    # total_leaves = len(leaf_nodes)
    # print(f"DEBUG: [extract_funcPoint] Processing {total_leaves} leaf nodes...", flush=True)

    for i_idx, i in enumerate(leaf_nodes):
        # curr_name = text_map.get(i, 'Unknown')
        # print(f"DEBUG: [extract_funcPoint] Processing Leaf {i_idx}: {curr_name}", flush=True)
        
        # if i_idx % 10 == 0:
        #     print(f"DEBUG: [extract_funcPoint] Leaf {i_idx}/{total_leaves}", flush=True)
            
        # 追溯父链
        path_idxs: List[int] = []
        p = i
        while p is not None:
            path_idxs.append(p)
            p = parent_all[p]
        path_idxs.reverse()

        # 构建 name_path（用于在响应 JSON 中查找对应叶子；需与前端保持一致，包含章节根）
        name_path = "/" + "/".join([text_map[x] for x in path_idxs if x in text_map])

        meta = response_leaf_meta.get(name_path)
        if not meta:
            # 未在响应 JSON 中出现的叶子视为“非前端可见功能点”，直接跳过，避免产生不一致的 ID
            continue

        did = meta.get("demand_id")
        parent_id_val = meta.get("parent_id", 0)
        name_path_out = meta.get("name_path", name_path)
        id_path_out = meta.get("id_path", "")
        demand_name_out = meta.get("demand_name", text_map[i])

        # 提取正文内容
        start, end = i + 1, next_leaf_idx[i]
        parts: List[str] = []
        for j in range(start, end):
            style = getattr(doc.paragraphs[j].style, "name", "") or ""
            lvl = heading_level_from_style(style)
            if lvl is not None:
                continue
            t = (doc.paragraphs[j].text or "").strip()
            if t:
                parts.append(t)
        content = clean_desc("\n".join(parts))

        img_titles = []
        try:
            raw = meta.get("img_title")
            if isinstance(raw, str) and raw.strip():
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    img_titles = [str(x) for x in parsed if isinstance(x, str) and x.strip()]
        except Exception:
            img_titles = []

        results.append({
            "data_id": len(results) + 1,
            "demand_id": did,
            "demand_name": demand_name_out,
            "content": content,
            "type": "text",
            "is_leaf": True,
            "level": level_map[i],
            "parent_id": parent_id_val,
            "name_path": name_path_out,
            "id_path": id_path_out,
            "children": "",
            "img_title": "",
            "demand_doc_name": DEMAND_DOC_NAME,
            "demand_url": DEMAND_URL
        })

        # 提取表格
        table_texts = extract_tables_text_in_range(doc, start, end)
        for _seq, tbl_text in enumerate(table_texts, start=1):
            results.append({
                "data_id": len(results) + 1,
                "demand_id": did,
                "demand_name": demand_name_out,
                "content": tbl_text,
                "type": "table",
                "is_leaf": True,
                "level": level_map[i],
                "parent_id": parent_id_val,
                "name_path": name_path_out,
                "id_path": id_path_out,
                "children": "",
                "img_title": "",
                "demand_doc_name": DEMAND_DOC_NAME,
                "demand_url": DEMAND_URL
            })

        # 图片处理
        for _seq, img_name in enumerate(img_titles, start=1):
            results.append({
                "data_id": len(results) + 1,
                "demand_id": did,
                "demand_name": demand_name_out,
                "content": "",  # 默认为空，后续可通过 MinerU 识别回填表格 MD
                "type": "image",
                "is_leaf": True,
                "level": level_map[i],
                "parent_id": parent_id_val,
                "name_path": name_path_out,
                "id_path": id_path_out,
                "children": "",
                "img_title": img_name,
                "demand_doc_name": DEMAND_DOC_NAME,
                "demand_url": DEMAND_URL
            })

    # 落盘
    # print(f"DEBUG: [extract_funcPoint] Dumping JSON to {OUT_JSON_FULL}...", flush=True)
    OUT_JSON_FULL.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON_FULL, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    # print("DEBUG: [extract_funcPoint] JSON dumped.", flush=True)

    rule_type = "one_level" if is_one_level_all_chapters else ("two_level" if is_two_level_all_chapters else "normal")
    # logger.info(f"done. full={OUT_JSON_FULL}, leaves={len(leaf_nodes)}, rule={rule_type}")
    print(f"done. full={OUT_JSON_FULL}, leaves={len(leaf_nodes)}, rule={rule_type}", flush=True)
    # print("DEBUG: [extract_funcPoint] Returning.", flush=True)
