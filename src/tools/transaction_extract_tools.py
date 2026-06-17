#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from typing import Any

from langchain_core.tools import tool


def extract_transactions(records: list[dict[str, Any]]) -> list[str]:
    return [
        f"测试点名称：{str(record['data']['测试点名称']).strip()} | 测试点目录 {str(record['data']['测试点目录']).strip()}"
        for record in records
    ]


@tool("extract_transactions")
def extract_transactions_tool(records: list[dict[str, Any]]) -> list[str]:
    """Extract transaction lines from parsed records."""
    return extract_transactions(records=records)
