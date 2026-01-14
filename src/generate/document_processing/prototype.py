from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from src.generate.utils.config_loader import load_config  # type: ignore
from src.generate.document_processing.process_table_images import _resolve_image_path


def _read_image_describe_url() -> str:
    """
    从 config.yml 读取图片描述服务地址（IMAGE_DESCRIBE_URL.url）
    """
    cfg = load_config()
    sec = cfg.get("IMAGE_DESCRIBE_URL", {}) if isinstance(cfg, dict) else {}
    if isinstance(sec, str):
        url = sec
    else:
        url = str(sec.get("url", "")).strip()
    if not url:
        raise RuntimeError("配置缺失: IMAGE_DESCRIBE_URL.url 未设置")
    return url.rstrip("/")


def _call_image_describe(api_url: str, image_path: Path, timeout: float = 60.0) -> Optional[str]:
    """
    调用 /test_agent/image_describe/file 获取图片描述。
    返回 description 字符串，失败时返回 None。
    """
    try:
        with image_path.open("rb") as f:
            files = {"file": (image_path.name, f, "application/octet-stream")}
            resp = requests.post(api_url, files=files, timeout=timeout)
        resp.raise_for_status()
        data: Dict[str, Any] = resp.json()
    except Exception as e:
        print(f"DEBUG: [Step 1.2] 调用 image_describe 失败 {image_path.name}: {e}", flush=True)
        return None

    try:
        if not isinstance(data, dict):
            return None
        if str(data.get("code")) != "000000":
            return None
        payload = data.get("data") or {}
        if not isinstance(payload, dict):
            return None
        desc = payload.get("description")
        if not isinstance(desc, str):
            return None
        return desc.strip()
    except Exception:
        return None


def describe_prototypes(cfg: Any) -> None:
    """
    Step 1.2: 原型图/非表格图片描述

    - 输入：cfg.OUT_JSON_FULL 指向的 full_info JSON
    - 处理对象：type == "image" 的记录（表格图在 Step 1.1 已改为 type="table"）
    - 行为：根据 img_title / DEMAND_DOC_NAME 在 IMG_OUT_DIR 中定位图片，
            调用 image_describe 服务获取 description，写回到 rec["content"]。
            若 content 原本不为空，则默认跳过，避免覆盖已有信息。
    """
    json_path = getattr(cfg, "OUT_JSON_FULL", None)
    img_root = getattr(cfg, "IMG_OUT_DIR", None)
    doc_name = getattr(cfg, "DEMAND_DOC_NAME", "")
    doc_path = getattr(cfg, "DOCX_PATH", None)

    if not json_path or not img_root or not doc_path:
        return

    if isinstance(json_path, str):
        json_path = Path(json_path)
    if isinstance(img_root, str):
        img_root = Path(img_root)

    if not json_path.exists():
        print(f"[Step1.2] OUT_JSON_FULL 不存在，跳过: {json_path}", flush=True)
        return

    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[Step1.2] 读取/解析 JSON 失败: {e}", flush=True)
        return

    if not isinstance(data, list):
        print(f"[Step1.2] JSON 顶层不是数组，跳过: {json_path}", flush=True)
        return

    # 计算进度条总长度：按图片目录中文件数统计
    img_root = Path(img_root)
    doc_path = Path(doc_path)
    stem = doc_path.stem
    ext = doc_path.suffix.lower()
    if ext in {".doc", ".docx"}:
        img_dir = img_root / f"{stem}_docx"
    elif ext == ".pdf":
        img_dir = img_root / f"{stem}_pdf"
    else:
        img_dir = img_root

    total_imgs = 0
    if img_dir.exists() and img_dir.is_dir():
        total_imgs = sum(1 for p in img_dir.iterdir() if p.is_file())

    try:
        api_url = _read_image_describe_url()
    except Exception as e:
        print(f"[Step1.2] 读取图片描述服务配置失败，跳过: {e}", flush=True)
        return

    changed = False
    done = 0
    success = 0

    for rec in data:
        t = str(rec.get("type") or "").lower()
        if t != "image":
            continue
        raw_content = (rec.get("content") or "").strip()
        if raw_content == "空文本":
            rec["content"] = ""
            raw_content = ""
            changed = True
        if raw_content:
            continue

        img_path = _resolve_image_path(rec, img_root, str(doc_name))
        if not img_path or not img_path.exists():
            continue

        if total_imgs > 0:
            done = min(done + 1, total_imgs)
            bar = "#" * done + "-" * max(total_imgs - done, 0)
            print(f"[Step1.2] 图片描述进度: [{bar}] {done}/{total_imgs}", flush=True)

        desc = _call_image_describe(api_url, img_path)
        if not desc:
            continue

        rec["content"] = desc
        changed = True
        success += 1

    # 兜底清理：若仍有 content 精确等于 "空文本" 的记录，一并置空，避免后续分块
    for rec in data:
        if (rec.get("content") or "").strip() == "空文本":
            rec["content"] = ""
            changed = True

    if changed:
        try:
            json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[Step1.2] 已补充图片描述: {json_path} (成功 {success} 张)", flush=True)
        except Exception as e:
            print(f"[Step1.2] 写回 JSON 失败: {e}", flush=True)


