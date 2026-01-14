#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据脱敏功能测试脚本
用于验证在入库前的数据脱敏功能是否正常工作
"""

import sys
import os
from pathlib import Path
import json

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent.parent.parent.parent.parent
sys.path.insert(0, str(project_root))

print("项目目录:", project_root)

# 添加数据脱敏目录到路径
data_desensitization_path = os.path.join(project_root, "data_desensitization")
if data_desensitization_path not in sys.path:
    sys.path.insert(0, data_desensitization_path)

# 尝试导入DataDesensitizer
DataDesensitizer = None
try:
    from data_desensi import DataDesensitizer
except ImportError as e:
    print(f"无法导入DataDesensitizer: {e}")
    DataDesensitizer = None

# 添加RAG模块路径
rag_path = os.path.join(project_root, "RAG_workspace_public_forEval", "src")
if rag_path not in sys.path:
    sys.path.insert(0, rag_path)

# 尝试导入GeneralKnowledgeProcessor
GeneralKnowledgeProcessor = None
try:
    from rag.knowledge_base.general_knowledge.general_kb_processor import GeneralKnowledgeProcessor
except ImportError as e:
    print(f"无法导入GeneralKnowledgeProcessor: {e}")
    GeneralKnowledgeProcessor = None


def test_data_desensitization():
    """测试数据脱敏功能"""
    print("=== 数据脱敏功能测试 ===\n")
    
    if DataDesensitizer is None:
        print("跳过测试：数据脱敏模块不可用")
        return
    
    # 创建脱敏器实例
    desensitizer = DataDesensitizer()
    
    # 测试文本脱敏
    test_text = """
    客户信息报告:
    ==================
    客户1:
    - 姓名: 张三
    - 身份证号: 110101199001011234
    - 手机号: 13812345678
    - 邮箱: zhangsan@example.com
    - 银行卡号: 6222021234567890
    - 地址: 北京市朝阳区xxx街道xxx号
    
    客户2:
    - 姓名: 李四
    - 身份证号: 110101199002021235
    - 手机号: 13987654321
    - 邮箱: lisi@test.com
    - 银行卡号: 6222020987654321
    - 地址: 上海市浦东新区yyy路yyy号
    
    紧急联系人:
    - 姓名: 王五
    - 手机号: 13712345678
    """
    
    print("1. 测试文本脱敏功能")
    print("原始文本:")
    print(test_text)
    
    desensitized_text = desensitizer.desensitize_text(test_text)
    print("\n脱敏后文本:")
    print(desensitized_text)
    
    # 测试字典数据脱敏
    test_dict = {
        "客户列表": [
            {
                "姓名": "张三",
                "身份证号": "110101199001011234",
                "手机号": "13812345678",
                "邮箱": "zhangsan@example.com",
                "银行卡号": "6222021234567890",
                "地址": "北京市朝阳区xxx街道xxx号",
                "附加信息": {
                    "紧急联系人": "李四",
                    "紧急联系电话": "13987654321"
                }
            }
        ],
        "公司信息": {
            "联系人": "赵六",
            "联系电话": "13612345678",
            "联系邮箱": "zhaoliu@company.com"
        }
    }
    
    print("\n" + "="*50)
    print("2. 测试字典数据脱敏功能")
    print("原始字典数据:")
    print(json.dumps(test_dict, ensure_ascii=False, indent=2))
    
    desensitized_dict = desensitizer.desensitize_dict(test_dict)
    print("\n脱敏后字典数据:")
    print(json.dumps(desensitized_dict, ensure_ascii=False, indent=2))


def test_processor_with_desensitization():
    """测试带脱敏功能的处理器"""
    print("\n" + "="*50)
    print("3. 测试带脱敏功能的文档处理器")
    
    if GeneralKnowledgeProcessor is None:
        print("跳过测试：GeneralKnowledgeProcessor不可用")
        return
    
    # 创建带脱敏功能的处理器
    processor = GeneralKnowledgeProcessor(
        chunk_size=200,
        chunk_overlap=20,
        enable_title_enhance=True,
        enable_desensitization=True  # 启用脱敏功能
    )
    
    print("处理器已创建，脱敏功能已启用")
    
    # 测试内容脱敏方法
    test_content = "联系人: 张三, 手机号: 13812345678, 邮箱: zhangsan@example.com"
    desensitized_content = processor._desensitize_content(test_content)
    print(f"\n原始内容: {test_content}")
    print(f"脱敏内容: {desensitized_content}")
    
    # 测试元数据脱敏方法
    test_metadata = {
        "author": "李四",
        "phone": "13987654321",
        "email": "lisi@test.com"
    }
    desensitized_metadata = processor._desensitize_metadata(test_metadata)
    print(f"\n原始元数据: {test_metadata}")
    print(f"脱敏元数据: {desensitized_metadata}")


def main():
    """主函数"""
    try:
        test_data_desensitization()
        test_processor_with_desensitization()
        print("\n" + "="*50)
        print("所有测试完成!")
    except Exception as e:
        print(f"测试过程中出现错误: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()