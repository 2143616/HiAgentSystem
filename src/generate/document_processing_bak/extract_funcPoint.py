# pip install python-docx pillow
import re, io, json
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

def save_images_as_jpg_in_range(doc: Document, start: int, end: int, base_title: str, out_dir: Path) -> List[str]:
    titles, count = [], 0
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_base = sanitize_filename(base_title)
    for p in doc.paragraphs[start:end]:
        blips = p._element.xpath(".//a:blip")
        for blip in blips:
            rid = blip.get(qn("r:embed"))
            if not rid: continue
            part = doc.part.related_parts.get(rid)
            if not part: continue
            blob = part.blob
            count += 1
            fname = f"{safe_base}_{count}.jpg"
            out_path = out_dir / fname
            if PIL_OK:
                try:
                    im = Image.open(io.BytesIO(blob)).convert("RGB")
                    im.save(out_path, format="JPEG", quality=90)
                except Exception:
                    with open(out_path, "wb") as f:
                        f.write(blob)
            else:
                with open(out_path, "wb") as f:
                    f.write(blob)
            titles.append(fname)
    return titles

def save_tables_as_xlsx_in_range(doc: Document, start: int, end: int, base_title: str, out_dir: Path) -> List[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return []  # 预留


def extract_tables_text_in_range(doc: Document, start: int, end: int) -> List[str]:
    """
    在段落索引区间 [start, end) 内，按文档流提取表格为文本：
    - 列以 \t 分隔
    - 行以 \n 结尾
    采用 body 级遍历，使用“插入位置索引 = 最近段落索引 + 1”判断表格是否落入区间。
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
                cells = []
                for c in row.cells:
                    # 将单元格文本去首尾空白，并将内部制表符规整为空格，避免与列分隔符冲突
                    ct = (c.text or '').strip().replace('\t', ' ')
                    cells.append(ct)
                rows_text.append("\t".join(cells).rstrip())
            table_text = "\n".join(rows_text).strip()
            if table_text:
                table_text_list.append(table_text)
    return table_text_list


# ---------- 稳定 64 位 ID ----------
def stable_u64(doc_name: str, para_index_path: List[int]) -> int:
    """
    用 blake2b(8字节) 对 (doc_name | 段落索引路径) 做哈希，得到稳定的 uint64。
    同一文档、同一节点，多次解析 ID 不变；不同路径碰撞概率极低。
    """
    key = f"{doc_name}|{'/'.join(map(str, para_index_path))}".encode("utf-8")
    digest = hashlib.blake2b(key, digest_size=8).digest()   # 8 bytes = 64 bits
    return int.from_bytes(digest, byteorder="big", signed=True)


# ---------- 主函数：整篇建树 + DUP3 叶子识别 + 二级结构兜底 + 叶子到“下一个叶子”为止 ----------
def extract_function_points(cfg) -> None:
    """
    使用 data_preprocess.py 中的 cfg 作为唯一配置来源：
      需要字段：DOCX_PATH, OUT_JSON_FULL, IMG_OUT_DIR, TABLE_OUT_DIR,
               DEMAND_DOC_NAME, DEMAND_URL, IMG_URL_PREFIX, TABLE_URL_PREFIX
    逻辑：
      1) 遍历整篇标题构建树（父子关系、next heading 边界）
      2) 叶子识别（DUP3）：若“最深层级”标题全局同名出现次数 ≥3 ⇒ 取其父为叶子；否则无子即叶
      3) 二级结构兜底：若某父有子且所有子都无子 ⇒ 父作为叶子、子从叶子集合移除
      4) “正文范围”= 从本叶子下一段开始，直至**下一个叶子节点**（遇到非叶子标题仅跳过标题行，不截断）
      5) demand_id / parent_id 使用稳定 64 位整型（根用 0）
    """
    # --- 规范化 cfg 的路径类型，避免 str/Path 混用 ---
    DOCX_PATH      = Path(getattr(cfg, "DOCX_PATH"))
    OUT_JSON_FULL  = Path(getattr(cfg, "OUT_JSON_FULL"))
    IMG_OUT_DIR    = Path(getattr(cfg, "IMG_OUT_DIR"))
    TABLE_OUT_DIR  = Path(getattr(cfg, "TABLE_OUT_DIR"))
    DEMAND_DOC_NAME = str(getattr(cfg, "DEMAND_DOC_NAME", ""))
    DEMAND_URL      = str(getattr(cfg, "DEMAND_URL", ""))
    IMG_URL_PREFIX  = str(getattr(cfg, "IMG_URL_PREFIX", ""))
    TABLE_URL_PREFIX= str(getattr(cfg, "TABLE_URL_PREFIX", ""))

    doc = Document(str(DOCX_PATH))

    # 1) 收集全篇标题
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

    # 父子关系（基于层级栈）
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

    # 一层/二层特例判定（全篇）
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

    # 2) 叶子识别（与 doc_parser.py 保持一致）
    if is_one_level_all_chapters:
        # 一层特例：章本身就是叶子
        leaf_nodes = list(top_level_nodes)
    elif is_two_level_all_chapters:
        # 二层特例：二级标题（无子）为叶子
        leaf_nodes = [i for i in head_idxs if not children[i]]
    else:
        # 普通：若"倒数第二级父节点"的末级子标题集合（去编号、忽略顺序、保留计数）在同级出现重复≥2，
        # 则该父节点视为叶；否则按"无子即叶"。再做"二级兜底"。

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
            # 结构化判定"倒数第二级"：所有直系子都没有子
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

        # 先把"重复集合命中的父节点"加入叶子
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

        # 三级兜底（仅在前面没有任何叶子时才启用）：
        # 父有子且所有子都无子 -> 父为叶
        if not leaf_nodes:
            two_level_parents = [
                p for p in head_idxs
                if children[p] and all(len(children[ch]) == 0 for ch in children[p])
            ]
            if two_level_parents:
                leaf_nodes = sorted(set(two_level_parents))

    # 3.5) 叶子去重：若父节点被判为叶子，剔除其全部子孙节点（与前端一致，仅保留最高层叶子）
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

    # 4) 叶子正文范围：到“下一个叶子”为止
    leaf_nodes = sorted(leaf_nodes)
    next_leaf_idx: Dict[int, int] = {}
    for k, idx in enumerate(leaf_nodes):
        next_leaf_idx[idx] = leaf_nodes[k+1] if k+1 < len(leaf_nodes) else len(doc.paragraphs)
    leaf_set = set(leaf_nodes)

    # 5) 生成结果（仅叶子）
    results: List[Dict[str, Any]] = []

    # 章标题层级（最小层级），用于在路径中剔除章标题（将章视为 TOP）
    chapter_level = min(level_map.values())

    for i in leaf_nodes:
        # 追溯父链（用段落索引路径生成稳定ID）
        path_idxs: List[int] = []
        p = i
        while p is not None:
            path_idxs.append(p)
            p = parent_all[p]
        path_idxs.reverse()

        # 稳定 int64 demand_id
        did = stable_u64(DEMAND_DOC_NAME, path_idxs)

        # 同时准备 id_path（以各级节点的稳定 ID 组成，字符串拼接用于路径表达）
        # 注意：剔除章标题级别，仅保留章以下路径
        id_path_ids = []
        for x in [x for x in path_idxs if (x in level_map) and (level_map[x] > chapter_level)]:
            x_path: List[int] = []
            q = x
            while q is not None:
                x_path.append(q)
                q = parent_all[q]
            x_path.reverse()
            id_path_ids.append(str(stable_u64(DEMAND_DOC_NAME, x_path)))
        id_path = "/" + "/".join(id_path_ids)

        # 父节点 ID（根用 0）
        if parent_all[i] is None:
            parent_id_int = 0
        else:
            parent_path: List[int] = []
            q = parent_all[i]
            while q is not None:
                parent_path.append(q)
                q = parent_all[q]
            parent_path.reverse()
            parent_id_int = stable_u64(DEMAND_DOC_NAME, parent_path)

        # name_path 也剔除章标题（将章视为 TOP）
        name_path = "/" + "/".join([text_map[x] for x in path_idxs if (x in text_map) and (level_map.get(x, 0) > chapter_level)])

        # 正文聚合：i+1 到 下一个叶子；遇到标题：
        #   - 如果是叶子标题：这是下一个叶子的起点，结束（但我们已用 end 限制，不会走到这里）
        #   - 如果是非叶子标题：跳过该标题行
        start, end = i + 1, next_leaf_idx[i]
        parts: List[str] = []
        for j in range(start, end):
            style = getattr(doc.paragraphs[j].style, "name", "") or ""
            lvl = heading_level_from_style(style)
            if lvl is not None:
                # 是标题：若是叶子标题，本轮按 end 已不会进入；否则跳过标题行
                continue
            t = (doc.paragraphs[j].text or "").strip()
            if t:
                parts.append(t)
        content = clean_desc("\n".join(parts))

        # 资源（限定在 [start, end)）
        img_titles = save_images_as_jpg_in_range(doc, start, end, text_map[i], IMG_OUT_DIR)
        table_titles = save_tables_as_xlsx_in_range(doc, start, end, text_map[i], TABLE_OUT_DIR)

        results.append({
            "data_id": len(results) + 1,
            "demand_id": int(did),                          # ← int64
            "demand_name": text_map[i],
            "content": content,                             # ← 用于后续 chunk.py
            "is_leaf": True,
            "level": level_map[i],                          # 绝对层级；如需相对层级可在上层处理
            "parent_id": int(parent_id_int),                # ← int64（根为 0），不再用 "TOP"
            "name_path": name_path,
            "id_path": id_path,                             # 路径由稳定 int64 组成（字符串拼接）
            "children": "",
            "img_title": img_titles,
            "img_url": [IMG_URL_PREFIX + t for t in img_titles],
            "table_title": table_titles,
            "table_url": [TABLE_URL_PREFIX + t for t in table_titles],
            "demand_doc_name": DEMAND_DOC_NAME,
            "demand_url": DEMAND_URL
        })

        # 同区间内表格转文本，生成与功能点同 ID/名称的独立记录（type=table）
        table_texts = extract_tables_text_in_range(doc, start, end)
        for _seq, tbl_text in enumerate(table_texts, start=1):
            results.append({
                "data_id": len(results) + 1,
                "demand_id": int(did),
                "demand_name": text_map[i],
                "content": tbl_text,
                "type": "table",
                "is_leaf": True,
                "level": level_map[i],
                "parent_id": int(parent_id_int),
                "name_path": name_path,
                "id_path": id_path,
                "children": "",
                "img_title": [],
                "img_url": [],
                "table_title": [],
                "table_url": [],
                "demand_doc_name": DEMAND_DOC_NAME,
                "demand_url": DEMAND_URL
            })

    # 落盘
    OUT_JSON_FULL.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON_FULL, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    rule_type = "one_level" if is_one_level_all_chapters else ("two_level" if is_two_level_all_chapters else "normal")
    print(f"done. full={OUT_JSON_FULL}, leaves={len(leaf_nodes)}, rule={rule_type}")
