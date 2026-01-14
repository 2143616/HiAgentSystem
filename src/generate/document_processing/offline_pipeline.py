# offline_pipeline.py
from pathlib import Path
import traceback
import sys
import logging
import os
import time

# 两步等价于 data_preprocess.py：extract_funcPoint → chunk
from src.generate.document_processing.extract_funcPoint import extract_function_points as extract_offline_points
from src.generate.document_processing.extract_funcPoint_pdf import extract_function_points_pdf as extract_offline_points_pdf
from src.generate.document_processing.chunk import chunk_main
from src.generate.document_processing.process_table_images import process_table_images_main
from src.generate.document_processing.prototype import describe_prototypes
from src.generate.document_processing.normalize_tables import normalize_tables
from src.generate.utils.config_loader import get_demand_list_config


def run_offline_pipeline(docx_path: str, docx_name: str) -> None:
    """
    后台离线流水线：
    - Word: Step1 提取 -> Step1.1 表格图片处理 -> Step1.2 图片描述(原型图等) -> Step1.3 表格结构化 -> Step2 分块 -> Step3 入库(可配置)
    - PDF : Step1 提取 -> Step1.2 图片描述(如有) -> Step1.3 表格结构化 -> Step2 分块 -> Step3 入库(可配置)
    """
    t0 = time.perf_counter()
    print(f"需求文档预处理后台任务启动: {docx_name}", flush=True)
    
    ext = Path(docx_path).suffix.lower()
    if ext not in {".doc", ".docx", ".pdf"}:
        print(f"非 Word/PDF 文件，已跳过 -> {docx_name}", flush=True)
        return

    # 读取配置
    _cfg = get_demand_list_config()
    
    if not _cfg:
        raise RuntimeError("配置缺失: config.yml 中未找到 DEMAND_LIST_CONFIG")
    _required_keys = [
        "demand_url_prefix",
        "processed_full_info_dir",
        "images_dir",
        "tables_dir",
        "img_url_prefix",
        "table_url_prefix",
        "chunks_dir",
        "demand_list_response_dir",
    ]
    _missing = [k for k in _required_keys if not _cfg.get(k)]
    if _missing:
        raise RuntimeError(f"配置缺失: DEMAND_LIST_CONFIG 缺少 {', '.join(_missing)}")

    _demand_url_prefix = _cfg["demand_url_prefix"]
    _processed_full_info_dir = Path(_cfg["processed_full_info_dir"])
    _images_dir = Path(_cfg["images_dir"])
    _tables_dir = Path(_cfg["tables_dir"])
    _img_url_prefix = _cfg["img_url_prefix"]
    _table_url_prefix = _cfg["table_url_prefix"]
    _chunks_dir = Path(_cfg["chunks_dir"])
    _response_dir = Path(_cfg["demand_list_response_dir"])

    if ext == ".pdf":
        _resp_suffix = "pdf"
    else:
        _resp_suffix = "docx"

    class Cfg:
        DOCX_PATH = Path(docx_path)
        STEM = Path(docx_name).stem
        OUT_JSON_FULL = _processed_full_info_dir / f"demand_doc_info_{STEM}.json"
        IMG_OUT_DIR   = _images_dir
        TABLE_OUT_DIR = _tables_dir
        RESPONSE_JSON = _response_dir / f"demand_list_response_{STEM}_{_resp_suffix}.json"

        DEMAND_DOC_NAME  = docx_name
        DEMAND_URL       = f"{_demand_url_prefix}{docx_name}"
        IMG_URL_PREFIX   = _img_url_prefix
        TABLE_URL_PREFIX = _table_url_prefix

        CHUNKS_JSON   = _chunks_dir / f"demand_chunks_{STEM}.json"
        CHUNK_SIZE    = 200
        CHUNK_OVERLAP = 30
        # INGEST_AFTER_CHUNK = False
        INGEST_AFTER_CHUNK = True

    try:
        # Step 1: 提取
        print(f"Step 1: extract -> {docx_name}", flush=True)
        if ext == ".pdf":
            print("跳过 PDF Step1（前端已完成）", flush=True)
        else:
            try:
                extract_offline_points(Cfg)
            except Exception as e:
                print(f"执行 Word Step1 失败: {e}", flush=True)
                traceback.print_exc()
                return

        print(f"Step 1 done. -> {Cfg.OUT_JSON_FULL}", flush=True)

        if False and ext in {".doc", ".docx"}:
            try:
                print("Step 1.1: process_table_images ...", flush=True)
                process_table_images_main(Cfg)
            except Exception as e:
                print(f"执行 Step1.5 表格图片处理失败 (非阻断): {e}", flush=True)

        if False:
            try:
                print("Step 1.2: describe prototypes ...", flush=True)
                describe_prototypes(Cfg)
            except Exception as e:
                print(f"执行 Step1.2 图片描述失败 (非阻断): {e}", flush=True)

        if False:
            try:
                print("Step 1.3: normalize tables ...", flush=True)
                normalize_tables(Cfg)
            except Exception as e:
                print(f"执行 Step1.3 表格结构化失败 (非阻断): {e}", flush=True)

        # Step 2: 分块
        try:
            print("Step 2: chunk ...", flush=True)
            chunk_main(Cfg)
        except Exception as e:
            print(f"执行 Step2 分块失败: {e}", flush=True)
            traceback.print_exc()
            return
        
        print("data_preprocess pipeline done.", flush=True)

        # Step 3: 入库 (配置控制)
        if not getattr(Cfg, "INGEST_AFTER_CHUNK", False):
            print("已跳过入库 (INGEST_AFTER_CHUNK=False)", flush=True)
            elapsed = time.perf_counter() - t0
            print(f"offline pipeline elapsed: {elapsed:.2f}s", flush=True)
            return
        
        try:
            from src.rag_service.rag_langchain import get_rag_core_instance
            rag = get_rag_core_instance()

            if not getattr(rag, "_initialized", False):
                try:
                    rag.initialize(force_rebuild=False)
                except Exception as e:
                    print(f"init RAGCoreService failed: {e}", flush=True)
                    traceback.print_exc()
                    print("ingest skipped: RAGCoreService not ready", flush=True)
                    return

            docs = rag._load_demand_chunks_documents(str(Cfg.CHUNKS_JSON))
            if docs:
                rag._insert_with_milvus80(docs)
                print(f"ingest done: {len(docs)} docs -> {str(Cfg.CHUNKS_JSON)}", flush=True)
            else:
                print(f"ingest skipped: no docs from {str(Cfg.CHUNKS_JSON)}", flush=True)
        except Exception as e:
            print(f"ingest failed: {e}", flush=True)
            traceback.print_exc()
        
        # 正常完成（含入库）时输出总耗时
        elapsed = time.perf_counter() - t0
        print(f"offline pipeline elapsed: {elapsed:.2f}s", flush=True)
            
    except Exception as e:
        print(f"pipeline failed: {e}", flush=True)
        traceback.print_exc()
