import os
from typing import Dict, List, Optional

from langchain.schema import Document
from langchain.vectorstores.milvus import Milvus

# from chatchat.settings import Settings
# from chatchat.server.db.repository import list_file_num_docs_id_by_kb_name_and_file_name
# from chatchat.server.utils import get_Embeddings
# from chatchat.server.file_rag.utils import get_Retriever
# from chatchat.server.knowledge_base.kb_service.base import (
#     KBService,
#     SupportedVSType,
#     score_threshold_process,
# )
# from chatchat.server.knowledge_base.utils import KnowledgeFile

# 迁移时请将上述依赖适配到 testpointRAG 的实际实现 