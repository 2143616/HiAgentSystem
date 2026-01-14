"""
中文标题增强处理

基于self-chatchat的zh_title_enhance实现
提供中文文档标题识别和上下文增强功能
"""

import re
from typing import List

from langchain.docstore.document import Document


def under_non_alpha_ratio(text: str, threshold: float = 0.5) -> bool:
    """
    检查文本中非字母字符的比例是否超过给定阈值
    
    这有助于防止类似"-----------分割线---------"这样的文本被标记为标题或叙述文本
    比例计算时不包括空格
    
    Args:
        text: 输入的字符串
        threshold: 如果非字母字符的比例超过此阈值，函数返回True
        
    Returns:
        bool: 如果非字母字符比例超过阈值返回True，否则返回False
    """
    if len(text) == 0:
        return False

    # 计算字母字符数量（排除空格）
    alpha_count = len([char for char in text if char.strip() and char.isalpha()])
    # 计算总字符数量（排除空格）
    total_count = len([char for char in text if char.strip()])
    
    try:
        ratio = alpha_count / total_count
        return ratio < threshold
    except ZeroDivisionError:
        return False


def is_possible_title(
    text: str,
    title_max_word_length: int = 20,
    non_alpha_threshold: float = 0.5,
) -> bool:
    """
    检查文本是否通过所有有效标题的检查
    
    Args:
        text: 要检查的输入文本
        title_max_word_length: 标题可包含的最大字符数
        non_alpha_threshold: 文本需要被视为标题的最小字母字符比例
        
    Returns:
        bool: 如果文本可能是标题返回True，否则返回False
    """
    
    # 文本长度为0的话，肯定不是标题
    if len(text) == 0:
        return False

    # 文本中有标点符号结尾，就不是标题
    ENDS_IN_PUNCT_PATTERN = r"[^\w\s]\Z"
    ENDS_IN_PUNCT_RE = re.compile(ENDS_IN_PUNCT_PATTERN)
    if ENDS_IN_PUNCT_RE.search(text) is not None:
        return False

    # 文本长度不能超过设定值，默认20个字符
    if len(text) > title_max_word_length:
        return False

    # 文本中非字母字符的占比不能太高，否则不是标题
    if under_non_alpha_ratio(text, threshold=non_alpha_threshold):
        return False

    # 防止将"致我最亲爱的朋友们，"这样的称呼标记为标题
    if text.endswith((",", ".", "，", "。")):
        return False

    # 全数字文本不是标题
    if text.isnumeric():
        return False

    # 开头的字符内应该有字母，默认检查前5个字符
    if len(text) < 5:
        text_5 = text
    else:
        text_5 = text[:5]
    
    # 检查前5个字符中是否有非数字字符
    has_non_numeric = any(not char.isnumeric() for char in text_5 if char.strip())
    if not has_non_numeric:
        return False

    return True


def zh_title_enhance(docs: List[Document]) -> List[Document]:
    """
    中文标题增强处理
    
    识别文档中的标题，并为后续内容添加标题上下文信息
    这有助于改善向量检索时的上下文理解
    
    Args:
        docs: Document对象列表
        
    Returns:
        List[Document]: 经过标题增强处理的Document列表
    """
    if not docs or len(docs) == 0:
        print("文档列表为空")
        return docs
    
    title = None
    
    for doc in docs:
        # 检查当前文档块是否可能是标题
        if is_possible_title(doc.page_content):
            # 标记为标题类别
            doc.metadata["category"] = "cn_Title"
            title = doc.page_content
            print(f"识别到标题: {title}")
        elif title:
            # 如果之前有标题，为当前内容添加标题上下文
            original_content = doc.page_content
            doc.page_content = f"下文与({title})有关。{original_content}"
            
            # 在元数据中记录相关标题
            doc.metadata["related_title"] = title
            
    return docs


if __name__ == "__main__":
    """
    测试代码示例
    """
    # 创建测试文档
    test_docs = [
        Document(page_content="平台公共服务", metadata={"source": "test"}),
        Document(
            page_content="平台公共服务是使用平台提供的基础公共服务，包括使用平台的用户管理。",
            metadata={"source": "test"}
        ),
        Document(page_content="用户管理", metadata={"source": "test"}),
        Document(
            page_content="用户管理，用于添加用户信息、修改用户信息、启用/禁用用户等操作。",
            metadata={"source": "test"}
        ),
    ]
    
    print("原始文档:")
    for i, doc in enumerate(test_docs, 1):
        print(f"{i}. {doc.page_content}")
    
    # 应用标题增强
    enhanced_docs = zh_title_enhance(test_docs)
    
    print("\n增强后的文档:")
    for i, doc in enumerate(enhanced_docs, 1):
        print(f"{i}. {doc.page_content}")
        if "category" in doc.metadata:
            print(f"   类别: {doc.metadata['category']}")
        if "related_title" in doc.metadata:
            print(f"   相关标题: {doc.metadata['related_title']}") 