# coding: utf-8
import os
import sys
import hashlib
from pathlib import Path


CHUNK_SIZE = 8 * 1024 * 1024  # 8MB 分块，兼顾大文件性能与内存占用


def compute_md5(file_path: Path) -> str:
    """
    以流式方式计算文件的 MD5 指纹，适用于大文件。
    """
    md5 = hashlib.md5()
    with open(file_path, 'rb') as f:
        while True:
            chunk = f.read(CHUNK_SIZE)
            if not chunk:
                break
            md5.update(chunk)
    return md5.hexdigest()


def normalize_path(p: str) -> Path:
    p = p.strip().strip('"').strip("'")
    return Path(p).expanduser().resolve()


def prompt_file(idx: int) -> Path:
    while True:
        raw = input(f"请输入第{idx}个文件路径：").strip()
        if not raw:
            print("路径不能为空，请重试。")
            continue
        path = normalize_path(raw)
        if not path.exists():
            print(f"文件不存在：{path}")
            continue
        if not path.is_file():
            print(f"不是普通文件：{path}")
            continue
        try:
            # 简单可读性检查（权限/可打开性）
            with open(path, 'rb'):
                pass
        except Exception as e:
            print(f"无法读取文件：{path}（{e}）")
            continue
        return path


def main():
    # 支持命令行：python test_MD5.py <file1> <file2>
    if len(sys.argv) >= 3:
        p1 = normalize_path(sys.argv[1])
        p2 = normalize_path(sys.argv[2])
        if not p1.exists() or not p1.is_file():
            print(f"无效文件：{p1}")
            return 1
        if not p2.exists() or not p2.is_file():
            print(f"无效文件：{p2}")
            return 1
    else:
        print("将通过交互方式输入两个文件路径。也可使用：python test_MD5.py <file1> <file2>")
        p1 = prompt_file(1)
        p2 = prompt_file(2)

    try:
        size1 = os.path.getsize(p1)
        size2 = os.path.getsize(p2)
        md5_1 = compute_md5(p1)
        md5_2 = compute_md5(p2)
    except Exception as e:
        print(f"计算失败：{e}")
        return 2

    print("==== 结果 ====")
    print(f"文件1：{p1}")
    print(f"大小 ：{size1} bytes")
    print(f"MD5 ：{md5_1}")
    print("")
    print(f"文件2：{p2}")
    print(f"大小 ：{size2} bytes")
    print(f"MD5 ：{md5_2}")
    print("")

    same = (md5_1 == md5_2)
    print(f"是否重复（内容一致）：{'是' if same else '否'}")
    return 0 if same else 0


if __name__ == "__main__":
    sys.exit(main())


