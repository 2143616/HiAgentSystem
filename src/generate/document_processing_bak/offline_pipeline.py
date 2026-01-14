# offline_pipeline.py
from pathlib import Path
import traceback

# 两步等价于 data_preprocess.py：extract_funcPoint → chunk
from .extract_funcPoint import extract_function_points as extract_offline_points
from .extract_funcPoint_pdf import extract_function_points_pdf as extract_offline_points_pdf
from .chunk import chunk_main

def run_offline_pipeline(docx_path: str, docx_name: str) -> None:
    """
    后台离线流水线：
      Step1: 解析 Word/PDF → 生成含 content 的 JSON + 资源落地
      Step2: 基于 content 分块 → 生成 chunks.json
    需要：extract_funcPoint.py 与 chunk.py 已按 cfg 接口实现
    """
    import sys
    print("需求文档预处理后台任务启动", file=sys.stderr)
    ext = Path(docx_path).suffix.lower()
    if ext not in {".doc", ".docx", ".pdf"}:
        print(f"[offline] 非 Word/PDF 文件，已跳过 -> {docx_name}", file=sys.stderr)
        return

    # 统一从配置读取各路径
    from src.generate.utils.config_loader import load_config as _load_cfg
    _cfg = _load_cfg()
    _dl_cfg = (_cfg.get('DEMAND_LIST_CONFIG') or {}) if isinstance(_cfg, dict) else {}
    def _require(key: str) -> Path:
        v = _dl_cfg.get(key)
        if not v:
            raise RuntimeError(f"缺少配置: DEMAND_LIST_CONFIG.{key}")
        return Path(str(v))

    class Cfg:
        # 输入
        DOCX_PATH = Path(docx_path)

        # extract_funcPoint 输出 - 使用新的目录结构
        STEM = Path(docx_name).stem
        OUT_JSON_FULL = (_require('processed_full_info_dir')) / f"demand_doc_info_{STEM}.json"
        IMG_OUT_DIR   = _require('images_dir')
        TABLE_OUT_DIR = _require('tables_dir')

        # 元信息（前端可用链接/静态资源前缀）
        DEMAND_DOC_NAME  = docx_name
        DEMAND_URL       = f"{_dl_cfg.get('demand_url_prefix')}" + f"{docx_name}"
        IMG_URL_PREFIX   = str(_require('images_dir')) + "/"
        TABLE_URL_PREFIX = str(_require('tables_dir')) + "/"

        # chunk 输出 - 使用新的目录结构
        CHUNKS_JSON   = _require('chunks_dir') / f"demand_chunks_{STEM}.json"

        # 分块参数
        CHUNK_SIZE    = 200
        CHUNK_OVERLAP = 30
        # 是否在分块后入库（Step3），默认不入库，便于先检查分块结果
        INGEST_AFTER_CHUNK = True

    try:
        # Step 1
        if ext == ".pdf":
            try:
                extract_offline_points_pdf(Cfg)
            except Exception as e:
                print("[offline] 执行 PDF Step1 失败:", e)
                traceback.print_exc()
                return
        else:
            try:
                extract_offline_points(Cfg)
            except Exception as e:
                print("[offline] 执行 Word Step1 失败:", e)
                traceback.print_exc()
                return
        try:
            chunk_main(Cfg)              # Step 2
        except Exception as e:
            print("[offline] 执行 Step2 分块失败:", e)
            traceback.print_exc()
            return
        print("[offline] data_preprocess pipeline done.")

        # Step 3: 分块结果入库（Milvus）
        # 配置开关：默认跳过入库，便于先查看分块结果
        if not getattr(Cfg, "INGEST_AFTER_CHUNK", False):
            print("[offline] ingest skipped by config: INGEST_AFTER_CHUNK=False")
            print("[offline] 已跳过入库：存入向量库开关未打开（INGEST_AFTER_CHUNK=False）")
            return
        try:
            # 延迟导入，获取 RAG 核心服务实例
            from src.generate.rag_langchain import get_rag_core_instance
            rag = get_rag_core_instance()

            # 1) 初始化嵌入模型（必须成功，否则跳过入库）
            try:
                rag._setup_embeddings()
            except Exception as e:
                print("[offline] init embeddings failed:", e)
                traceback.print_exc()
                print("[offline] ingest skipped: embeddings not ready")
                return

            # 2) 初始化/校验 Milvus 集合（必须成功，否则跳过入库）
            try:
                rag._setup_collection_simple()
                rag._ensure_collection_config()
            except Exception as e:
                print("[offline] init milvus collection failed:", e)
                traceback.print_exc()
                print("[offline] ingest skipped: milvus not ready")
                return

            # 3) 读取本次生成的 chunks 并入库
            docs = rag._load_demand_chunks_documents(str(Cfg.CHUNKS_JSON))
            if docs:
                rag._insert_with_milvus80(docs)
                print(f"[offline] ingest done: {len(docs)} docs -> {str(Cfg.CHUNKS_JSON)}")
            else:
                print(f"[offline] ingest skipped: no docs from {str(Cfg.CHUNKS_JSON)}")
        except Exception as e:
            print("[offline] ingest failed:", e)
            traceback.print_exc()
    except Exception as e:
        print("[offline] pipeline failed:", e)
        traceback.print_exc()
