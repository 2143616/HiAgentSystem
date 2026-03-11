"""
RAG系统配置文件
"""

# ========================================
# Milvus向量数据库配置
# ========================================
TESTPOINT_KNOWLEDGE_BASE_COLL = {
    # "host": "127.0.0.1",
    # "port": "19530",
    # "collection_name": "TestPoint_new",  #测试点TestPoint集合
    # "collection_names": ["TestKnowledge"],  # 通用文档集合
    # "collection_names": ["TestDemandListContent_new"],  # 需求文档集合
    # "collection_names": ["TestPoint_new", "TestDemandListContent_new", "TestKnowledge"],  # 多集合检索模式
    # "collection_names": ["TestPoint_bm25_test", "TestDemandListContent_bm25_test", "TestKnowledge"],  # 多集合（混合）检索模式
    # "collection_names": ["TestPoint_bm25_test", "TestDemandListContent_bm25_test"],  # 通用可能污染,TestDemandListContent_bm25_test_v0为旧BM25
    "collection_names": ["Storage_TestPoint", "Storage_TestDemand", "Storage_TestKnowledge"],
}

# ========================================
# YC Guide 专用集合名
# ========================================
YC_GUIDE_COLLECTION_NAME = "yc_guidebook"

# ========================================
# 检索参数配置
# ========================================
RETRIEVAL_CONFIG = {
    "top_k": 10,
    "score_threshold": 0.6
}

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

# ========================================
# Rerank重排序配置（优先从 config.yml 读取）
# ========================================
try:
    from src.generate.utils.config_loader import load_config  # 读取根级 config.yml
    _full_cfg = load_config()
    RERANK_CONFIG = _full_cfg.get('RERANK', {}) or {}
except Exception:
    RERANK_CONFIG = {}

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

    if not isinstance(config, dict) or not config:
        return {
            "is_valid": False,
            "errors": ["RERANK 配置为空，请在 config.yml 中配置 RERANK"],
            "warnings": [],
            "suggestions": [],
        }
    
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