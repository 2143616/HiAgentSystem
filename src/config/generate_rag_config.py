"""
rag_config.py: RAG系统配置文件
"""
# ========================================
# YC Guide 专用集合名
# ========================================
YC_GUIDE_COLLECTION_NAME = "yc_guidebook"
# YC_GUIDE_COLLECTION_NAME = "yc_guide_test"

# ========================================
# 测试点知识库集合配置
# ========================================
TESTPOINT_KNOWLEDGE_BASE_CONFIG = {
    # "collection_names": ["TestPoint_bm25_test", "TestDemandListContent_bm25_test"],  
    "collection_names": ["TestPoint", "TestDemandContent", "TestKnowledge"],
}

# ========================================
# 测试点检索参数配置
# ========================================
RETRIEVAL_CONFIG = {
    "top_k": 10,
    "score_threshold": 0.6
}

# ========================================
# 测试用例知识库配置
# ========================================
TESTCASE_KNOWLEDGE_BASE_CONFIG = {
    "collections": [
        "TestDemandContent",
        "TestCase",
    ],
    "collection_image": [
        "TestDemandListImage" #需求文档
    ],
    "retrieval_config": {
        "top_k": 10,              # 每个集合检索的文档数量
        "score_threshold": 0.6   # 相似度阈值
    }
}

