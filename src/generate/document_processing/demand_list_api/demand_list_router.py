from __future__ import annotations
import json
import shutil
import subprocess
import time
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import List, Tuple, Dict, Any
import hashlib

import requests
from src.generate.utils.config_loader import get_demand_list_config, load_config


SUPPORTED_EXTS = {".doc", ".docx", ".pdf"}


def _payload(code: str, message: str, data: Any | None = None, success: bool | None = None) -> Dict[str, Any]:
    if success is None:
        success = (code == "000000")
    return {
        "code": code,
        "success": bool(success),
        "message": message,
        "time_stamp": datetime.now().isoformat(timespec="seconds"),
        "data": ([] if not success and data is None else (data if data is not None else [])),
    }


def _normalize_tree_data(data: Any) -> Any:
    # 规范化 is_leaf -> bool，并递归 children（当 children 为对象列表时）
    def normalize_node(node: dict) -> dict:
        try:
            node["is_leaf"] = bool(node.get("is_leaf", 0))
        except Exception:
            node["is_leaf"] = bool(node.get("is_leaf"))
        children = node.get("children")
        if isinstance(children, list) and children and isinstance(children[0], dict):
            node["children"] = [normalize_node(ch) for ch in children]
        return node

    if isinstance(data, list):
        return [normalize_node(n) for n in data]
    if isinstance(data, dict):
        return normalize_node(data)
    return data


def _norm(value):
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() == "string":
        return None
    return s


def _download_or_read(input_path: str) -> Tuple[Path, str, float, bool]:
    """
    下载或读取本地文件，返回：(保存后的绝对路径, 安全文件名, 下载/读取耗时ms)
    保存目录：严格从配置 DEMAND_LIST_CONFIG.download_dir 读取（仅用于远程下载）
    本地绝对路径：直接使用原文件（不复制、不落盘）
    """
    t0 = time.perf_counter()
    is_remote = input_path.startswith("http://") or input_path.startswith("https://")

    created_copy = False  # 仅当远程下载时会在 download_dir 生成副本
    if is_remote:
        url = input_path
        try:
            resp = requests.get(url, timeout=30, stream=True, allow_redirects=True)
        except requests.exceptions.ConnectTimeout as e:
            raise RuntimeError(f"__NET_TIMEOUT__::{url}::{e}")
        except requests.exceptions.ConnectionError as e:
            raise RuntimeError(f"__NET_CONN__::{url}::{e}")
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"__NET_REQ__::{url}::{e}")

        if resp.status_code == 200:
            content = resp.content
            parsed = urllib.parse.urlparse(url)
            safe_name = Path(parsed.path).name or "downloaded.docx"
        elif resp.status_code == 404:
            raise FileNotFoundError(url)
        else:
            raise RuntimeError(f"__HTTP__::{resp.status_code}")
        # 落盘目录：只读配置，缺失即报错
        cfg = get_demand_list_config()
        if not cfg or not cfg.get("download_dir"):
            raise RuntimeError("配置缺失: DEMAND_LIST_CONFIG.download_dir")
        save_dir = Path(cfg["download_dir"])
        save_dir.mkdir(parents=True, exist_ok=True)
        dest = save_dir / Path(safe_name).name
        with open(dest, "wb") as f:
            f.write(content or b"")
        created_copy = True
    else:
        local_path = Path(input_path)
        if not local_path.exists():
            raise FileNotFoundError(str(local_path))
        # 本地路径直读：不复制文件，直接使用原路径
        safe_name = local_path.name or "downloaded.docx"
        dest = local_path.resolve()

    # 基础有效性校验，避免误下错误页/JSON/损坏文件
    try:
        # 1) 存在且非空
        if (not dest.exists()) or dest.stat().st_size <= 0:
            raise ValueError("empty file")
        # 2) 头部快速探测（JSON/HTML 错误页）
        with open(dest, "rb") as _fh:
            _head = _fh.read(2048)
        _strip_head = _head.lstrip()
        if _strip_head.startswith(b"{") or b"<html" in _strip_head.lower():
            # 进一步尝试解析JSON（忽略解析失败，只要形似JSON/HTML即视为无效）
            try:
                _ = json.loads(_strip_head.decode("utf-8", errors="ignore"))
            except Exception:
                pass
            raise ValueError("invalid content (json/html)")
        # 3) 按扩展名做轻量校验
        _ext = dest.suffix.lower()
        if _ext == ".docx":
            import zipfile
            if not zipfile.is_zipfile(dest):
                raise ValueError("invalid docx package")
        elif _ext == ".pdf":
            # PDF 文件头必须以 %PDF- 开始
            if not _strip_head.startswith(b"%PDF-") and not _strip_head.startswith(b"%pdf-"):
                raise ValueError("invalid pdf header")
        elif _ext == ".doc":
            # 旧版 .doc 为 OLE2 复合文档，魔数 D0 CF 11 E0 A1 B1 1A E1（此处检查前4字节）
            ole_magic4 = b"\xD0\xCF\x11\xE0"
            if not _strip_head.startswith(ole_magic4):
                raise ValueError("invalid doc ole header")
    except Exception as e:
        try:
            if created_copy and dest.exists():
                dest.unlink()
        except Exception:
            pass
        raise RuntimeError(f"__CONTENT__::{e}")

    download_ms = (time.perf_counter() - t0) * 1000.0
    return dest, safe_name, download_ms, created_copy


