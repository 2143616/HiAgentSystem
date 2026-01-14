#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Step 1.1: 表格图片处理流水线
筛选表格图片，调用 MinerU 识别为 Markdown，并回填至 JSON。
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path
from typing import List, Dict, Tuple, Optional

import requests

from src.generate.utils.config_loader import load_config  # type: ignore
from src.prompts.demand_list_prompt import DEMAND_TABLE_IMAGE_CLASSIFIER_PROMPT


# ================= 工具函数 =================

def _read_mineru_config() -> str:
    """从 config.yml 读取 MinerU 配置"""
    cfg = load_config()
    mineru = cfg.get("MINERU_URL", {})
    if isinstance(mineru, str):
        return mineru
    url = str(mineru.get("url", "")).strip()
    if not url:
        raise RuntimeError("配置缺失: config.yml 中未找到 MINERU_URL.url")
    return url


def _read_llm_config() -> Tuple[str, str]:
    """从 config.yml 读取 LLM 配置"""
    cfg = load_config()
    llm = cfg.get("LLM", {}) if isinstance(cfg, dict) else {}
    url = str(llm.get("url", "")).strip().rstrip("/")
    model = str(llm.get("model_name", "")).strip()
    if not url or not model:
        raise RuntimeError("配置缺失: LLM.url 或 LLM.model_name 未设置")
    return url, model


def _to_data_url(image_path: Path) -> str:
    """图片转 Data URL"""
    suffix = image_path.suffix.lower().lstrip(".") or "png"
    if suffix == "jpg":
        suffix = "jpeg"
    try:
        data = image_path.read_bytes()
        b64 = base64.b64encode(data).decode("ascii")
        return f"data:image/{suffix};base64,{b64}"
    except Exception as e:
        print(f"DEBUG: [Step 1.1] 读取图片失败 {image_path}: {e}", flush=True)
        return ""


def _resolve_image_path(rec: dict, image_root: Path, doc_name_fallback: str = "") -> Path | None:
    """根据 JSON 记录查找图片路径（Word: {stem}_docx；PDF: {stem}_pdf）"""
    img_title = str(rec.get("img_title") or "").strip()
    # 优先使用记录里的 doc_name，如果没有则用 fallback
    doc_name = str(rec.get("demand_doc_name") or doc_name_fallback).strip()
    
    if not img_title:
        return None

    if doc_name:
        doc_path = Path(doc_name)
        stem = doc_path.stem
        ext = doc_path.suffix.lower()

        # Word: images/<stem>_docx/filename
        if ext in {".doc", ".docx"}:
            subdir = f"{stem}_docx"
        # PDF: images/<stem>_pdf/filename
        elif ext == ".pdf":
            subdir = f"{stem}_pdf"
        else:
            subdir = None

        if subdir:
            candidate = image_root / subdir / img_title
        if candidate.exists():
            return candidate

    # 策略2：直接在 image_root 下（如果 image_root 本身就是子目录）
    candidate = image_root / img_title
    if candidate.exists():
        return candidate
    
    return None


# ================= 核心类 =================

class TableClassifier:
    def __init__(self):
        self.url, self.model = _read_llm_config()
        self.prompt = DEMAND_TABLE_IMAGE_CLASSIFIER_PROMPT

    def check_batch(self, image_paths: List[Path], timeout: float = 60.0) -> List[bool]:
        if not image_paths:
            return []

        results: List[bool] = []
        for p in image_paths:
            data_url = _to_data_url(p)
            if not data_url:
                results.append(False)
                continue

            payload = {
                "model": self.model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": self.prompt},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    }
                ],
                "temperature": 0,
            }

            try:
                resp = requests.post(
                    f"{self.url}/chat/completions",
                    headers={"Content-Type": "application/json"},
                    data=json.dumps(payload),
                    timeout=timeout,
                )
                if resp.status_code >= 400:
                    print(
                        f"DEBUG: [Step 1.1] LLM HTTP {resp.status_code} response body: {resp.text}",
                        flush=True,
                    )
                resp.raise_for_status()
                data = resp.json()
                content = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip().upper()
                results.append(content.startswith("YE") or ("YES" in content and "NO" not in content))
            except Exception as e:
                print(f"DEBUG: [Step 1.1] LLM 判定失败: {e}", flush=True)
                results.append(False)

        return results


