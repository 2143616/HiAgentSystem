#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库 OpenAPI 路由"""
import hashlib, logging, os, tempfile, time, uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.tools.embedding_tools import embed_texts
from src.tools.milvus_tools import (
    _new_client, collection_config, ensure_collection_by_type, upsert_entities_by_type,
)
from src.tools.retrieval_tools import _run_dense_search, _run_hybrid_search, _rerank_scores
from src.skills.general.file_parse.file_parser import parse_file
from src.skills.general.knowledge_base_build.kb_build import build_embeddings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/kb/openApi/testAsse")

file_status = {}  # fileId → {fileId, fileName, kbId, status, createTime}


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_id(filename, data):
    return hashlib.md5(f"{filename}|{len(data)}|{uuid.uuid4()}".encode()).hexdigest()


def _ok(result=None, message=None):
    return {"success": True, "code": 200, "message": message, "result": result, "e": None}


def _fail(code, message):
    return JSONResponse(status_code=code, content={
        "success": False, "code": code, "message": message, "result": None,
        "e": {"e": "BusinessException", "msg": message, "cause": None},
    })


def _save_asset(kb_id, kb_name, parent_id, tags, create_time):
    text = f"kbName: {kb_name}\nparentId: {parent_id or ''}\ntags: {', '.join(tags or [])}"
    vecs = embed_texts([text])
    upsert_entities_by_type("asset", [{
        "id": kb_id, "vector": vecs[0] if vecs else [0.0] * 1024,
        "text": text, "status": True,
        "meta_data": {"kbName": kb_name, "parentId": parent_id, "tags": tags or [],
                       "createTime": create_time},
    }])


def _get_asset(kb_id):
    client = _new_client()
    rows = client.query(
        collection_name="kb_asset", filter=f'id in ["{kb_id}"]',
        output_fields=["id", "meta_data"], limit=1,
    )
    if not rows:
        return None
    meta = rows[0].get("meta_data") or {}
    return {"kbId": rows[0]["id"], "kbName": meta.get("kbName", ""),
            "parentId": meta.get("parentId"), "tags": meta.get("tags", []),
            "createTime": meta.get("createTime", "")}


def _asset_exists(kb_id):
    return _get_asset(kb_id) is not None


def _ensure_kb_type(kb_id):
    if kb_id not in collection_config["types"]:
        collection_config["types"][kb_id] = {
            "collection_name": f"kb_{kb_id}",
            "field_list": collection_config["types"]["asset"]["field_list"],
            "dedup_by": "id",
        }
    ensure_collection_by_type(kb_id)


ensure_collection_by_type("asset")


@router.post("/createAssets")
async def create_assets(request: Request):
    try:
        body = await request.json()
        assets = body.get("assets")
        if not isinstance(assets, list) or len(assets) == 0:
            return _fail(400, "assets is required")

        # 必填字段校验（缺 kbId 或 kbName 视为请求参数错误，直接返回 400）
        for item in assets:
            kb_id = (item.get("kbId") or "").strip()
            kb_name = (item.get("kbName") or "").strip()
            if not kb_id:
                return _fail(400, "kbId is required")
            if not kb_name:
                return _fail(400, "kbName is required")

        success_list, fail_list = [], []
        for item in assets:
            kb_id = item["kbId"].strip()
            kb_name = item["kbName"].strip()
            parent_id = (item.get("parentId") or "").strip()
            if _asset_exists(kb_id):
                old = _get_asset(kb_id)
                success_list.append({**old, "status": "EXISTING"})
                continue
            if parent_id and not _asset_exists(parent_id):
                fail_list.append({"kbId": kb_id, "kbName": kb_name,
                                  "errorReason": f"Parent '{parent_id}' not found"})
                continue

            t = _now()
            _save_asset(kb_id, kb_name, parent_id or None, item.get("tags") or [], t)
            success_list.append({"kbId": kb_id, "kbName": kb_name,
                                 "parentId": parent_id or None, "status": "CREATED", "createTime": t})

        total = len(success_list) + len(fail_list)
        msg = f"本次提交创建{total}个资产，成功{len(success_list)}个，失败{len(fail_list)}个"
        return _ok({"successList": success_list, "failList": fail_list}, msg)
    except Exception as e:
        logger.exception("createAssets")
        return _fail(500, str(e))


