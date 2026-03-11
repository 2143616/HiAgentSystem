#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import time
import requests


API = "http://127.0.0.1:20000/test_agent/v1/vector_storage"


def post(payload: dict) -> tuple[int, dict]:
    try:
        resp = requests.post(API, json=payload, timeout=60)
        code = resp.status_code
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text}
        return code, body
    except Exception as e:
        return -1, {"error": str(e)}


def pretty(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False, indent=2)


def main():
    print("========== 开始测试 vector_storage ==========")

    test_id = "000104"
    print(f"test_id: {test_id}")
    
    # TYPE-1 通用知识
    p1 = {
        "type": 1,
        "status": True,
        "data_json": [{
            "knowledge_id": test_id,
            "knowledge_name": "票据业务培训教材.doc",
            "file_name": "/workspace/data/raw/documents/general_knowledge/industry/test.doc",
            "knowledge_type": "industry"
        }]
    }
    c1, r1 = post(p1)
    print(f"[TYPE-1] http_code={c1}\n{pretty(r1)}")
    time.sleep(0.5)

    # TYPE-2 需求文档
    p2 = {
        "type": 2,
        "data_json": [{
            "file_name": "/workspace/data/tmp_files/requirements/test.docx"
        }]
    }
    c2, r2 = post(p2)
    print(f"[TYPE-2] http_code={c2}\n{pretty(r2)}")
    time.sleep(0.5)

    # TYPE-3 测试点
    p3 = {
        "type": 3,
        "status": True,
        "data_json": [{
            "test_point_id": "TP-0001",
            "test_point_name": "登录成功校验",
            "demand_list_id": "DL-0001",
            "demand_list_name_path": "/登录/成功"
        }]
    }
    c3, r3 = post(p3)
    print(f"[TYPE-3] http_code={c3}\n{pretty(r3)}")
    time.sleep(0.5)

    # TYPE-4 测试用例
    p4 = {
        "type": 4,
        "status": True,
        "data_json": [{
            "test_case_id": "TC-0001",
            "test_case_name": "登录成功-用例",
            "test_point_id": "TP-0001",
            "test_point_name": "登录成功校验",
            "test_case_type": "正向",
            "case_step": "步骤1：输入正确账号密码；步骤2：点击登录；期望：进入首页"
        }]
    }
    c4, r4 = post(p4)
    print(f"[TYPE-4] http_code={c4}\n{pretty(r4)}")

    print("========== 全部测试结束 ==========")


if __name__ == "__main__":
    main()


