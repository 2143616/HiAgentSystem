import operator
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from langchain.docstore.document import Document

# 这里的 Settings、utils、db 相关依赖后续可根据 testpointRAG 实际情况适配
# from chatchat.settings import Settings
# from chatchat.utils import build_logger
# from chatchat.server.db.models.knowledge_base_model import KnowledgeBaseSchema
# from chatchat.server.db.repository.knowledge_base_repository import (
#     add_kb_to_db,
#     delete_kb_from_db,
#     get_kb_detail,
#     kb_exists,
#     list_kbs_from_db,
#     load_kb_from_db,
# )
# from chatchat.server.db.repository.knowledge_file_repository import (
#     add_file_to_db,
#     count_files_from_db,
#     delete_file_from_db,
#     delete_files_from_db,
#     file_exists_in_db,
#     get_file_detail,
#     list_docs_from_db,
#     list_files_from_db,
# )
# from chatchat.server.knowledge_base.model.kb_document_model import DocumentWithVSId
# from chatchat.server.knowledge_base.utils import (
#     KnowledgeFile,
#     get_doc_path,
#     get_kb_path,
#     list_files_from_folder,
#     list_kbs_from_folder,
# )
# from chatchat.server.utils import (
#     check_embed_model as _check_embed_model,
#     get_default_embedding,
#     get_Embeddings
# ) 