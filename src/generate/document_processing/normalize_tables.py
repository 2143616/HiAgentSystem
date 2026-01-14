from pathlib import Path
from typing import Any, List
import json

from src.generate.document_processing.table_to_cells import record_to_cells
from src.generate.document_processing.cells_parser import llm_parse_cells


def _struct_to_lines(struct: Any) -> List[str]:
    """
    将 LLM 返回的结构化结果转成多行 JSON 文本：
      - dict -> 一行
      - list[dict/...] -> 多行
      - 其它类型 -> 包一层再转 JSON
    """
    if struct is None:
        return []

    if isinstance(struct, dict):
        return [json.dumps(struct, ensure_ascii=False)]

    if isinstance(struct, list):
        lines: List[str] = []
        for item in struct:
            # 对于 dict / list / 标量，统一转成一行 JSON
            lines.append(json.dumps(item, ensure_ascii=False))
        return lines

    # 标量兜底
    return [json.dumps(struct, ensure_ascii=False)]


def normalize_tables(cfg: Any) -> None:
    """Step 1.3: 表格结构化，将表格记录的 content 重写为多行 JSON（一行一条记录）"""
    path = getattr(cfg, "OUT_JSON_FULL", None)
    if not path:
        return

    if isinstance(path, str):
        path = Path(path)

    if not path.exists():
        print(f"[Step1.2] OUT_JSON_FULL 不存在，跳过: {path}", flush=True)
        return

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[Step1.2] 读取/解析 JSON 失败: {e}", flush=True)
        return

    if not isinstance(data, list):
        print(f"[Step1.2] JSON 顶层不是数组，跳过: {path}", flush=True)
        return

    changed = False

    for rec in data:
        t = (str(rec.get("type") or "")).lower()
        # 仅处理明确标记为 table 的记录：
        # - PDF/Word 直接解析出的表格
        # - Step1.1 中由表格图片识别并重置 type=image -> table 的记录
        if t != "table":
            continue

        orig_content = (rec.get("content") or "").strip()
        if not orig_content:
            continue

        cells = record_to_cells(rec)
        if not cells:
            continue

        try:
            struct = llm_parse_cells(cells)
            lines = _struct_to_lines(struct)
            if not lines:
                continue
            # 一行一个 JSON，对应一条记录
            rec["content"] = "\n".join(lines)
            changed = True
        except Exception as e:
            print(f"[Step1.2] 表格结构化失败 data_id={rec.get('data_id')}: {e}", flush=True)

    if changed:
        try:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[Step1.2] 已更新表格内容: {path}", flush=True)
        except Exception as e:
            print(f"[Step1.2] 写回 JSON 失败: {e}", flush=True)
