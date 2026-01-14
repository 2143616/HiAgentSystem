#需求文档入库逻辑
1. 文本/表格分块（source_type = "demand_chunks"）最终写入****，配置在config/generate_rag_config.py 的 KNOWLEDGE_BASE_TYPE_CONFIG["demand_chunks"]["collections"] 中。
2. 图片描述（source_type = "demand_images"）写入 ****，配置在同一文件里 KNOWLEDGE_BASE_TYPE_CONFIG["demand_images"]["collections"]。

#检索
-测试点
TESTPOINT_KNOWLEDGE_BASE_CONFIG
-测试用例
TESTCASE_KNOWLEDGE_BASE_CONFIG
PS: 只检索，但不插入数据