def _convert_doc_to_docx(src_path: Path, soffice_bin: str) -> Tuple[Path, float]:
    t0 = time.perf_counter()
    out_dir = src_path.parent.resolve()
    cmd = [
        soffice_bin,
        "--headless",
        "--convert-to", "docx",
        "--outdir", str(out_dir),
        str(src_path),
    ]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    if result.returncode != 0:
        raise RuntimeError((result.stderr.decode(errors="ignore") or result.stdout.decode(errors="ignore")) or "doc->docx convert failed")

    converted = src_path.with_suffix(".docx")
    if not converted.exists():
        raise FileNotFoundError("转换后文件未找到")
    convert_ms = (time.perf_counter() - t0) * 1000.0
    return converted, convert_ms


def _extract_docx_data(docx_path: Path, docx_name: str) -> Tuple[List[Dict[str, Any]], float]:
    # 延迟导入，避免未安装依赖影响其他接口
    from src.generate.document_processing.demand_list_api.word_demand_list_response import extract_function_points_mem
    t0 = time.perf_counter()
    data = extract_function_points_mem(str(docx_path), docx_name)
    parse_ms = (time.perf_counter() - t0) * 1000.0
    return data, parse_ms


def _extract_pdf_data(pdf_path: Path, pdf_name: str) -> Tuple[List[Dict[str, Any]], float]:
    """PDF 前端：生成树并落盘，再调用原 PDF Step1 落盘 doc_info/full_info/img_title。"""
    from src.generate.document_processing.demand_list_api.pdf_demand_list_response import extract_function_points_pdf as extract_pdf_tree
    from src.generate.document_processing.extract_funcPoint_pdf import extract_function_points_pdf as extract_pdf_step1

    t0 = time.perf_counter()

    cfg = get_demand_list_config() or {}
    required_keys = [
        "demand_url_prefix",
        "processed_full_info_dir",
        "images_dir",
        "tables_dir",
        "img_url_prefix",
        "table_url_prefix",
        "demand_list_response_dir",
    ]
    missing = [k for k in required_keys if not cfg.get(k)]
    if missing:
        raise RuntimeError(f"配置缺失: DEMAND_LIST_CONFIG 缺少 {', '.join(missing)}")

    stem = Path(pdf_name).stem
    response_dir = Path(cfg["demand_list_response_dir"])
    response_json = response_dir / f"demand_list_response_{stem}_pdf.json"

    # 1) 生成树并落盘 demand_list_response
    data = extract_pdf_tree(str(pdf_path), pdf_name, out_json=response_json)

    # 2) 调用原 PDF Step1，生成 doc_info/full_info/img_title
    class Cfg:
        DOCX_PATH = Path(pdf_path)
        STEM = stem
        OUT_JSON_FULL = Path(cfg["processed_full_info_dir"]) / f"demand_doc_info_{stem}.json"
        IMG_OUT_DIR = Path(cfg["images_dir"])
        TABLE_OUT_DIR = Path(cfg["tables_dir"])
        RESPONSE_JSON = response_json
        DEMAND_DOC_NAME = pdf_name
        DEMAND_URL = f"{cfg['demand_url_prefix']}{pdf_name}"
        IMG_URL_PREFIX = cfg["img_url_prefix"]
        TABLE_URL_PREFIX = cfg["table_url_prefix"]

    extract_pdf_step1(Cfg)

    # 3) prototype_name：复制 img_title 对应图片为 md5 前缀的新文件名，写入响应
    def _file_md5(p: Path) -> str:
        h = hashlib.md5()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    doc_md5 = _file_md5(Path(pdf_path))

    # 3.1) 汇总 img_title（按 name_path 分组）
    leaf_imgs: Dict[str, List[str]] = {}
    try:
        with open(Cfg.OUT_JSON_FULL, "r", encoding="utf-8") as rf:
            full_info = json.load(rf) or []
        for rec in full_info:
            if not isinstance(rec, dict):
                continue
            if rec.get("type") != "image":
                continue
            np = rec.get("name_path")
            img = rec.get("img_title")
            if isinstance(np, str) and isinstance(img, str) and img:
                leaf_imgs.setdefault(np, []).append(img)
    except Exception:
        leaf_imgs = {}

    # 3.2) 复制为 md5 前缀的新文件名
    proto_cfg = load_config()
    file_service = (proto_cfg.get("FILE_SERVICE") or {}) if isinstance(proto_cfg, dict) else {}
    base_dir = str(file_service.get("base_dir") or "").strip() if isinstance(file_service, dict) else ""
    if not base_dir:
        raise RuntimeError("配置缺失: FILE_SERVICE.base_dir")
    proto_dir = Path(base_dir).expanduser() / "prototypes"
    proto_map: Dict[str, List[str]] = {}
    if leaf_imgs:
        src_dir = Path(cfg["images_dir"]) / f"{stem}_pdf"
        proto_dir.mkdir(parents=True, exist_ok=True)
        for np, imgs in leaf_imgs.items():
            new_list: List[str] = []
            for old_name in imgs or []:
                if not isinstance(old_name, str) or not old_name.strip():
                    continue
                parts = old_name.rsplit("_", 1)
                if len(parts) == 2:
                    new_name = f"{doc_md5}_{parts[1]}"
                else:
                    new_name = f"{doc_md5}_{old_name}"
                src = src_dir / old_name
                dst = proto_dir / new_name
                if src.exists():
                    try:
                        shutil.copyfile(src, dst)
                        new_list.append(new_name)
                    except Exception:
                        continue
            proto_map[np] = new_list

    # 3.3) 回填到树并重写响应 JSON
    def _fill(nodes: List[Dict[str, Any]]) -> None:
        for n in nodes or []:
            if not isinstance(n, dict):
                continue
            np = n.get("name_path")
            imgs = leaf_imgs.get(np, [])
            protos = proto_map.get(np, [])
            n["img_title"] = json.dumps(imgs, ensure_ascii=False)
            n["prototype_name"] = json.dumps(protos, ensure_ascii=False)
            ch = n.get("children")
            if isinstance(ch, list):
                _fill(ch)

    _fill(data)

    # 3.4) 对 img_title/prototype_name 去重（字符串列表）
    def _dedup_list_str(s: str) -> str:
        try:
            arr = json.loads(s) if isinstance(s, str) else []
        except Exception:
            arr = []
        if not isinstance(arr, list):
            return "[]"
        seen_local = set()
        out = []
        for x in arr:
            if not isinstance(x, str):
                continue
            if x in seen_local:
                continue
            seen_local.add(x)
            out.append(x)
        return json.dumps(out, ensure_ascii=False)

    def _dedup(nodes: List[Dict[str, Any]]) -> None:
        for n in nodes or []:
            if not isinstance(n, dict):
                continue
            if "img_title" in n:
                n["img_title"] = _dedup_list_str(n.get("img_title", "[]"))
            if "prototype_name" in n:
                n["prototype_name"] = _dedup_list_str(n.get("prototype_name", "[]"))
            ch = n.get("children")
            if isinstance(ch, list):
                _dedup(ch)

    _dedup(data)

    # 3.4) 响应中去掉 img_title（仅落盘 doc_info 保留）
    def _strip_img_title(nodes: List[Dict[str, Any]]) -> None:
        for n in nodes or []:
            if not isinstance(n, dict):
                continue
            n.pop("img_title", None)
            ch = n.get("children")
            if isinstance(ch, list):
                _strip_img_title(ch)

    _strip_img_title(data)

    try:
        response_json.parent.mkdir(parents=True, exist_ok=True)
        with open(response_json, "w", encoding="utf-8") as wf:
            json.dump(data, wf, ensure_ascii=False, indent=2)
    except Exception:
        pass

    parse_ms = (time.perf_counter() - t0) * 1000.0
    return data, parse_ms


