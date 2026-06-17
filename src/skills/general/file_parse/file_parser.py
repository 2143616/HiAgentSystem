#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from src.tools.file_parse_tools import parse_xlsx_file


def parse_file(file_path: str):
    if file_path.lower().endswith(".xlsx"):
        return parse_xlsx_file(file_path=file_path)
    raise ValueError(f"unsupported file type: {file_path}")
