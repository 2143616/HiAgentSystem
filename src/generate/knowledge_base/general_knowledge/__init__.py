"""
通用知识处理模块

用于通用知识的文档加载、分割、向量化和存储。
本包不在导入时做重依赖导入，使用惰性暴露避免副作用。
"""

__all__ = ["GeneralKnowledgeProcessor", "GeneralKnowledgeStorage"]


def __getattr__(name):  # PEP 562，惰性导出类
    if name == "GeneralKnowledgeProcessor":
        from .general_kb_processor import GeneralKnowledgeProcessor
        return GeneralKnowledgeProcessor
    if name == "GeneralKnowledgeStorage":
        from .general_kb_storage import GeneralKnowledgeStorage
        return GeneralKnowledgeStorage
    raise AttributeError(name)
