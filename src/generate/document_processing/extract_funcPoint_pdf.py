from __future__ import annotations
import re, json, sys, html, shutil, hashlib
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from urllib.parse import urlparse
import requests


PAT_RUTUO = re.compile(r'[，,、；;:\s]*如\s*下?\s*图\s*所\s*示\s*[:：]?', re.IGNORECASE)
def clean_desc(text: str) -> str:
    t = PAT_RUTUO.sub("", text or "")
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r'[，,、；;:：\s]+$', '', t)
    t = re.sub(r'\s+([。！？?!])$', r'\1', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return (t or "").strip()


def normalize_title(text: str) -> str:
    if text is None:
        return ""
    t = str(text)
    t = re.sub(r"^\s*[\d一二三四五六七八九十百千〇零两]+(?:\.[\d]+)*[\.)、，．]?\s*", "", t)
    t = t.lower()
    t = re.sub(r"[^0-9a-z\u4e00-\u9fa5]+", "", t)
    return t


Heading = Tuple[int, str, int, int]


def parse_md_headings_with_spans(md_text: str) -> List[Heading]:
    headings: List[Heading] = []
    for m in re.finditer(r"^(#{1,6})\s+(.+?)\s*$", md_text, flags=re.MULTILINE):
        level = len(m.group(1))
        title = m.group(2).strip()
        headings.append((level, title, m.start(), m.end()))
    for m in re.finditer(r"<h([1-6])[^>]*>(.*?)</h\1>", md_text, flags=re.IGNORECASE | re.DOTALL):
        level = int(m.group(1))
        raw = re.sub(r"<[^>]+>", "", m.group(2) or "")
        title = raw.strip()
        headings.append((level, title, m.start(), m.end()))
    headings.sort(key=lambda x: x[2])
    return headings


def build_md_indices(md_text: str, md_headings: List[Heading]):
    md_index_pair: Dict[Tuple[str, str], str] = {}
    md_occurrences: Dict[str, List[int]] = {}
    stack: List[Tuple[int, str]] = []
    for idx, (level, title, _s, _e) in enumerate(md_headings):
        while stack and stack[-1][0] >= level:
            stack.pop()
        parent_title = stack[-1][1] if stack else ""
        stack.append((level, title))
        norm = normalize_title(title)
        if norm:
            md_occurrences.setdefault(norm, []).append(idx)
        parent_norm = normalize_title(parent_title)
        key = (norm, parent_norm)
        if norm and key not in md_index_pair:
            md_index_pair[key] = title
    return md_index_pair, md_occurrences, md_headings


_MD_IMG_RE = re.compile(r'!\[(?P<alt>[^\]]*)\]\((?P<src>[^)\s]+)(?:\s+"[^"]*")?\)')
_HTML_IMG_RE = re.compile(r'<img[^>]*src=["\'](?P<src>[^"\']+)["\'][^>]*?(?:alt=["\'](?P<alt>[^"\']*)["\'])?[^>]*>', re.IGNORECASE)


def html_table_to_text(tbl_html: str) -> str:
    rows_txt: List[str] = []
    for row in re.findall(r"<tr[\s\S]*?</tr>", tbl_html, flags=re.IGNORECASE):
        cells = re.findall(r"<t[hd][^>]*>([\s\S]*?)</t[hd]>", row, flags=re.IGNORECASE)
        norm_cells: List[str] = []
        for c in cells:
            plain = re.sub(r"<[^>]+>", "", c)
            plain = html.unescape(plain)
            plain = plain.replace("\t", " ")
            plain = re.sub(r"\s+", " ", plain).strip()
            norm_cells.append(plain)
        if norm_cells:
            rows_txt.append("\t".join(norm_cells).rstrip())
    return "\n".join(rows_txt).strip()


def _sanitize_filename(name: str) -> str:
    name = (name or "").strip()
    name = re.sub(r'[\\/:*?"<>|]+', "_", name)
    name = re.sub(r'\s+', "_", name)
    return name or "image"


def _ensure_unique_name(dir_path: Path, base_name: str) -> str:
    stem = Path(base_name).stem
    suffix = Path(base_name).suffix
    cand = base_name
    idx = 2
    while (dir_path / cand).exists():
        cand = f"{stem}_{idx}{suffix}"
        idx += 1
    return cand


def _is_http_or_data(url: str) -> bool:
    if not url:
        return False
    u = urlparse(url)
    return u.scheme in ("http", "https", "data")


def extract_images_and_clean_text(
    block_full: str,
    text_only: str,
    md_base_dir: Path,
    images_subdir: Path,
    demand_name: str,
    global_counter: Dict[str, Any],
) -> Tuple[str, List[Tuple[str, Path]]]:
    """
    解析 MD 块中的图片并复制到 images_subdir：
      - 支持 Markdown ![alt](src) 与 <img src="..." alt="...">
      - 仅处理本地路径（相对 md_base_dir）；跳过 http/https/data
      - 命名规则与 Word 版一致：<需求标题>_全局序号.扩展名
    返回：
      - cleaned_text: 从 text_only 中移除图片占位后的文本
      - saved_list: [(saved_filename, saved_abs_path), ...]
    """
    found: List[Tuple[str, str]] = []
    # 先找 MD 图片
    for m in _MD_IMG_RE.finditer(block_full):
        alt = (m.group("alt") or "").strip()
        src = (m.group("src") or "").strip()
        if src:
            found.append((alt, src))
    # 再找 HTML 图片
    for m in _HTML_IMG_RE.finditer(block_full):
        src = (m.group("src") or "").strip()
        alt = (m.group("alt") or "").strip() if m.groupdict().get("alt") is not None else ""
        if src:
            found.append((alt, src))

    saved: List[Tuple[str, Path]] = []
    created_dir = False
    seen: Dict[str, str] = global_counter.setdefault("seen", {})  # src_abs -> dest_name
    seen_hash: Dict[str, str] = global_counter.setdefault("seen_hash", {})  # md5 -> dest_name

    for alt, src in found:
        # 跳过远程/内联图片
        if _is_http_or_data(src):
            continue
        src_path = Path(src)
        if not src_path.is_absolute():
            src_path = (md_base_dir / src_path).resolve()
        if not src_path.exists() or not src_path.is_file():
            continue

        src_key = str(src_path)

        # 先按路径复用（并覆盖写入）
        if src_key in seen:
            dest_name = seen[src_key]
            dest_path = images_subdir / dest_name
            try:
                if not created_dir:
                    images_subdir.mkdir(parents=True, exist_ok=True)
                    created_dir = True
                shutil.copyfile(str(src_path), str(dest_path))  # 覆盖
            except Exception:
                continue
            saved.append((dest_name, dest_path))
            continue

        # 再按内容哈希复用（不同路径但同一图片）
        try:
            h = hashlib.md5()
            with src_path.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 512), b""):
                    h.update(chunk)
            hash_key = h.hexdigest()
        except Exception:
            hash_key = None

        if hash_key and hash_key in seen_hash:
            dest_name = seen_hash[hash_key]
            dest_path = images_subdir / dest_name
            seen[src_key] = dest_name
            try:
                if not created_dir:
                    images_subdir.mkdir(parents=True, exist_ok=True)
                    created_dir = True
                shutil.copyfile(str(src_path), str(dest_path))  # 覆盖
            except Exception:
                continue
            saved.append((dest_name, dest_path))
            continue

        src_suffix = src_path.suffix or ".png"
        # 命名：<需求标题>_全局序号.扩展名
        global_counter["val"] += 1
        seq = global_counter["val"]
        base_name_no_ext = _sanitize_filename(demand_name) or "image"
        base = f"{base_name_no_ext}_{seq}{src_suffix}"
        dest_name = base
        dest_path = images_subdir / dest_name

        try:
            if not created_dir:
                images_subdir.mkdir(parents=True, exist_ok=True)
                created_dir = True
            if dest_path.exists():
                dest_path.unlink()
            shutil.copyfile(str(src_path), str(dest_path))
            seen[src_key] = dest_name
            if hash_key:
                seen_hash[hash_key] = dest_name
        except Exception:
            continue

        saved.append((dest_name, dest_path))

    # 从正文文本中移除图片占位（仅针对 text_only）
    cleaned = _MD_IMG_RE.sub("", text_only or "")
    cleaned = _HTML_IMG_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, saved


