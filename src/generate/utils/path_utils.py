# utils/path_utils.py
from pathlib import Path
from typing import Optional, Tuple
from src.generate.utils.config_loader import load_config

# 项目根目录：回退为源码上三级目录（容器内对应 /workspace）
PROJECT_ROOT = Path(__file__).resolve().parents[2]

_cfg = load_config()
_dl_cfg = (_cfg.get('DEMAND_LIST_CONFIG') or {}) if isinstance(_cfg, dict) else {}

# 统一目录（若配置缺失，则按项目根构造）
_def = lambda *p: PROJECT_ROOT.joinpath(*p)
DEMAND_DOWNLOAD_DIR = Path(str(_dl_cfg.get('download_dir', _def('data', 'tmp_download'))))
DEMAND_URL_PREFIX = str(_dl_cfg.get('demand_url_prefix', _def('data', 'raw', 'documents')))
DEMAND_FULL_INFO_DIR = Path(str(_dl_cfg.get('processed_full_info_dir', _def('data', 'processed', 'required', 'full_info'))))
DEMAND_IMAGES_DIR = Path(str(_dl_cfg.get('images_dir', _def('data', 'processed', 'required', 'images'))))
DEMAND_TABLES_DIR = Path(str(_dl_cfg.get('tables_dir', _def('data', 'processed', 'required', 'tables'))))
DEMAND_CHUNKS_DIR = Path(str(_dl_cfg.get('chunks_dir', _def('data', 'processed', 'required', 'chunks'))))

# 向后兼容旧常量名
DATA_DIR  = Path(DEMAND_URL_PREFIX)  # 原为 ./data/raw/documents
JSON_DIR  = DEMAND_FULL_INFO_DIR     # 原为 ./data/processed/required/demand_api

# 知识库目录
# KNOWLEDGE_BASE_DIR = Path("./data/knowledge_base")
# TESTPOINT_KB_DIR = KNOWLEDGE_BASE_DIR / "testpoint_kb"
# TESTCASE_KB_DIR = KNOWLEDGE_BASE_DIR / "testcase_kb"
# DOCUMENT_KB_DIR = KNOWLEDGE_BASE_DIR / "document_kb"
# 使用项目根目录下的数据目录
RAW_DIR = PROJECT_ROOT / "data/raw"

# 通用知识目录
GENERAL_KNOWLEDGE_DIR = Path(DEMAND_URL_PREFIX) / "general_knowledge" / "enterprise"


# 处理后数据目录
PROCESSED_DIR = DEMAND_CHUNKS_DIR.parent.parent  # /processed
CHUNKS_DIR = DEMAND_CHUNKS_DIR
EMBEDDINGS_DIR = PROCESSED_DIR / "embeddings"

def resolve_paths(docx_name: Optional[str], docx_path: Optional[str]) -> Tuple[str, str]:
    """
    解析 DOCX 输入路径与输出 JSON 路径（统一容器路径）：
      - 优先使用 docx_path；否则到 DEMAND_URL_PREFIX 下用 docx_name
      - 输出 JSON 写到 DEMAND_FULL_INFO_DIR/demand_list_response_<stem>.json
    返回: (docx_file, out_json_file) —— 均为 str
    """
    if docx_path:
        in_path = Path(docx_path)
    else:
        if not docx_name:
            raise ValueError("resolve_paths: docx_name 与 docx_path 至少提供一个")
        # 先检查 requirements 目录，再检查 manuals 目录
        requirements_path = Path(DEMAND_URL_PREFIX) / "requirements" / docx_name
        manuals_path = Path(DEMAND_URL_PREFIX) / "manuals" / docx_name
        
        if requirements_path.exists():
            in_path = requirements_path
        elif manuals_path.exists():
            in_path = manuals_path
        else:
            # 默认放在 requirements 目录
            in_path = requirements_path

    out_path = DEMAND_FULL_INFO_DIR / f"demand_list_response_{in_path.stem}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    return str(in_path), str(out_path)