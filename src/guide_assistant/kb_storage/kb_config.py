from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Any

import yaml


def _config_path() -> Path:
    # 本文件位于: /workspace/src/guide_assistant/kb_storage/kb_config.py
    # 项目根目录为 parents[3] -> /workspace
    return Path(__file__).resolve().parents[3] / "config.yml"


def load_guide_assistant_config() -> Dict[str, Any]:
    """读取 config.yml 中 GUIDE_ASSISTANT 段；只要求 collection_name。"""
    cfg_file = _config_path()
    if not cfg_file.exists():
        raise FileNotFoundError(f"未找到配置文件: {cfg_file}")

    with open(cfg_file, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    if "GUIDE_ASSISTANT" not in data:
        raise KeyError("配置缺少 GUIDE_ASSISTANT 段")

    guide_cfg = data.get("GUIDE_ASSISTANT") or {}
    if not guide_cfg.get("collection_name"):
        raise KeyError("GUIDE_ASSISTANT.collection_name 未配置或为空")

    return {
        "collection_name": guide_cfg["collection_name"],
    }