class TableExtractor:
    def __init__(self, api_url: str):
        self.api_url = api_url

    def extract(self, image_path: Path, timeout: float = 60.0) -> str | None:
        try:
            with open(image_path, "rb") as f:
                files = {"file": (image_path.name, f, "application/octet-stream")}
                resp = requests.post(self.api_url, files=files, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            md = data.get("md_content")
            if not md:
                return None
            return str(md)
        except Exception as e:
            print(f"DEBUG: [Step 1.1] MinerU 请求失败 {image_path.name}: {e}", flush=True)
            return None


# ================= 主入口 =================

def process_table_images_main(cfg) -> None:
    """
    Step 1.1 入口函数，供 offline_pipeline 调用。
    """
    json_path = Path(getattr(cfg, "OUT_JSON_FULL"))
    img_dir = Path(getattr(cfg, "IMG_OUT_DIR"))
    doc_name = str(getattr(cfg, "DEMAND_DOC_NAME", ""))

    if not json_path.exists():
        print(f"DEBUG: [Step 1.1] JSON 不存在，跳过: {json_path}", flush=True)
        return

    print(f"DEBUG: [Step 1.1] 开始处理表格图片: {json_path.name}", flush=True)
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"DEBUG: [Step 1.1] JSON 读取失败: {e}", flush=True)
        return

    # 筛选 type=image 记录
    image_recs = [r for r in data if r.get("type") == "image"]
    if not image_recs:
        print("DEBUG: [Step 1.1] 无图片记录，跳过。", flush=True)
        return

    # 1. 准备图片路径
    valid_imgs = [] # (index_in_data, path)
    for idx, rec in enumerate(data):
        if rec.get("type") != "image":
            continue
        path = _resolve_image_path(rec, img_dir, doc_name)
        if path:
            valid_imgs.append((idx, path))
    
    print(f"DEBUG: [Step 1.1] 待检测图片: {len(valid_imgs)} 张", flush=True)
    if not valid_imgs:
        return

    # 2. 批量筛选
    classifier = TableClassifier()
    table_imgs = [] # (index_in_data, path)
    
    batch_size = int(os.environ.get("TABLE_IMG_BATCH_SIZE", "4"))
    for i in range(0, len(valid_imgs), batch_size):
        batch = valid_imgs[i : i+batch_size]
        paths = [p for _, p in batch]
        results = classifier.check_batch(paths)
        
        for (data_idx, p), is_tbl in zip(batch, results):
            if is_tbl:
                print(f"DEBUG: [Step 1.1]   [+] 发现表格图: {p.name}", flush=True)
                table_imgs.append((data_idx, p))
        
        time.sleep(0.5)

    # 统计表格图数量
    print(f"DEBUG: [Step 1.1] 表格图统计: {len(table_imgs)}/{len(valid_imgs)} 张", flush=True)

    if not table_imgs:
        print("DEBUG: [Step 1.1] 未发现表格图片。", flush=True)
        return

    # 3. 提取与回填
    mineru_url = _read_mineru_config()
    extractor = TableExtractor(mineru_url)
    updated_count = 0
    
    print(f"DEBUG: [Step 1.1] 开始识别表格内容 (共 {len(table_imgs)} 张)...", flush=True)
    for data_idx, p in table_imgs:
        md = extractor.extract(p)
        if md:
            data[data_idx]["content"] = md
            # 将识别出的表格图片统一标记为 table，便于后续与 PDF/TSV 表格统一处理
            data[data_idx]["type"] = "table"
            updated_count += 1
        time.sleep(float(os.environ.get("TABLE_IMG_BATCH_SLEEP", "0.5")))

    if updated_count > 0:
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"DEBUG: [Step 1.1] 完成。已更新 {updated_count} 条表格记录。", flush=True)
    else:
        print("DEBUG: [Step 1.1] 完成。无内容更新。", flush=True)

if __name__ == "__main__":
    pass