@router.post("/uploadFiles")
async def upload_files(request: Request):
    try:
        form = await request.form()
        kb_id = str(form.get("kbId", "")).strip()
        if not kb_id:
            return _fail(400, "kbId is required")
        if not _asset_exists(kb_id):
            return _fail(400, f"kbId 不存在: {kb_id}")

        files = [(await f.read(), f.filename or k)
                 for k, f in form.items()
                 if k.startswith("file_") and not k.endswith("_config") and hasattr(f, "filename")]

        if not files:
            return _fail(400, "未提供文件")
        if len(files) > 20:
            return _fail(400, f"最多20个文件，当前{len(files)}个")

        result_files, fail_names = [], []
        for data, name in files:
            fid = _make_id(name, data)
            ext = os.path.splitext(name)[1].lstrip(".").lower() or "bin"
            try:
                tmp = tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False)
                tmp.write(data)
                tmp_path = tmp.name
                tmp.close()

                file_status[fid] = {"fileId": fid, "fileName": name,
                                    "kbId": kb_id, "status": 12, "createTime": _now()}
                try:
                    file_status[fid]["status"] = 15
                    _ensure_kb_type(kb_id)
                    records = parse_file(file_path=tmp_path)
                    build_embeddings(records=records, type_name=kb_id, status=False)
                    file_status[fid]["status"] = 22
                except Exception:
                    file_status[fid]["status"] = 18
                os.remove(tmp_path)

                result_files.append({"id": fid, "fullDisName": f"{fid}.{ext}",
                                     "fileSize": round(len(data) / 1048576, 2),
                                     "ext": ext, "status": "0"})
            except Exception:
                fail_names.append(name)

        fail_n = len(fail_names)
        msg = f"本次提交上传{len(files)}个文件，失败{fail_n}个文件"
        if fail_names:
            msg += "：" + ",".join(fail_names)
        return _ok({"message": msg, "files": result_files}, msg)
    except Exception as e:
        logger.exception("uploadFiles")
        return _fail(500, str(e))


@router.post("/status")
async def query_status(request: Request):
    try:
        body = await request.json()
        file_ids = body.get("fileIds")
        if not isinstance(file_ids, list) or len(file_ids) == 0:
            return _fail(400, "fileIds is required")

        items = [{"fileId": fid, "status": file_status[fid]["status"] if fid in file_status else -1,
                  "errorMsg": None if fid in file_status else "File not found"}
                 for fid in file_ids]
        return _ok({"files": items})
    except Exception as e:
        logger.exception("status")
        return _fail(500, str(e))


@router.post("/updateFileByFileId")
async def update_file(request: Request):
    try:
        form = await request.form()
        file_id = str(form.get("fileId", "")).strip()
        file = form.get("file")
        if not file_id:
            return _fail(400, "fileId is required")
        if not file or not hasattr(file, "filename") or not file.filename:
            return _fail(400, "未提供文件")

        s = file_status.get(file_id)
        if not s:
            return _fail(500, f"文件不在当前知识库中: {file_id}")

        data = await file.read()
        fname = file.filename
        ext = os.path.splitext(fname)[1].lstrip(".").lower() or "bin"

        tmp = tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False)
        tmp.write(data)
        tmp_path = tmp.name
        tmp.close()

        file_status[file_id]["status"] = 12
        try:
            _ensure_kb_type(s["kbId"])
            records = parse_file(file_path=tmp_path)
            build_embeddings(records=records, type_name=s["kbId"], status=False)
            file_status[file_id]["status"] = 22
            os.remove(tmp_path)
            return _ok(f"文件：{fname}，保存文件 成功，原因：")
        except Exception as e:
            file_status[file_id]["status"] = 18
            os.remove(tmp_path)
            return _ok(f"文件：{fname}，保存文件 失败，原因：{e}")
    except Exception as e:
        logger.exception("updateFile")
        return _fail(500, str(e))


