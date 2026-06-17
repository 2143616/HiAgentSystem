#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
DEFAULT_FILE_PATH = os.path.join(
    ROOT_DIR, "files", "xlsx", "test.xlsx"
)
sys.path.insert(0, ROOT_DIR)

from src.skills.general.file_parse.file_parser import parse_file
from src.tools.embedding_tools import embed_texts


def _record_to_text(record: dict) -> str:
    data = record["data"]
    return "\n".join([f"{k}: {v}" for k, v in data.items()])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file-path", default=DEFAULT_FILE_PATH)
    args = parser.parse_args()

    records = parse_file(file_path=args.file_path)
    print(f"record_count={len(records)}")
    if not records:
        return
    text = _record_to_text(records[0])
    vectors = embed_texts(texts=[text])
    dim = len(vectors[0]) if vectors else 0
    print(f"vector_count={len(vectors)}, dim={dim}")
    print("vectors",vectors)


if __name__ == "__main__":
    main()
