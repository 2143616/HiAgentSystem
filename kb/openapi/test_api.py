#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
知识库 OpenAPI 连通性测试
覆盖 /kb/openApi/testAsse 的 6 个接口：正常 + 参数错误 + 业务异常
"""
import json, logging, os, sys, tempfile, time, warnings
import openpyxl
import requests

## ==== 本地测试 (TestClient) ====
# from fastapi.testclient import TestClient

# ── 静音第三方噪音 ───────────────────────────────────────────────────
warnings.filterwarnings("ignore")
os.environ["TQDM_DISABLE"] = "1"
for name in ["src.tools.milvus_tools", "src.skills", "src.tools.embedding_tools",
             "httpx", "openpyxl", "pymilvus", "src.services", "asyncio"]:
    logging.getLogger(name).setLevel(logging.WARNING)

# ── 路径（本地测试用）────────────────────────────────────────────────
# CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
# ROOT_DIR = os.path.dirname(os.path.dirname(CURRENT_DIR))
# SRC_DIR = os.path.join(ROOT_DIR, "src")
# sys.path.insert(0, ROOT_DIR)
# sys.path.insert(0, SRC_DIR)
# from web.app import app

# ── 常量 ────────────────────────────────────────────────────────────
## ==== 远程测试配置 ====
BASE_URL = "http://82.204.54.146:9088"
PREFIX = "/kb/openApi/testAsse"
KB_ID = f"test_kb_{int(time.time() * 1000)}"
FILE_ID = "126"
FAKE_KB_ID = "fake_kb_not_exist"
FAKE_FILE_ID = "fake_file_not_exist"
## ==== 本地测试 (TestClient) ====
# client = TestClient(app)

# ── 状态码字典 ──────────────────────────────────────────────────────
STATUS_INFO = {
    0: "待处理", 1: "上传失败", 3: "待转换", 6: "转换中", 9: "转换失败",
    12: "待解析", 15: "解析中", 18: "解析失败", 22: "处理成功", -1: "不存在",
}


# ── 复用函数 ────────────────────────────────────────────────────────
def _url(path):
    """拼接完整 URL"""
    return f"{BASE_URL}{PREFIX}{path}"

#封装post请求
def _post(path, body):
    ## ==== 远程测试 ====
    return requests.post(_url(path), json=body, timeout=30)
    ## ==== 本地测试 ====
    # return client.post(f"{PREFIX}{path}", json=body)

# 封装文件上传请求
def _upload(path, file_path, file_key, file_name, extra_data, config=None):
    """上传文件，自动注入 parseConfigSnapshot 必填字段 really_file_name / file_size"""
    file_size = os.path.getsize(file_path)
    cfg = {"really_file_name": file_name, "file_size": file_size}
    if config:
        cfg.update(config)
    data = dict(extra_data)  # 不修改调用方字典
    data[f"{file_key}_config"] = json.dumps(cfg)
    with open(file_path, "rb") as f:
        files = {file_key: (file_name, f, "application/octet-stream")}
        ## ==== 远程测试 ====
        return requests.post(_url(path), files=files, data=data, timeout=30)
        ## ==== 本地测试 ====
        # return client.post(f"{PREFIX}{path}", files=files, data=data)

# 封装生成xlsx请求，返回临时文件的磁盘路径
def _xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    tmp = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    wb.save(tmp.name)
    tmp.close()
    return tmp.name

# 封装删除临时文件请求
def _clean(path):
    if path and os.path.exists(path):
        os.remove(path)

# 检查成功响应
def _ok(r):
    """断言 success=true + code=200"""
    data = r.json()
    assert data["success"] is True, f"code={data.get('code')}, message={data.get('message', '')}"
    assert data["code"] == 200, f"code={data.get('code')}, message={data.get('message', '')}"
    return data

# 检查失败响应
def _fail(r, code):
    """断言 success=false + 指定 code"""
    # code 对应响应体中的 code 字段：400/500
    data = r.json()
    assert data["success"] is False, f"code={data.get('code')}, message={data.get('message', '')}"
    assert data["code"] == code, f"期望 code={code}, 实际 code={data.get('code')}, message={data.get('message', '')}"
    return data


# ── 输出辅助 ────────────────────────────────────────────────────────

SEP = "─" * 52
BOX_W = 48


def _title(n, name):
    print(f"\n┌{SEP}┐")
    print(f"{n}. {name:<{BOX_W - 3}}")
    print(f"└{SEP}┘")

# 打印带 ✓ 的提示信息
def _pass(msg, detail=""):
    extra = f"  → {detail}" if detail else ""
    print(f"  ✓ {msg}{extra}")

# 打印不带 ✓ 的提示信息
def _info(msg):
    print(f"  • {msg}")


# ══════════════════════════════════════════════════════════════════════
# 1. 批量创建资产库
# ══════════════════════════════════════════════════════════════════════
def test_create_assets():
    _title(1, "createAssets — 批量创建资产库")
    url = "/createAssets"

    _pass("创建单个资产库")
    _ok(_post(url, {"assets": [{"kbId": KB_ID, "kbName": "测试知识库", "tags": ["test"]}]}))

    _pass("批量创建 3 个")
    _ok(_post(url, {"assets": [
        {"kbId": f"{KB_ID}_b{i}", "kbName": f"批量库{i}", "tags": ["batch"]}
        for i in range(3)
    ]}))

    _pass("幂等：重复 kbId 不报错")
    _ok(_post(url, {"assets": [{"kbId": KB_ID, "kbName": "重复"}]}))

    for label, body in [
        ("缺 assets", {}),
        ("空 assets", {"assets": []}),
        ("缺 kbId", {"assets": [{"kbName": "x"}]}),
        ("缺 kbName", {"assets": [{"kbId": "x"}]}),
    ]:
        _pass(f"400 — {label}")
        _fail(_post(url, body), 400)

    _pass("部分失败 — 不存在的 parentId")
    data = _ok(_post(url, {"assets": [
        {"kbId": f"{KB_ID}_p", "kbName": "坏父节点", "parentId": "no_such_parent"}
    ]}))
    assert len(data["result"]["failList"]) >= 1

# ══════════════════════════════════════════════════════════════════════
# 2. 上传文件
# ══════════════════════════════════════════════════════════════════════
def test_upload_files():
    global FILE_ID
    _title(2, "uploadFiles — 上传文件")

    # 成功响应
    xlsx = _xlsx([["名称", "描述"], ["登录", "用户登录"], ["注册", "用户注册"]])
    r = _upload("/uploadFiles", xlsx, "file_0", f"test_{KB_ID}.xlsx",
                {"kbId": KB_ID, "needDowload": True})
    _clean(xlsx)
    data = _ok(r)
    FILE_ID = data["result"]["files"][0]["id"]
    _pass(f"上传成功 → fileId")
    _info(f"{FILE_ID}")
    #部分失败：缺kbId-400
    xlsx = _xlsx([["A"]])
    r = _upload("/uploadFiles", xlsx, "file_0", "x.xlsx", {"needDowload": True})
    _clean(xlsx)
    _fail(r, 400)
    _pass("400 — 缺 kbId")

    # 部分失败：无文件-400
    ## ==== 远程测试 ====
    _fail(requests.post(_url("/uploadFiles"), data={"kbId": KB_ID, "needDowload": True}, timeout=30), 400)
    ## ==== 本地测试 ====
    # _fail(client.post(f"{PREFIX}/uploadFiles", data={"kbId": KB_ID, "needDowload": True}), 400)
    _pass("400 — 无文件")

    # 异常：不存在的kbId-400
    xlsx = _xlsx([["B"]])
    r = _upload("/uploadFiles", xlsx, "file_0", "x.xlsx",
                {"kbId": FAKE_KB_ID, "needDowload": True})
    _clean(xlsx)
    assert r.status_code in (400, 500)
    _pass(f"异常 — 不存在的 kbId → {r.status_code}")


# ══════════════════════════════════════════════════════════════════════
# 3. 查询文件状态
# ══════════════════════════════════════════════════════════════════════
def test_status():
    _title(3, "status — 查询文件状态")
    # 查询已有文件
    if FILE_ID:
        data = _ok(_post("/status", {"fileIds": [FILE_ID]}))
        st = data["result"]["files"][0].get("status")
        _pass(f"查询已有文件 → 状态码 {st}（{STATUS_INFO.get(st, '未知')}）")
    # 查询不存在的文件
    data = _ok(_post("/status", {"fileIds": [FAKE_FILE_ID]}))
    st = data["result"]["files"][0].get("status") if data["result"]["files"] else -1
    assert st == -1
    _pass(f"查询不存在的 fileId → status=-1")
    # 查询缺和空fileIds
    for label, body in [("缺 fileIds", {}), ("空 fileIds", {"fileIds": []})]:
        _fail(_post("/status", body), 400)
        _pass(f"400 — {label}")

# ══════════════════════════════════════════════════════════════════════
# 4. 替换更新文件
# ══════════════════════════════════════════════════════════════════════
def test_update_file():
    _title(4, "updateFileByFileId — 替换更新文件")

    if not FILE_ID:
        _info("跳过（无 FILE_ID）")
        return
    # 替换成功
    xlsx = _xlsx([["新数据"], ["更新内容"]])
    r = _upload("/updateFileByFileId", xlsx, "file", f"upd_{KB_ID}.xlsx", {"fileId": FILE_ID})
    _clean(xlsx)
    data = _ok(r)
    _pass(f"替换成功 → {data.get('result', '')[:40]}...")
    # 缺fileId-400
    xlsx = _xlsx([["X"]])
    r = _upload("/updateFileByFileId", xlsx, "file", "x.xlsx", {})
    _clean(xlsx)
    _fail(r, 400)
    _pass("400 — 缺 fileId")
    # 无文件-400
    ## ==== 远程测试 ====
    _fail(requests.post(_url("/updateFileByFileId"), data={"fileId": FILE_ID}, timeout=30), 400)
    ## ==== 本地测试 ====
    # _fail(client.post(f"{PREFIX}/updateFileByFileId", data={"fileId": FILE_ID}), 400)
    _pass("400 — 无文件")
    # 异常，不存在fileId
    xlsx = _xlsx([["Y"]])
    r = _upload("/updateFileByFileId", xlsx, "file", "x.xlsx", {"fileId": FAKE_FILE_ID})
    _clean(xlsx)
    assert r.status_code in (400, 500)
    _pass(f"异常 — 不存在的 fileId → {r.status_code}")


# ══════════════════════════════════════════════════════════════════════
# 5. 向量检索
# ══════════════════════════════════════════════════════════════════════
def test_search():
    _title(5, "search — 向量检索")
    # 成功响应
    base = {"kbIds": [KB_ID], "prompt": "登录功能", "top_k": 2, "distance": 0.0, "rerank": False}
    for mode in ["dense", "sparse", "hybrid"]:
        body = {**base, "mode": mode}
        if mode == "hybrid":
            body["dense_weight"] = 0.7
        data = _ok(_post("/search", body))
        _pass(f"{mode:7s} → {len(data.get('result', []))} 条结果")
    # 部分失败
    for label, body in [
        ("缺 kbIds", {"prompt": "x"}),
        ("缺 prompt", {"kbIds": [KB_ID]}),
        ("空 kbIds", {"kbIds": [], "prompt": "x"}),
    ]:
        _fail(_post("/search", body), 400)
        _pass(f"400 — {label}")


# ══════════════════════════════════════════════════════════════════════
# 6. 批量删除文件
# ══════════════════════════════════════════════════════════════════════
def test_delete_files():
    _title(6, "deleteFiles — 批量删除文件")

    if not FILE_ID:
        _info("跳过（无 FILE_ID）")
        return
    # 成功响应
    data = _ok(_post("/deleteFiles", {"kbId": KB_ID, "kbfileIdList": [FILE_ID]}))
    _pass(f"删除 → {data.get('result')}")
    #验证删除
    data = _ok(_post("/status", {"fileIds": [FILE_ID]}))
    st = data["result"]["files"][0].get("status") if data["result"]["files"] else -1
    assert st != 22
    _pass(f"验证删除 → status={st} (≠22)")
    # 空kbfileIdList
    _fail(_post("/deleteFiles", {"kbId": KB_ID, "kbfileIdList": []}), 500)
    _pass("500 — 空 kbfileIdList")
    # 缺失kbId
    _fail(_post("/deleteFiles", {"kbfileIdList": [FILE_ID]}), 400)
    _pass("400 — 缺 kbId")
    # 部分失败 — 不存在的 fileId
    data = _ok(_post("/deleteFiles", {"kbId": KB_ID, "kbfileIdList": [FAKE_FILE_ID]}))
    assert "失败" in str(data.get("result", ""))
    _pass(f"部分失败 — 不存在的 fileId → {data.get('result')}")
    # 重复删除
    data = _ok(_post("/deleteFiles", {"kbId": KB_ID, "kbfileIdList": [FILE_ID]}))
    _pass(f"重复删除 → {data.get('result')}")


# ══════════════════════════════════════════════════════════════════════
# 7. 文件下载测试
# ══════════════════════════════════════════════════════════════════════
def test_download():
    _title(7, "文件下载 — GET /asset/download?assetId=126")
    r = requests.get(f"{BASE_URL}/asset/download?assetId=126", timeout=30)
    assert r.status_code == 200, f"HTTP {r.status_code}"
    _pass(f"下载成功 → {len(r.content)} 字节")
    _info(f"Content-Type: {r.headers.get('Content-Type', 'unknown')}")


# ══════════════════════════════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("╔" + "═" * BOX_W + "╗")
    print("║" + "  知识库 OpenAPI 远程连通性测试".center(BOX_W))
    print("║" + f"  目标: {BASE_URL}".center(BOX_W))
    print("╚" + "═" * BOX_W + "╝")

    tests = [
        test_create_assets,
        test_upload_files,
        test_status,
        test_update_file,
        test_search,
        test_delete_files,
        test_download,
    ]

    passed = failed = 0
    for fn in tests:
        try:
            fn()
            passed += 1
        except AssertionError as e:
            failed += 1
            print(f"\n  ✗ 断言失败: {e}")
        except requests.exceptions.ConnectionError as e:
            failed += 1
            print(f"\n  ✗ 连接失败: {e}")
        except requests.exceptions.Timeout as e:
            failed += 1
            print(f"\n  ✗ 请求超时: {e}")
        except Exception as e:
            failed += 1
            print(f"\n  ✗ {type(e).__name__}: {e}")

    print(f"\n{'═' * BOX_W}")
    bar = "█" * passed + ("░" * failed)
    print(f"  结果: {bar}  {passed}/{passed + failed} 通过")
    print(f"{'═' * BOX_W}\n")
