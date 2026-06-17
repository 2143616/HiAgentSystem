#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import logging

from src.skills.general.file_parse.file_parser import parse_file
from src.skills.general.knowledge_base_build.kb_build import build_embeddings

logger = logging.getLogger(__name__)


class StoreKnowledgeService:
    def store(self, file_path: str, type: int, status: bool = False) -> dict:
        type_name = {1: "risk", 2: "test_defect", 3: "prod_defect"}[type]
        logger.info("type=%s,type_name=%s", type, type_name)
        logger.info("parse start:file_path=%s", file_path)
        records = parse_file(file_path=file_path)
        logger.info("文档解析完成：record_count=%s", len(records))
        build_result = build_embeddings(records=records, type_name=type_name, status=status)
        return {"file_path": file_path, "type": type_name, "status": status, **build_result}

if __name__ == '__main__':
    result = StoreKnowledgeService().store(
        file_path="/media/hyl/DataDisk/pycharm_workspace/TestAgentSystem/HiAgentSystem/files/xlsx/test.xlsx",
        type=1)
    #print(result)

