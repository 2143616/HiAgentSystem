import os
import shutil
from typing import Dict, List, Tuple

from langchain.docstore.document import Document

# from chatchat.settings import Settings
# from chatchat.server.file_rag.utils import get_Retriever
# from chatchat.server.knowledge_base.kb_cache.faiss_cache import (
#     ThreadSafeFaiss,
#     kb_faiss_pool,
# )
# from chatchat.server.knowledge_base.kb_service.base import KBService, SupportedVSType
# from chatchat.server.knowledge_base.utils import KnowledgeFile, get_kb_path, get_vs_path

# 迁移时请将上述依赖适配到 testpointRAG 的实际实现 