@router.post("/search")
async def search(request: Request):
    try:
        body = await request.json()
        kb_ids = body.get("kbIds")
        prompt = (body.get("prompt") or "").strip()
        mode = body.get("mode", "dense")
        top_k = body.get("top_k", 5)
        distance = body.get("distance", 0.5)
        rerank = body.get("rerank", False)

        if not isinstance(kb_ids, list) or len(kb_ids) == 0:
            return _fail(400, "kbIds is required")
        if not prompt:
            return _fail(400, "prompt is required")

        vecs = embed_texts([prompt])
        if not vecs:
            return _ok([])
        query_vec = vecs[0]

        pool = []
        client = _new_client()
        for kid in kb_ids:
            coll = f"kb_{kid}"
            try:
                client.load_collection(collection_name=coll)
            except Exception:
                continue

            try:
                if mode in ("hybrid", "sparse"):
                    hits = _run_hybrid_search(client, coll, prompt, query_vec, top_k * 2)
                else:
                    hits = _run_dense_search(client, coll, query_vec, top_k * 2)
            except Exception:
                try:
                    hits = _run_dense_search(client, coll, query_vec, top_k * 2)
                except Exception:
                    continue

            for h in hits:
                ent = h.get("entity", {}) if isinstance(h, dict) else getattr(h, "entity", {})
                text = ent.get("text", "") if isinstance(ent, dict) else str(getattr(ent, "text", ""))
                fid = ent.get("id") if isinstance(ent, dict) else getattr(ent, "id", None)
                score = float(h.get("distance", 0)) if isinstance(h, dict) else float(getattr(h, "distance", 0))
                if score >= distance:
                    pool.append({"text": text, "score": score, "fileId": fid, "kbId": kid})

        if rerank and pool:
            try:
                scores = _rerank_scores(query=prompt, documents=[c["text"] for c in pool])
                for i, s in enumerate(scores):
                    pool[i]["score"] = float(s)
            except Exception:
                pass

        pool.sort(key=lambda x: x["score"], reverse=True)
        pool = pool[:top_k]

        items = [{"id": str(i + 1), "title": None, "content": c["text"],
                  "score": round(c["score"], 4), "fileId": c["fileId"],
                  "memorylist": f"kb_{c['kbId']}", "box": None,
                  "createdAt": None, "updatedAt": None}
                 for i, c in enumerate(pool)]

        return {"success": True, "code": 200, "message": None,
                "timestamp": int(time.time() * 1000), "result": items, "e": None}
    except Exception as e:
        logger.exception("search")
        return _fail(500, str(e))


@router.post("/deleteFiles")
async def delete_files(request: Request):
    try:
        body = await request.json()
        kb_id = (body.get("kbId") or "").strip()
        file_ids = body.get("kbfileIdList")

        if not kb_id:
            return _fail(400, "kbId is required")
        if not isinstance(file_ids, list) or len(file_ids) == 0:
            return _fail(500, "全部删除失败，请刷新文件列表重试")

        ok_ids, fail_n = [], 0
        for fid in file_ids:
            s = file_status.get(fid)
            if not s or s.get("kbId") != kb_id:
                fail_n += 1
                continue
            file_status.pop(fid, None)
            ok_ids.append(fid)

        if ok_ids:
            client = _new_client()
            coll = f"kb_{kb_id}"
            if client.has_collection(coll):
                ids_filter = ", ".join(f'"{fid}"' for fid in ok_ids)
                client.delete(collection_name=coll, filter=f"id in [{ids_filter}]")

        if fail_n == 0:
            return _ok("全部删除成功")
        return _ok(f"{fail_n}个文件删除失败，请刷新文件列表重试")
    except Exception as e:
        logger.exception("deleteFiles")
        return _fail(500, str(e))
