#!/usr/bin/env python3

# cd /home/cv_team/public/TestAgentDev && PYTHONPATH=/home/cv_team/public/TestAgentDev:$PYTHONPATH python RAG_workspace_public_forEval/src/rag/knowledge_base/general_knowledge/run_general_kb.py

"""
通用知识库处理脚本

一键式处理通用知识文档并存储到向量库
支持命令行参数配置
"""

import argparse
import sys
from pathlib import Path
import faulthandler
import os

from src.log_set import LogManager
import logging

from src.generate.knowledge_base.general_knowledge.general_kb_storage import process_and_store_general_knowledge


def main():
    """主函数"""
    # 打印原生段错误栈，便于进一步诊断
    try:
        faulthandler.enable()
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="处理通用知识并存储到向量库")
    
    parser.add_argument(
        '--chunk-size', 
        type=int, 
        default=200,
        help='文本块大小 (默认: 200)'
    )
    
    parser.add_argument(
        '--chunk-overlap', 
        type=int, 
        default=20,
        help='文本块重叠大小 (默认: 20)'
    )
    
    parser.add_argument(
        '--collection-name', 
        type=str, 
        default='TestKnowledge_testpoint_eval3',
        help='向量库collection名称 (默认: TestKnowledge)'
    )
    
    parser.add_argument(
        '--general-knowledge-dir',
        type=str,
        default=None,
        help='通用知识目录路径 (默认: 从配置文件读取)'
    )
    
    parser.add_argument(
        '--rebuild', 
        action='store_true',
        help='重建向量库collection (默认: False)'
    )
    
    parser.add_argument(
        '--desensitize', 
        action='store_true',
        help='启用数据脱敏处理 (默认: False)'
    )
    
    parser.add_argument(
        '--verbose', 
        action='store_true',
        help='详细输出 (默认: False)'
    )
    
    args = parser.parse_args()
    
    # 设置日志
    logger = LogManager.get_logger("GeneralKnowledgeRunner")
    
    logger.info("=== 通用知识库处理开始 ===")
    logger.info(f"参数配置:")
    logger.info(f"  文本块大小: {args.chunk_size}")
    logger.info(f"  文本块重叠: {args.chunk_overlap}")
    logger.info(f"  Collection名称: {args.collection_name}")
    logger.info(f"  通用知识目录: {args.general_knowledge_dir}")
    logger.info(f"  重建模式: {args.rebuild}")
    logger.info(f"  数据脱敏: {args.desensitize}")
    
    try:
        # 执行处理和存储
        result = process_and_store_general_knowledge(
            chunk_size=args.chunk_size,
            chunk_overlap=args.chunk_overlap,
            collection_name=args.collection_name,
            general_knowledge_dir=args.general_knowledge_dir,
            rebuild=args.rebuild,
            enable_desensitization=args.desensitize  # 添加脱敏参数
        )
        
        # 输出结果
        if result['status'] == 'success':
            logger.info("=== 处理成功完成 ===")
            logger.info(f"处理文档数: {result['processing']['documents_processed']}")
            logger.info(f"存储文档数: {result['storage']['count']}")
            logger.info(f"数据脱敏: {result['processing'].get('desensitization_enabled', False)}")
            
            if 'collection_stats' in result:
                stats = result['collection_stats']
                logger.info(f"Collection: {stats.get('collection_name', 'N/A')}")
                if 'num_entities' in stats:
                    logger.info(f"总实体数: {stats['num_entities']}")
            
            print(f"\n 通用知识库处理完成!")
            print(f" 处理了 {result['processing']['documents_processed']} 个文档块")
            print(f" 存储了 {result['storage']['count']} 条记录")
            print(f" 数据脱敏: {'启用' if result['processing'].get('desensitization_enabled', False) else '未启用'}")
            print(f"  Collection: {args.collection_name}")
            print(f" 存储方式：与rag_langchain.py完全一致")
            
        else:
            logger.error("=== 处理失败 ===")
            logger.error(f"错误信息: {result.get('error', 'Unknown error')}")
            
            print(f"\n 处理失败!")
            print(f"错误: {result.get('error', 'Unknown error')}")
            sys.exit(1)
            
    except Exception as e:
        logger.error(f"执行异常: {e}")
        print(f"\n 执行异常: {e}")
        sys.exit(1)
    finally:
        # 确保文件句柄关闭，避免 ResourceWarning: unclosed file
        try:
            logging.shutdown()
        except Exception:
            pass


if __name__ == "__main__":
    main()