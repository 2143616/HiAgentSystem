from __future__ import annotations
import json, re, uuid, base64, hashlib, shutil
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional, Union
from docx import Document
import requests
from functools import lru_cache

from src.generate.utils.config_loader import get_demand_list_config
from src.generate.utils.config_loader import load_config
from src.generate.document_processing.doc_parser import parse_doc_structure, heading_level_from_style
from src.generate.document_processing.extract_funcPoint import save_images_as_jpg_in_range
from src.prompts.image_describe_prompt import IMAGE_DESCRIBE_DEFAULT_PROMPT_WITH_TABEL


@lru_cache(maxsize=1)
def _log_prototype_check_llm_service_once(base_url: str, model: str, headers_json: str) -> None:
    headers = json.loads(headers_json) if headers_json else {"Content-Type": "application/json"}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": [{"type": "text", "text": "ping"}]}],
        "temperature": 0,
        "max_tokens": 1,
    }
    resp = requests.post(f"{base_url}/chat/completions", headers=headers, data=json.dumps(payload), timeout=10)
    if resp.status_code == 200:
        from src.log_set import LogManager
        LogManager.get_logger("DemandList").info(
            "原型图判定使用大模型服务: url=%s/chat/completions, model=%s",
            base_url,
            model,
        )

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
    scored: List[Tuple[int, float, str]] = []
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
    out_json_path: Optional[Path] = Path(out_json) if out_json is not None else None

    parsed = parse_doc_structure(docx_path)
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

    doc = Document(docx_path)
    head_order: Dict[int, int] = {idx: k for k, (idx, _, _) in enumerate(headings)}
    head_idxs = [i for (i, _, _) in headings]

    cfg = get_demand_list_config() or {}
    images_dir_cfg = cfg.get("images_dir")
    images_out_dir: Optional[Path] = None
    if images_dir_cfg:
        images_out_dir = Path(str(images_dir_cfg)) / f"{Path(docx_path).stem}_docx"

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

    enable_prototype_name = False
    # enable_prototype_name = True

    leaf_img_titles: Dict[int, List[str]] = {}
    if enable_prototype_name and images_out_dir is not None:
        img_counter = [0]
        leaf_idxs = [i for i in effective_nodes if not any((ch in effective_set) for ch in (children.get(i, []) or []))]
        leaf_idxs.sort(key=lambda x: head_order.get(x, x))
        for k, i in enumerate(leaf_idxs):
            try:
                start = i + 1
                end = leaf_idxs[k + 1] if k + 1 < len(leaf_idxs) else len(doc.paragraphs)
                titles = save_images_as_jpg_in_range(doc, start, end, strip_number_prefix(text_map[i]), images_out_dir, img_counter)
                leaf_img_titles[i] = titles or []
            except Exception:
                continue
    else:
        images_out_dir = None

    def _normalize_openai_base_url(url: str) -> str:
        u = (url or "").rstrip("/")
        for suffix in ["/chat/completions", "/v1/chat/completions", "/completions", "/v1/completions"]:
            if u.endswith(suffix):
                u = u[: -len(suffix)]
        if not u.endswith("/v1"):
            u = u + "/v1"
        return u

    def _classify_prototypes(img_dir: Path, all_titles: List[str]) -> Dict[str, bool]:
        cfg = load_config()
        llm = cfg.get("LLM", {}) if isinstance(cfg, dict) else {}
        base_url = _normalize_openai_base_url(str(llm.get("url", "")).strip())
        model = str(llm.get("model_name", "")).strip()
        api_key = str(llm.get("api_key", "") or "").strip()
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        try:
            _log_prototype_check_llm_service_once(base_url, model, json.dumps(headers, ensure_ascii=False))
        except Exception:
            pass

        out: Dict[str, bool] = {}
        for title in all_titles:
            p = img_dir / title
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            payload = {
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                            {"type": "text", "text": IMAGE_DESCRIBE_DEFAULT_PROMPT_WITH_TABEL},
                        ],
                    }
                ],
                "temperature": 0.1,
                "max_tokens": 10,
            }
            resp = requests.post(f"{base_url}/chat/completions", headers=headers, data=json.dumps(payload), timeout=120)
            if resp.status_code != 200:
                raise RuntimeError(f"llm http {resp.status_code}")
            data = resp.json() or {}
            content = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip().upper()
            out[title] = ("YES" in content)
        return out

    leaf_prototype_titles: Dict[int, List[str]] = {}
    if enable_prototype_name and images_out_dir is not None and leaf_img_titles:
        uniq_titles = sorted({t for ts in leaf_img_titles.values() for t in (ts or []) if isinstance(t, str) and t})
        title_is_proto = _classify_prototypes(images_out_dir, uniq_titles)
        for i, ts in leaf_img_titles.items():
            leaf_prototype_titles[i] = [t for t in (ts or []) if title_is_proto.get(t)]

    def _file_md5(p: Path) -> str:
        h = hashlib.md5()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    leaf_prototype_names: Dict[int, List[str]] = {}
    if enable_prototype_name and images_out_dir is not None and leaf_prototype_titles:
        cfg = load_config()
        file_service = (cfg.get("FILE_SERVICE") or {}) if isinstance(cfg, dict) else {}
        base_dir = str(file_service.get("base_dir") or "").strip() if isinstance(file_service, dict) else ""
        if not base_dir:
            raise RuntimeError("配置缺失: FILE_SERVICE.base_dir")
        prototype_dir = Path(base_dir).expanduser() / "prototypes"
        doc_md5 = _file_md5(Path(docx_path))
        prototype_dir.mkdir(parents=True, exist_ok=True)
        for i, ts in leaf_prototype_titles.items():
            new_list: List[str] = []
            for old_name in ts or []:
                if not isinstance(old_name, str) or not old_name.strip():
                    continue
                parts = old_name.rsplit("_", 1)
                if len(parts) == 2:
                    new_name = f"{doc_md5}_{parts[1]}"
                else:
                    new_name = f"{doc_md5}_{old_name}"
                src = images_out_dir / old_name
                dst = prototype_dir / new_name
                if src.exists():
                    shutil.copyfile(src, dst)
                    new_list.append(new_name)
            leaf_prototype_names[i] = new_list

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

        node_rec_by_idx[i] = {
            "demand_id": uuid_by_idx[i],
            "demand_name": strip_number_prefix(text_map[i]),
            "demand_description": f"功能点名称：{strip_number_prefix(text_map[i])} | 功能点目录：{name_path}",
            "is_leaf": bool(i in global_leaves),
            "level": lvl_out,
            "parent_id": parent_id,
            "name_path": name_path,
            "id_path": id_path,
            "img_title": json.dumps(leaf_img_titles.get(i, []), ensure_ascii=False),
            "prototype_name": json.dumps(leaf_prototype_names.get(i, []), ensure_ascii=False),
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

    if out_json_path is not None:
        out_json_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_json_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

    def _strip_img_title(x: Any) -> None:
        if isinstance(x, list):
            for it in x:
                _strip_img_title(it)
            return
        if not isinstance(x, dict):
            return
        x.pop("img_title", None)
        ch = x.get("children")
        if isinstance(ch, list):
            _strip_img_title(ch)

    resp = json.loads(json.dumps(result, ensure_ascii=False))
    _strip_img_title(resp)
    return resp

# 兼容调用
def extract_function_points(*args):
    if len(args) == 2:
        docx_path, out_json = args
        docx_name = Path(str(docx_path)).name
        return _extract_impl(docx_path, docx_name, out_json)
    elif len(args) == 3:
        docx_path, docx_name, out_json = args
        return _extract_impl(docx_path, docx_name, out_json)
    else:
        raise TypeError("extract_function_points expects (docx_path, out_json) or (docx_path, docx_name, out_json)")

def _get_default_response_path(docx_name: str) -> Optional[Path]:
    cfg = get_demand_list_config() or {}
    base_dir = cfg.get("demand_list_response_dir")
    if not base_dir:
        return None
    base = Path(str(base_dir))
    stem = Path(str(docx_name)).stem
    ext = Path(str(docx_name)).suffix.lstrip(".").lower() or "docx"
    return base / f"demand_list_response_{stem}_{ext}.json"


def extract_function_points_mem(docx_path: Union[str, Path], docx_name: str) -> List[Dict[str, Any]]:
    out_json = _get_default_response_path(docx_name)
    return _extract_impl(docx_path, docx_name, out_json=out_json)


