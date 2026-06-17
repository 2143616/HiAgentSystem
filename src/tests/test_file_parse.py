#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse
import json
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
DEFAULT_FILE_PATH = os.path.join(
    ROOT_DIR, "files", "xlsx", "defect_recommendation", "ZY-001_项目-测试点部分导出.xlsx"
)
sys.path.insert(0, ROOT_DIR)

from src.skills.general.file_parse.file_parser import parse_file


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--file-path",
        default=DEFAULT_FILE_PATH,
    )
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()

    records = parse_file(file_path=args.file_path)
    print(f"record_count={len(records)}")
    for item in records[: args.limit]:
        print(json.dumps(item, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