def route(file_path: str | None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    统一路由：
      - 下载/读取并落盘
      - 按扩展名分支（.doc -> 转 .docx；.docx 直解析；.pdf 预留）
      - 调用解析写出 JSON，并读取与规范化
      - 返回 (payload, metrics)
    metrics 字段：download_ms, convert_ms, parse_ms, total_ms, resolved_path
    """
    t_total_start = time.perf_counter()

    # 1) 规范化与必填校验
    input_path = _norm(file_path)
    if not input_path:
        payload = _payload("000001", "缺少入参：请在请求体中传入 file_path（完整路径或URL）", data=[])
        return payload, {
            "download_ms": 0.0,
            "convert_ms": 0.0,
            "parse_ms": 0.0,
            "total_ms": (time.perf_counter() - t_total_start) * 1000.0,
            "resolved_path": None,
        }

    # 2) 下载/读取 + 落盘
    try:
        resolved, safe_name, download_ms, created_copy = _download_or_read(input_path)
    except FileNotFoundError as fe:
        payload = _payload("000002", f"文件不存在: {getattr(fe, 'filename', input_path)}", data=[])
        return payload, {"download_ms": 0.0, "convert_ms": 0.0, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": None}
    except RuntimeError as re_err:
        msg = str(re_err)
        if msg.startswith("__NET_TIMEOUT__::"):
            payload = _payload("000012", f"网络超时: {input_path}", data=[])
        elif msg.startswith("__NET_CONN__::"):
            payload = _payload("000012", f"网络连接失败: {input_path}", data=[])
        elif msg.startswith("__NET_REQ__::"):
            payload = _payload("000012", f"网络请求异常: {input_path}", data=[])
        elif msg.startswith("__HTTP__::"):
            code = msg.split("::", 2)[1]
            payload = _payload("000013", f"下载失败: HTTP {code}", data=[])
        elif msg.startswith("__CONTENT__::"):
            payload = _payload("000013", "下载失败: 内容无效（疑似错误页或文件损坏）", data=[])
        else:
            payload = _payload("000011", msg, data=[])
        return payload, {"download_ms": 0.0, "convert_ms": 0.0, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": None}

    # 3) 扩展名与转换
    convert_ms = 0.0
    parse_ms = 0.0
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTS:
        payload = _payload("000001", "仅支持 .doc/.docx/.pdf", data=[])
        return payload, {"download_ms": download_ms, "convert_ms": 0.0, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}

    try:
        cleanup_paths: List[Path] = []
        if created_copy:
            cleanup_paths.append(resolved)
        if ext == ".doc":
            soffice = shutil.which("soffice") or shutil.which("libreoffice")
            if not soffice:
                payload = _payload("000014", "缺少转换工具: 未找到 libreoffice/soffice，请安装后再试", data=[])
                return payload, {"download_ms": download_ms, "convert_ms": 0.0, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}
            converted, convert_ms = _convert_doc_to_docx(resolved, soffice)
            data, parse_ms = _extract_docx_data(converted, converted.name)
            resolved_path_for_metrics = converted
            # 无论本地/远程，转换出的 .docx 都属于本次中间产物，需要清理
            cleanup_paths.append(converted)
        elif ext == ".docx":
            data, parse_ms = _extract_docx_data(resolved, resolved.name)
            resolved_path_for_metrics = resolved
        else:  # .pdf 分支
            data, parse_ms = _extract_pdf_data(resolved, resolved.name)
            resolved_path_for_metrics = resolved

        # 4) 规范化
        data = _normalize_tree_data(data)

        # 5) 基于最终待解析文件的 MD5 去重（写注册表），不影响主流程
        def _compute_md5_file(p: Path, chunk_size: int = 1024 * 1024) -> str:
            m = hashlib.md5()
            with open(p, 'rb') as rf:
                for ch in iter(lambda: rf.read(chunk_size), b''):
                    m.update(ch)
            return m.hexdigest()

        is_duplicate = False
        try:
            md5_val = _compute_md5_file(resolved_path_for_metrics)
            cfg_md5 = get_demand_list_config() or {}
            md5_path_str = cfg_md5.get('md5_registry_path')
            if not md5_path_str:
                raise RuntimeError("缺少配置: DEMAND_LIST_CONFIG.md5_registry_path")
            md5_registry_path = Path(str(md5_path_str))
            md5_registry_path.parent.mkdir(parents=True, exist_ok=True)
            registry: Dict[str, Dict[str, Any]] = {}
            if md5_registry_path.exists():
                try:
                    with open(md5_registry_path, 'r', encoding='utf-8') as rf:
                        registry = json.load(rf) or {}
                except Exception:
                    registry = {}
            if isinstance(registry, list):
                registry = {k: {} for k in registry}
            if md5_val in registry:
                is_duplicate = True
            else:
                registry[md5_val] = {
                    'file_name': safe_name,
                    'time_stamp': datetime.now().isoformat(timespec='seconds')
                }
                try:
                    with open(md5_registry_path, 'w', encoding='utf-8') as wf:
                        json.dump(registry, wf, ensure_ascii=False, indent=2)
                except Exception:
                    pass
        except Exception:
            is_duplicate = False

        is_nonempty = bool(data) and (len(data) > 0)
        payload = _payload("000000" if is_nonempty else "000010", "success" if is_nonempty else "未解析到任何功能点", data=(data if is_nonempty else []), success=is_nonempty)

        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        metrics = {
            "download_ms": download_ms,
            "convert_ms": convert_ms,
            "parse_ms": parse_ms,
            "total_ms": total_ms,
            "resolved_path": str(resolved_path_for_metrics),
            "is_duplicate": bool(is_duplicate),
            "temp_cleanup_paths": [str(p) for p in cleanup_paths],
        }
        return payload, metrics
    except subprocess.TimeoutExpired:
        payload = _payload("000015", ".doc 转换超时", data=[])
        return payload, {"download_ms": download_ms, "convert_ms": convert_ms, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}
    except FileNotFoundError as fe:
        payload = _payload("000002", f"文件不存在: {getattr(fe, 'filename', str(resolved))}", data=[])
        return payload, {"download_ms": download_ms, "convert_ms": convert_ms, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}
    except RuntimeError as e:
        msg = str(e)
        payload = _payload("000015", f".doc 转换失败: {msg}", data=[])
        return payload, {"download_ms": download_ms, "convert_ms": convert_ms, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}
    except ModuleNotFoundError as e:
        missing = getattr(e, "name", None)
        msg = f"依赖缺失: 未找到模块 {missing or str(e)}。请安装依赖 python-docx、rank-bm25，并确认存在模块 demand_list_api.word_demand_list_response"
        payload = _payload("000021", msg, data=[])
        return payload, {"download_ms": download_ms, "convert_ms": convert_ms, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}
    except ImportError as e:
        msg = f"模块导入失败（可能是语法错误或循环导入）: {e}。请检查 demand_list_api/word_demand_list_response.py 是否存在语法错误"
        payload = _payload("000022", msg, data=[])
        return payload, {"download_ms": download_ms, "convert_ms": convert_ms, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}
    except Exception as e:
        payload = _payload("000011", str(e), data=[])
        return payload, {"download_ms": download_ms, "convert_ms": convert_ms, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}


