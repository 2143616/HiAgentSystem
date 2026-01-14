from __future__ import annotations
import json
import shutil
import subprocess
import time
import urllib.parse
from datetime import datetime
import hashlib
from pathlib import Path
from typing import Tuple, Dict, Any

import requests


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


def _download_or_read(input_path: str) -> Tuple[Path, str, float]:
    """
    下载或读取本地文件，返回：(保存后的绝对路径, 安全文件名, 下载/读取耗时ms)
    保存目录：仅从 config.yml 的 download_dir 读取；
    未配置则抛错（不使用任何硬编码绝对路径）。
    """
    t0 = time.perf_counter()
    is_remote = input_path.startswith("http://") or input_path.startswith("https://")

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
    else:
        local_path = Path(input_path)
        if not local_path.exists():
            raise FileNotFoundError(str(local_path))
        with open(local_path, "rb") as f:
            content = f.read()
        safe_name = local_path.name or "downloaded.docx"

    # 落盘
    from src.generate.utils.config_loader import load_config
    _cfg = load_config()
    base_dir_str = None
    if isinstance(_cfg, dict):
        dl_cfg = _cfg.get('DEMAND_LIST_CONFIG') or {}
        base_dir_str = dl_cfg.get('download_dir')
    if not base_dir_str:
        raise RuntimeError("缺少配置: DEMAND_LIST_CONFIG.download_dir")

    save_dir = Path(str(base_dir_str))
    save_dir.mkdir(parents=True, exist_ok=True)
    dest = save_dir / Path(safe_name).name
    with open(dest, "wb") as f:
        f.write(content or b"")

    download_ms = (time.perf_counter() - t0) * 1000.0
    return dest, safe_name, download_ms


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


def _extract_docx(docx_path: Path, docx_name: str) -> Any:
    """纯内存解析 DOCX，返回结构化数据列表"""
    from src.generate.document_processing.demand_list_api.word_demand_list_response import (
        extract_function_points,
    )
    return extract_function_points(str(docx_path), docx_name)


def _extract_pdf(pdf_path: Path, pdf_name: str) -> Any:
    """纯内存解析 PDF，返回结构化数据列表"""
    from src.generate.document_processing.demand_list_api.pdf_demand_list_response import (
        extract_function_points_pdf,
    )
    return extract_function_points_pdf(str(pdf_path), pdf_name)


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
        resolved, safe_name, download_ms = _download_or_read(input_path)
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
        # 纯内存解析：不生成任何中间文件
        if ext == ".doc":
            soffice = shutil.which("soffice") or shutil.which("libreoffice")
            if not soffice:
                payload = _payload("000014", "缺少转换工具: 未找到 libreoffice/soffice，请安装后再试", data=[])
                return payload, {"download_ms": download_ms, "convert_ms": 0.0, "parse_ms": 0.0, "total_ms": (time.perf_counter() - t_total_start) * 1000.0, "resolved_path": str(resolved)}
            converted, convert_ms = _convert_doc_to_docx(resolved, soffice)
            t_parse = time.perf_counter()
            data = _extract_docx(converted, converted.name)
            parse_ms = (time.perf_counter() - t_parse) * 1000.0
            resolved_path_for_metrics = converted
        elif ext == ".docx":
            t_parse = time.perf_counter()
            data = _extract_docx(resolved, resolved.name)
            parse_ms = (time.perf_counter() - t_parse) * 1000.0
            resolved_path_for_metrics = resolved
        else:  # .pdf 分支
            t_parse = time.perf_counter()
            data = _extract_pdf(resolved, resolved.name)
            parse_ms = (time.perf_counter() - t_parse) * 1000.0
            resolved_path_for_metrics = resolved

        data = _normalize_tree_data(data)

        # ============ 基于最终待解析文件的 MD5 去重 ============
        def _compute_md5_file(p: Path, chunk_size: int = 1024 * 1024) -> str:
            m = hashlib.md5()
            with open(p, 'rb') as rf:
                while True:
                    ch = rf.read(chunk_size)
                    if not ch:
                        break
                    m.update(ch)
            return m.hexdigest()

        is_duplicate = False
        try:
            md5_val = _compute_md5_file(resolved_path_for_metrics)
            # 从配置读取注册表路径
            from src.generate.utils.config_loader import load_config as _load_cfg
            _cfg2 = _load_cfg()
            _dl2 = (_cfg2.get('DEMAND_LIST_CONFIG') or {}) if isinstance(_cfg2, dict) else {}
            md5_path_str = _dl2.get('md5_registry_path')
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
                # 历史形态兼容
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
                    # 注册表写入失败不影响主流程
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


