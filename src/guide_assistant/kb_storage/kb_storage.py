from __future__ import annotations

from datetime import datetime
from typing import List

import logging
from langchain.schema import Document
from src.generate.knowledge_base.general_knowledge.general_kb_storage import (
    GeneralKnowledgeStorage,
)
from src.config.generate_rag_config import YC_GUIDE_COLLECTION_NAME


class YcGuideStorage(GeneralKnowledgeStorage):
    def __init__(self, rebuild: bool = False):
        collection_name = YC_GUIDE_COLLECTION_NAME
        super().__init__(collection_name=collection_name, rebuild=rebuild)

    def _insert_documents_using_rag_method(self, documents: List[Document]) -> int:  # type: ignore[override]
        try:
            rag_instance = self

            for doc in documents:
                doc.metadata = {
                    "created_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "updated_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }

            inserted_count = self._insert_general_knowledge_documents(rag_instance, documents)
            return inserted_count

        except Exception as e:
            logging.error(f"YC Guide 插入失败: {e}")
            raise


