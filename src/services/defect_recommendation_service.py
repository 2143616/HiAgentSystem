#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import logging

from src.skills.general.file_parse.file_parser import parse_file
from src.skills.general.transaction_skills.transaction_extract import extract_transactions_from_records
from src.skills.general.transaction_skills.transaction_match import match_transactions
from src.tools import retrieval_tools

logger = logging.getLogger(__name__)

#这是一个缺陷推荐服务，核心功能是：上传一个文件 → 提取测试点 → 到向量库中匹配相似历史缺陷 → 返回推荐结果。
# 帮助测试人员根据当前测试点发现可能存在的历史缺陷
class DefectRecommendationService:
    def recommend(self, file_path: str):
        #文件解析
        records = parse_file(file_path=file_path)
        logger.info("defect_recommendation parse done:file_path=%s,record_count=%s", file_path, len(records))
        #提取测试点名称+目录
        #  内部调用 extract_transactions(records)
        #  从每条 record["data"] 中取出 测试点名称 / 测试点目录
        transactions = extract_transactions_from_records(records=records)

        logger.info("defect_recommendation extract done:file_path=%s,transaction_count=%s", file_path, len(transactions))
        #读取检索配置（仅日志用）
        group = retrieval_tools.retrieval_config.get("defect_recommendation_retrieval") or {}
        logger.info(
            "defect_recommendation retrieve collections:%s",
            group.get("target_collections") or [],
        )
        #向量匹配
        #  内部流程（每个 transaction 执行一次）：
        #    embed_texts([transaction])        → 文本转向量
        #    retrieve_by_group(config_group)   → Milvus 混合检索
        #  返回: [
        #    {
        #      "query_text": "测试项：... | 测试点：...",
        #      "results": [
        #        {"text": "相似文档1", "score": 0.93, "collection_name": "kb_risk"},
        #        {"text": "相似文档2", "score": 0.87, ...},
        #      ]
        #    },
        #    ...
        #  ]
        results = match_transactions(
            transactions=transactions,
            config_group="defect_recommendation_retrieval",
        )
        logger.info("defect_recommendation match done:file_path=%s,result_count=%s", file_path, len(results))
        return results


defect_recommendation_service = DefectRecommendationService()

result = DefectRecommendationService().recommend(
        file_path="/media/hyl/DataDisk/pycharm_workspace/TestAgentSystem/HiAgentSystem/files/xlsx/defect_recommendation/ZY-001_项目-测试点部分导出.xlsx")
#print(result)

  #  整体数据流：
  # test2.xlsx (Excel 文件)
  #     │parse_file()
  #     ▼
  # records = [{data: {编写者, 测试项, 测试点, ...}}, ...]
  #     │extract_transactions_from_records()
  #     ▼
  # transactions = ["测试项：到期自动转存 | 测试点：...", ...]
  #     │match_transactions()
  #     ▼
  # 每个 transaction:
  #   embed_texts() → [0.032, -0.015, ...] 向量
  #   retrieve_by_group() → Milvus 混合检索 kb_risk 集合
  #     │
  #     ▼
  # results = [{query_text, results: [{text, score, collection_name}, ...]}, ...]
