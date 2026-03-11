#!/usr/bin/env python3
"""
删除现有的集合
"""

import sys
from pathlib import Path

# 项目根目录（TestAgent）
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation

def fix_testpoint_collection():
    """删除现有集合"""
    try:
        my_milvus = Milvus_Collection_Opreation()
        # collection_name = "TestStep"  
        # collection_name = "TestDemandListContent"
        # collection_name = "TestCase"
        # collection_name = "TestPoint"
        # collection_name = "TestPoint_bm25_test"
        # collection_name = "BBW_TestDemand"
        # collection_name = "TestDemandListContent_bm25_test"
        # collection_name = "yc_guidebook"
        # collection_name = "yc_guide_knowledge"
        # collection_name = "Table_Test"
        # collection_name = "TestKnowledge"
        # collection_name = "TestDemandListImage_test_1119"
        # collection_name = "TestNL2SQL_1210"
        # collection_name = "TestNL2SQL_1217"
        # collection_name = "TestNL2SQL_1218_split_by_metadata"
        # collection_name = "TestNL2SQL_1223_partition"
        collection_name = "yc_guidebook"
        # collection_name = "yc_guide_chonqing"
        
        try:
            if my_milvus.client.has_collection(collection_name):
                print(f"删除现有集合: {collection_name}")
                my_milvus.client.drop_collection(collection_name)
                print(f"成功删除集合: {collection_name}")
            else:
                print(f"集合不存在: {collection_name}")
        # 1. 检查集合是否存在并删除
        except Exception as e:
            print(f"删除集合时出错: {e}")
            return False
        
    except Exception as e:
        print(f"操作失败: {str(e)}")
        return False
       

if __name__ == "__main__":
    success = fix_testpoint_collection()
