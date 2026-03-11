#!/usr/bin/env python3
"""
HTTP 版 PaddleX 通用 OCR 产线调用脚本（兼容原 gRPC 功能）
默认地址: http://localhost:8000/v2/models/ocr/infer
"""
import argparse
import base64
import json
import sys
import time
from pathlib import Path

import requests


# ---------- 工具 ----------
def prepare_input_file(file_path: str) -> str:   
    return base64.b64encode(Path(file_path).read_bytes()).decode().replace("\n", "")

def http_triton_request(url: str, file_data: str, file_type: int = 1) -> dict:
    """构造 Triton HTTP v2 请求并返回业务 JSON"""
    inner = json.dumps({"file": file_data, "fileType": file_type}, separators=(",", ":"))
    body = {
        "inputs": [{
            "name": "input",
            "shape": [1, 1],
            "datatype": "BYTES",
            "data": [inner]
        }],
        "outputs": [{"name": "output"}]
    }

    rsp = requests.post(url, headers={"Content-Type": "application/json"},
                        data=json.dumps(body), timeout=30)
    rsp.raise_for_status()

    # 取出真正的业务结果
    outer = rsp.json()
    return json.loads(outer["outputs"][0]["data"][0])


# ---------- 主流程 ----------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=str, default="./tmp/20250417.png")
    parser.add_argument("--file-type", type=int, choices=[0, 1], default=1)
    parser.add_argument("--url", type=str, default="http://192.168.0.78:20210/v2/models/ocr/infer")
    args = parser.parse_args()

    file_data = prepare_input_file(args.file)
    print('[DEBUG] file size B64:', len(file_data))

    start = time.time()
    output = http_triton_request(args.url, file_data, args.file_type)
    infer_time = time.time() - start

    if output["errorCode"] != 0:
        print(f"Error code: {output['errorCode']}", file=sys.stderr)
        print(f"Error message: {output.get('errorMsg', '')}", file=sys.stderr)
        sys.exit(1)

    res = output["result"]["ocrResults"][0]
    print(f"Infer time: {infer_time:.2f} s")
    rec_polys = res["prunedResult"]["rec_polys"]
    rec_texts = res["prunedResult"]["rec_texts"]
    print(len(rec_texts))
    print(len(rec_polys))

    for idx in range(len(rec_polys)):
        bbox = rec_polys[idx]
        bbox_xyxy = [bbox[0][0], bbox[0][1], bbox[2][0], bbox[2][1]]
        txt = rec_texts[idx]
        print(f"{bbox_xyxy} {txt}")


if __name__ == "__main__":
    main()


