# ========================================
# 知识库类型配置（按 source_type 划分）testpoint, demand_chunks, testcase, general_knowledge
# 用于创建新集合和插入实体
# ========================================
KNOWLEDGE_BASE_TYPE_CONFIG = {
    "testpoint": {
        "route": "testpoint",
        "schema": "bm25",   # BM25标记,需要text和sparse字段, dense标记,不需要text和sparse字段
        "collections": ["TestPoint"],
        "field_list": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": 1024},
            {"name": "text", "isPrimary": False},
            {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "demand_list_id", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False}
        ],
        "entity_mapping": {
            "id": {"type": "uuid"},
            "text": {"source": "page_content"},
            "vector": {"source": "vector"},
            "status": {"value": True},
            "demand_list_id": {"value": ""},
            "meta_data": {"source": "metadata"}
        },
        "dedup_keys": ["source"]
    },
    "demand_chunks": {
        "route": "demand_chunks",
        "schema": "bm25",
        "collections": ["TestDemandListContent"],
        "field_list": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": 1024},
            {"name": "text", "isPrimary": False},
            {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "demand_list_id", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False}
        ],
        "entity_mapping": {
            "id": {"type": "uuid"},
            "text": {"source": "page_content"},
            "vector": {"source": "vector"},
            "status": {"value": True},
            "demand_list_id": {"metadata": "demand_list_id", "required": True},
            "meta_data": {"source": "metadata"}
        },
        "dedup_keys": ["demand_list_id", "source"]
    },
    "demand_images": {
        "route": "demand_images",
        "schema": "bm25",
        "collections": ["TestDemandListImage"],
        "field_list": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": 1024},
            {"name": "text", "isPrimary": False},
            {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "demand_list_id", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False}
        ],
        "entity_mapping": {
            "id": {"type": "uuid"},
            "text": {"source": "page_content"},
            "vector": {"source": "vector"},
            "status": {"value": True},
            "demand_list_id": {"metadata": "demand_list_id", "required": True},
            "meta_data": {"source": "metadata"}
        },
        "dedup_keys": ["demand_list_id", "source"]
    },
    "testcase": {
        "route": "testcase",
        "schema": "bm25",   
        "collections": ["TestCase"],
        "field_list": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": 1024},
            {"name": "text", "isPrimary": False},
            {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "test_point_id", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False}
        ],
        "entity_mapping": {
            "id": {"type": "uuid"},
            "text": {"source": "page_content"},
            "vector": {"source": "vector"},
            "status": {"value": True},
            "test_point_id": {"value": ""},
            "meta_data": {"source": "metadata"}
        },
        "dedup_keys": ["case_name", "source"]
    },
    "general_knowledge": {
        "route": "general_knowledge",
        "schema": "bm25",
        "collections": ["TestKnowledge"],
        "field_list": [
            {"name": "id", "isPrimary": True},
            {"name": "vector", "isPrimary": False, "dim": 1024},
            {"name": "text", "isPrimary": False},
            # {"name": "sparse", "isPrimary": False},
            {"name": "status", "isPrimary": False},
            {"name": "meta_data", "isPrimary": False}
        ],
        "entity_mapping": {
            "id": {"type": "uuid"},
            "text": {"source": "page_content"},
            "vector": {"source": "vector"},
            "status": {"value": True},
            "meta_data": {"source": "metadata"}
        },
        "dedup_keys": ["source"]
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


# ========================================
# 智能引导助手 YC Guide 专用集合名
# ========================================
YC_GUIDE_COLLECTION_NAME = "yc_guidebook"
# YC_GUIDE_COLLECTION_NAME = "yc_guide_test"


# ========================================
# 知识库使用策略配置
# ========================================
KNOWLEDGE_BASE_USAGE = {
    "use_existing_vectorstore": True,
    "skip_rebuild_if_exists": True,
    "min_entities_threshold": 1000,  # 如果达到阈值，直接跳过整个集合的插入
    "force_check_connectivity": True
}

# ========================================
# 文本分割配置
# ========================================
TEXT_SPLITTER_CONFIG = {
    "chunk_size": 200,
    "chunk_overlap": 20
}



import os
from pathlib import Path

# 获取当前配置文件所在目录
config_dir = Path(__file__).parent.resolve()
project_root = config_dir.parent  # 项目根目录 TestAgentDev/

# 构建 rerank 模型路径（位于项目根目录 TestAgentDev/）
rerank_model_path = project_root / "model_rerank" / "bge-reranker-large"


# ========================================
# Rerank重排序配置
# ========================================
RERANK_CONFIG = {
    "enabled": True,                                    # 是否启用rerank功能
    "model_path": str(rerank_model_path),               # 使用项目根目录构建的绝对路径
    "top_k_before_rerank": 10,                         # rerank前的候选数量,每一个集合召回的文档数量
    "top_k_after_rerank": 5,                           # rerank后的最终数量
    "rerank_threshold": -5.0,                          # 重排序阈值（负分数）
    "batch_size": 8,                                   # 批处理大小
    "max_length": 512,                                 # 最大输入长度
    "use_gpu": True,                                   # 是否使用GPU（如果可用）
    "model_cache_dir": None,                           # 模型缓存目录（None使用默认）
    "trust_remote_code": False,                        # 是否信任远程代码
    "local_files_only": False,                         # 是否仅使用本地文件
    "validation": {                                    # 配置验证规则
        "top_k_before_rerank": {"min": 1, "max": 100},
        "top_k_after_rerank": {"min": 1, "max": 50},
        "batch_size": {"min": 1, "max": 32},
        "max_length": {"min": 64, "max": 2048},
        "rerank_threshold": {"min": -10.0, "max": 10.0}
    }
}

def validate_rerank_config(config: dict = None) -> dict:
    """
    验证rerank配置的有效性
    
    Args:
        config: 要验证的配置，如果为None则使用RERANK_CONFIG
        
    Returns:
        dict: 验证结果，包含is_valid, errors, warnings字段
    """
    if config is None:
        config = RERANK_CONFIG
    
    result = {
        "is_valid": True,
        "errors": [],
        "warnings": [],
        "suggestions": []
    }
    
    # 检查必要字段
    required_fields = ["enabled", "model_path", "top_k_before_rerank", "top_k_after_rerank"]
    for field in required_fields:
        if field not in config:
            result["errors"].append(f"缺少必要配置字段: {field}")
            result["is_valid"] = False
    
    if not result["is_valid"]:
        return result
    
    # 检查数值范围
    validation_rules = config.get("validation", RERANK_CONFIG.get("validation", {}))
    
    for field, rules in validation_rules.items():
        if field in config:
            value = config[field]
            if not isinstance(value, (int, float)):
                result["errors"].append(f"{field} 必须是数字类型")
                result["is_valid"] = False
                continue
            
            if "min" in rules and value < rules["min"]:
                result["errors"].append(f"{field} 值 {value} 小于最小值 {rules['min']}")
                result["is_valid"] = False
            
            if "max" in rules and value > rules["max"]:
                result["errors"].append(f"{field} 值 {value} 大于最大值 {rules['max']}")
                result["is_valid"] = False
    
    # 逻辑检查
    if (config.get("top_k_after_rerank", 0) > 
        config.get("top_k_before_rerank", 0)):
        result["warnings"].append(
            "top_k_after_rerank 大于 top_k_before_rerank，可能导致意外行为"
        )
    
    # 性能建议
    if config.get("batch_size", 8) > 16:
        result["suggestions"].append(
            "batch_size 较大可能消耗更多内存，建议根据硬件配置调整"
        )
    
    if config.get("max_length", 512) > 1024:
        result["suggestions"].append(
            "max_length 较大会增加推理时间，建议根据文档长度调整"
        )
    
    # 模型路径检查
    model_path = config.get("model_path", "")
    if not model_path:
        result["errors"].append("model_path 不能为空")
        result["is_valid"] = False
    elif not isinstance(model_path, str):
        result["errors"].append("model_path 必须是字符串类型")
        result["is_valid"] = False
    
    return result 