from src.generate.utils.config_loader import load_config  # type: ignore


def extract_function_points_pdf(cfg) -> None:
    """
    PDF 后台 Step1：
      - 基于 parse_pdf_structure + MinerU MD，对齐 Word Step1 输出结构
    需要 cfg 字段：DOCX_PATH, OUT_JSON_FULL, IMG_OUT_DIR, TABLE_OUT_DIR,
                 DEMAND_DOC_NAME, DEMAND_URL, IMG_URL_PREFIX, TABLE_URL_PREFIX
    """
    from src.generate.document_processing.pdf_parser import parse_pdf_structure

    PDF_PATH       = Path(getattr(cfg, "DOCX_PATH"))  # 复用字段名
    OUT_JSON_FULL  = Path(getattr(cfg, "OUT_JSON_FULL"))
    IMG_OUT_DIR    = Path(getattr(cfg, "IMG_OUT_DIR"))
    # PDF 图片输出目录：images_dir/文件名_pdf
    IMG_OUT_DIR    = IMG_OUT_DIR / f"{PDF_PATH.stem}_pdf"
    DEMAND_DOC_NAME = str(getattr(cfg, "DEMAND_DOC_NAME", ""))
    DEMAND_URL      = str(getattr(cfg, "DEMAND_URL", ""))

    RESPONSE_JSON   = Path(getattr(cfg, "RESPONSE_JSON", "")) if hasattr(cfg, "RESPONSE_JSON") else None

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
                children_n = n.get("children")
                if isinstance(children_n, list) and children_n:
                    for ch in _iter_nodes(children_n):
                        yield ch

        for n in _iter_nodes(resp_data):
            if bool(n.get("is_leaf")) and isinstance(n.get("name_path"), str):
                response_leaf_meta[n["name_path"]] = n

    parsed = parse_pdf_structure(str(PDF_PATH))
    headings: List[Tuple[int, int, str]] = parsed.get("headings", [])
    parent: Dict[int, Optional[int]] = parsed.get("parent", {})
    children: Dict[int, List[int]] = parsed.get("children", {})
    text_map: Dict[int, str] = parsed.get("text_map", {})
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

    # 调用 MinerU 获取 MD，并建立 PDF 标题到 MD 标题的映射
    cfg_global = load_config()
    mineru_cfg = cfg_global.get("MINERU_URL") or {}
    mineru_url = str(mineru_cfg.get("url", "")).strip()
    if not mineru_url:
        print("配置文件中未找到 MINERU_URL.url", file=sys.stderr)
        return

    print(f"调用 MinerU 生成 Json: {mineru_url}", file=sys.stderr)
    try:
        with open(PDF_PATH, "rb") as f:
            files = {"file": (PDF_PATH.name, f, "application/pdf")}
            resp = requests.post(mineru_url, files=files, timeout=600)
        resp.raise_for_status()
        resp_json = resp.json()
        md_content = resp_json.get("md_content")
        if not isinstance(md_content, str):
            print("MinerU 响应中缺少 md_content 字段或类型非字符串", file=sys.stderr)
            return
    except requests.RequestException as e:
        print(f"调用 MinerU 失败: {e}", file=sys.stderr)
        return
    except json.JSONDecodeError as e:
        print(f"解析 MinerU 响应 JSON 失败: {e}", file=sys.stderr)
        return

    md_text = md_content
    md_headings = parse_md_headings_with_spans(md_text)
    md_index_pair, md_occurrences, md_headings = build_md_indices(md_text, md_headings)
    md_used_count: Dict[str, int] = {k: 0 for k in md_occurrences}

    # MinerU 图片根目录：output_dir/uuid/vlm
    img_src_base_dir = None
    out_dir = resp_json.get("output_dir")
    uuid = resp_json.get("uuid")
    if isinstance(out_dir, str) and isinstance(uuid, str):
        cand = Path(out_dir) / uuid / "vlm"
        img_src_base_dir = cand

    # 清空输出图片目录，避免残留旧文件
    try:
        if IMG_OUT_DIR.exists():
            for p in IMG_OUT_DIR.glob("*"):
                try:
                    p.unlink()
                except Exception:
                    pass
        IMG_OUT_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

    pdf_to_md: Dict[int, int] = {}
    pdf_headings: List[Tuple[int, int, str]] = headings
    for node_idx, _lvl_abs, _t in pdf_headings:
        title = (text_map.get(node_idx) or "").strip()
        pidx_all = parent.get(node_idx)
        parent_title_all = (text_map.get(pidx_all) or "").strip() if pidx_all is not None else ""

        norm_all = normalize_title(title)
        pnorm_all = normalize_title(parent_title_all)
        if not norm_all:
            continue

        key_all = (norm_all, pnorm_all)
        hit_idx_all: Optional[int] = None

        # 先用 (子标题, 父标题) 双键精确匹配
        if key_all in md_index_pair:
            target_title_all = md_index_pair[key_all]
            for j, (_lvl_md, t_md, _s_md, _e_md) in enumerate(md_headings):
                if t_md == target_title_all:
                    hit_idx_all = j
                    break
        # 再退化到仅按标题文本分配第 N 次出现
        elif norm_all in md_occurrences and md_occurrences[norm_all]:
            used_all = md_used_count.get(norm_all, 0)
            idx_list_all = md_occurrences[norm_all]
            if used_all < len(idx_list_all):
                hit_idx_all = idx_list_all[used_all]
                md_used_count[norm_all] = used_all + 1

        if hit_idx_all is not None:
            pdf_to_md[node_idx] = hit_idx_all

    DEMAND_DOC_NAME = PDF_PATH.name
    DEMAND_URL = str(PDF_PATH)

    results: List[Dict[str, Any]] = []
    img_counter: Dict[str, int] = {"val": 0}

    # 按 MD 子树聚合正文、表格与图片
    for i in leaf_nodes:
        leaf_title = (text_map.get(i) or "").strip()
        if not leaf_title:
            continue

        hit_idx: Optional[int] = pdf_to_md.get(i)

        content = ""
        tables_texts: List[str] = []
        images_saved: List[Tuple[str, Path]] = []

        if hit_idx is not None:
            subtree_nodes = set()
            stack_nodes = [i]
            while stack_nodes:
                n = stack_nodes.pop()
                if n in subtree_nodes:
                    continue
                subtree_nodes.add(n)
                stack_nodes.extend(children.get(n, []) or [])

            boundary_md_idx: Optional[int] = None
            order_i = head_order.get(i)
            if order_i is not None:
                for k in range(order_i + 1, len(headings)):
                    node_k, _lvl_k, _t_k = headings[k]
                    if node_k in subtree_nodes:
                        continue
                    if node_k in pdf_to_md:
                        boundary_md_idx = pdf_to_md[node_k]
                        break

            _lvl_parent, _title_parent, _start_parent, end_parent = md_headings[hit_idx]
            if boundary_md_idx is not None and boundary_md_idx < len(md_headings):
                stop_idx = boundary_md_idx
                section_end = md_headings[boundary_md_idx][2]
            else:
                stop_idx = len(md_headings)
                section_end = len(md_text)

            block_full = md_text[end_parent:section_end]

            text_chunks: List[str] = []
            tables_html: List[str] = []
            for sub_idx in range(hit_idx, stop_idx):
                _sub_lvl, _sub_title, sub_start, sub_end = md_headings[sub_idx]
                next_start = md_headings[sub_idx + 1][2] if sub_idx + 1 < len(md_headings) else len(md_text)
                sub_block = md_text[sub_end:next_start]
                sub_tables = re.findall(r"<table[\s\S]*?</table>", sub_block, flags=re.IGNORECASE)
                sub_text = re.sub(r"<table[\s\S]*?</table>", "", sub_block, flags=re.IGNORECASE).strip()
                if sub_text:
                    text_chunks.append(sub_text.strip())
                if sub_tables:
                    tables_html.extend(sub_tables)

            text_only = "\n\n".join(text_chunks).strip()

            cleaned_text, images_saved = extract_images_and_clean_text(
                block_full=block_full,
                text_only=text_only,
                md_base_dir=(img_src_base_dir or PDF_PATH.parent),
                images_subdir=IMG_OUT_DIR,
                demand_name=leaf_title,
                global_counter=img_counter,
            )
            content = cleaned_text

            for th in tables_html:
                if th:
                    tables_texts.append(th)
                    # 如需将 HTML 表格转为纯文本，可改用：
                    # t_text = html_table_to_text(th)
                    # if t_text:
                    #     tables_texts.append(t_text)

        # 祖先路径
        path_idxs: List[int] = []
        p = i
        while p is not None:
            path_idxs.append(p)
            p = parent.get(p)
        path_idxs.reverse()

        # 构建 name_path（用于在响应 JSON 中查找对应叶子；需与前端保持一致，包含章节根）
        name_path = "/" + "/".join([text_map.get(x, "") for x in path_idxs])

        meta = response_leaf_meta.get(name_path)
        if not meta:
            # 未在响应 JSON 中出现的叶子视为“非前端可见功能点”，直接跳过，避免产生不一致的 ID
            continue

        did = meta.get("demand_id")
        parent_id_val = meta.get("parent_id", 0)
        name_path_out = meta.get("name_path", name_path)
        id_path_out = meta.get("id_path", "")
        demand_name_out = meta.get("demand_name", leaf_title)

        results.append({
            "data_id": len(results) + 1,
            "demand_id": did,
            "demand_name": demand_name_out,
            "content": clean_desc(content),
            "type": "text",
            "is_leaf": True,
            "level": level_abs.get(i, 0),
            "parent_id": parent_id_val,
            "name_path": name_path_out,
            "id_path": id_path_out,
            "children": "",
            "img_title": "",
            "demand_doc_name": DEMAND_DOC_NAME,
            "demand_url": DEMAND_URL,
        })

        for _seq, tbl_text in enumerate(tables_texts, start=1):
            results.append({
                "data_id": len(results) + 1,
                "demand_id": did,
                "demand_name": demand_name_out,
                "content": tbl_text,
                "type": "table",
                "is_leaf": True,
                "level": level_abs.get(i, 0),
                "parent_id": parent_id_val,
                "name_path": name_path_out,
                "id_path": id_path_out,
                "children": "",
                "img_title": "",
                "demand_doc_name": DEMAND_DOC_NAME,
                "demand_url": DEMAND_URL,
            })

        # 追加图片记录：一条记录对应一张图片，img_title 为文件名
        for img_name, img_path in images_saved:
                results.append({
                    "data_id": len(results) + 1,
                    "demand_id": did,
                    "demand_name": demand_name_out,
                "content": "",
                    "type": "image",
                    "is_leaf": True,
                    "level": level_abs.get(i, 0),
                    "parent_id": parent_id_val,
                    "name_path": name_path_out,
                    "id_path": id_path_out,
                    "children": "",
                    "img_title": img_name,
                    "demand_doc_name": DEMAND_DOC_NAME,
                    "demand_url": DEMAND_URL,
                })

    # 落盘
    OUT_JSON_FULL.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON_FULL, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"done(pdf). full={OUT_JSON_FULL}, leaves={len(results)}")


