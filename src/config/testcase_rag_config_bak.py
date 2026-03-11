"""
测试用例RAG系统配置文件
包含测试用例生成相关的配置
"""

# ========================================
# 测试用例知识库配置
# ========================================
TESTCASE_KNOWLEDGE_BASE_CONFIG = {
    "collections": [
        "Storage_TestDemand",  # 需求文档内容
        "Storage_TestCase",  # 测试用例
        "Storage_TestKnowledge",  # 通用知识
    ],
    "retrieval_config": {
        "top_k": 10,              # 每个集合检索的文档数量
        "score_threshold": 0.6   # 相似度阈值
    }
}

# ========================================
# 测试用例生成配置
# ========================================
TESTCASE_GENERATION_CONFIG = {
    "default_format": {
        "type": "object",
        "properties": {
            "testCaseName": {"type": "string"},
            "testCaseType": {"type": "string"},
            "steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "stepName": {"type": "string"},
                        "stepIndex": {"type": "integer"},
                        "stepDescription": {"type": "string"},
                        "expectedResult": {"type": "string"}
                    }
                }
            }
        },
        "required": ["testCaseName", "testCaseType", "steps"]
    },
    "max_steps": 10,  # 最大步骤数
    "min_steps": 2    # 最小步骤数
}

#适配阿里云openai格式
TESTCASE_GENERATION_CONFIG_ALIYUN = {
                "type": "function",
                "function": {
                    "name": "generate_testcase",
                    "description": "根据测试点描述，生成验证的测试用例步骤",
                    "parameters": {
                        "type": "object",
                        "properties":{
                            "testCaseName": {"type": "string","description":"测试点描述"},
                            "testCaseType": {"type": "string","description":"测试用例类型"},
                            "steps": {
                                "type": "array",
                                "description":"测试用例步骤",
                                "properties": {
                                    "type": "object",
                                    "properties": {
                                        "stepName": {"type": "string","description":"步骤名称"},
                                        "stepIndex": {"type": "integer","description":"步骤序号"},
                                        "stepDescription": {"type": "string","description":"步骤描述"},
                                        "expectedResult": {"type": "string","description":"预期结果"}
                                    }
                                }
                            }
                        }
                    },
                    "required": ["testCaseName", "testCaseType", "steps"]
                }
            }