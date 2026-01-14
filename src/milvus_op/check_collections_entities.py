#!/usr/bin/env python3
"""
检查各集合的实际实体数量和内容
"""

import sys
import os
# sys.path.append(os.path.join(os.path.dirname(__file__), 'database'))

from src.milvus_op.milvus_opreation import Milvus_Collection_Opreation
from pymilvus import connections, Collection, MilvusClient
import json

def create_milvus_ops_with_http_client():
    """创建配置化的数据库操作实例，使用HTTP客户端"""
    # 保存原始的初始化方法
    original_init = Milvus_Collection_Opreation.__init__
    
    def patched_init(self_ops):
        """补丁化的初始化方法，使用HTTP客户端"""
        try:
            # 构建连接参数
            uri = "http://192.168.0.80:19530"
            token = "root:nlpteam666."
            
            # 创建MilvusClient连接
            self_ops.client = MilvusClient(uri=uri, token=token)
            
            # 切换到指定数据库
            self_ops.client.use_database("TestAgent")
            
            print(f"数据库连接成功: {uri}")
            
        except Exception as e:
            print(f"数据库连接失败: {str(e)}")
    
    # 执行monkey patching
    Milvus_Collection_Opreation.__init__ = patched_init
    ops = Milvus_Collection_Opreation()
    Milvus_Collection_Opreation.__init__ = original_init
    
    return ops

def check_collections_entities():
    """检查各集合的实际实体数量和内容"""
    
    # 直接创建HTTP客户端，不依赖数据库操作类
    try:
        # 创建HTTP客户端
        uri = "http://192.168.0.80:19530"
        token = "root:nlpteam666."
        
        print(f"正在连接到Milvus: {uri}")
        client = MilvusClient(uri=uri, token=token)
        
        # 切换到指定数据库
        client.use_database("TestAgent")
        print(" 连接成功，已切换到TestAgent数据库")
        
    except Exception as e:
        print(f" 连接失败: {e}")
        return
    
    # 同时创建gRPC连接（用于获取实体数量）
    grpc_connection = None
    try:
        connections.connect(
            alias="check_connection",
            host="192.168.0.80",
            port=19530,
            user="root",
            password="nlpteam666."
        )
        
        # 切换到正确的数据库
        from pymilvus import db
        db.using_database("TestAgent", using="check_connection")
        print(" gRPC连接也已建立（用于统计）")
        grpc_connection = True
        
    except Exception as e:
        print(f" gRPC连接失败，将跳过实体数量统计: {e}")
        grpc_connection = None
    
    # 检查所有相关集合
    all_collections = ["TestPoint_new", "TestDemandListContent_new", "TestCase_new", "TestStep_new"]
    
    print("\n=== 集合实体数量检查 ===\n")
    
    for collection_name in all_collections:
        print(f"集合: {collection_name}")
        
        try:
            # 检查集合是否存在（使用HTTP客户端）
            if client.has_collection(collection_name):
                print(f"  ✓ 存在")
                
                # 获取集合信息
                try:
                    collection_info = client.describe_collection(collection_name)
                    print(f"   字段数量: {len(collection_info['fields'])}")
                except Exception as e:
                    print(f"   获取集合信息失败: {e}")
                
                # 获取实体数量
                entity_count = 0
                try:
                    # 尝试使用gRPC获取精确数量
                    if grpc_connection:
                        collection = Collection(collection_name, using="check_connection")
                        collection.load()
                        entity_count = collection.num_entities
                        print(f"   实体数量: {entity_count}")
                    else:
                        # 使用HTTP客户端估算
                        try:
                            stats = client.get_collection_stats(collection_name=collection_name)
                            if stats and 'row_count' in stats:
                                entity_count = int(stats['row_count'])
                                print(f"   实体数量: {entity_count} (HTTP估算)")
                            else:
                                print(f"   无法获取实体数量统计")
                        except Exception as stats_e:
                            print(f"   获取统计失败: {stats_e}")
                    
                except Exception as e:
                    print(f"  ✗ 获取实体数量失败: {e}")
                
                # 检查集合中的实际数据
                if entity_count > 0:
                    check_collection_data(collection_name, client, entity_count)
                
            else:
                print(f"   不存在")
                
        except Exception as e:
            print(f"   检查失败: {e}")
        
        print()

def check_collection_data(collection_name: str, client, entity_count: int):
    """检查集合中的实际数据"""
    try:
        print(f"  - 检查集合数据...")
        
        # 新版集合只有meta_data字段，没有text字段
        output_fields = ["meta_data"]
        if collection_name == "TestDemandListContent_new":
            output_fields.append("demand_list_id")
        
        # 查询数据（使用空的过滤条件查询所有数据）
        try:
            results = client.query(
                collection_name=collection_name,
                filter_="",  # 空过滤条件，查询所有数据
                output_fields=output_fields,
                limit=min(50, entity_count)  # 只查询前50条
            )
        except Exception as query_error:
            print(f"  ✗ 标准查询失败: {query_error}")
            # 尝试备用查询方法
            try:
                results = client.query(
                    collection_name=collection_name,
                    filter_="id > 0",  # 使用更简单的过滤条件
                    output_fields=output_fields,
                    limit=min(50, entity_count)
                )
            except Exception as backup_error:
                print(f"  ✗ 备用查询也失败: {backup_error}")
                return
        
        print(f"  - 查询到 {len(results)} 条数据")
        
        # 显示前几条数据的详细信息
        source_types = set()
        sources = set()
        
        for i, result in enumerate(results[:5]):  # 只显示前5条
            meta_data = result.get("meta_data", {})
            
            # 从meta_data重构文本内容（根据source_type）
            text = ""
            if isinstance(meta_data, dict):
                source_type = meta_data.get("source_type", "unknown")
                
                if source_type == "demand_chunks":
                    # 需求文档分块
                    text = meta_data.get("content", "")
                elif source_type == "testcase":
                    # 测试用例
                    testpoint_name = meta_data.get("testpoint_name", "")
                    case_name = meta_data.get("case_name", "")
                    case_type = meta_data.get("case_type", "")
                    parts = []
                    if testpoint_name:
                        parts.append(f"测试点名称：{testpoint_name}")
                    if case_name:
                        parts.append(f"用例名称：{case_name}")
                    if case_type:
                        parts.append(f"用例类型：{case_type}")
                    text = " | ".join(parts)
                elif source_type == "teststep":
                    # 测试步骤
                    testpoint_name = meta_data.get("testpoint_name", "")
                    case_name = meta_data.get("case_name", "")
                    step_name = meta_data.get("step_name", "")
                    step_description = meta_data.get("step_description", "")
                    step_result = meta_data.get("step_result", "")
                    parts = []
                    if testpoint_name:
                        parts.append(f"测试点名称：{testpoint_name}")
                    if case_name:
                        parts.append(f"用例名称：{case_name}")
                    if step_name:
                        parts.append(f"步骤名称：{step_name}")
                    if step_description:
                        parts.append(f"步骤描述：{step_description}")
                    if step_result:
                        parts.append(f"预期结果：{step_result}")
                    text = " | ".join(parts)
                else:
                    # 默认情况（如Excel测试点）
                    testpoint_name = meta_data.get("testpoint_name", "")
                    testpoint_category = meta_data.get("testpoint_category", "")
                    parts = []
                    if testpoint_name:
                        parts.append(f"测试点名称：{testpoint_name}")
                    if testpoint_category:
                        parts.append(f"测试点目录：{testpoint_category}")
                    text = " | ".join(parts)
            else:
                source_type = "unknown"
                text = "无法解析meta_data"
            
            source = meta_data.get("source", "unknown") if isinstance(meta_data, dict) else "unknown"
            
            source_types.add(source_type)
            sources.add(source)
            
            print(f"    数据{i+1}:")
            print(f"      source_type={source_type}")
            print(f"      source={source}")
            print(f"      text={text[:100]}..." if text and len(text) > 100 else f"      text={text}")
            
            # 只显示关键的metadata字段
            if isinstance(meta_data, dict):
                key_fields = ["source_type", "source", "row_id"]
                if collection_name == "TestCase_new":
                    key_fields.extend(["case_name", "case_type"])
                elif collection_name == "TestStep_new":
                    key_fields.extend(["step_name", "step_description", "step_result"])
                elif collection_name == "TestDemandListContent_new":
                    key_fields.extend(["demand_list_id", "demand_name"])
                
                filtered_meta = {k: v for k, v in meta_data.items() if k in key_fields}
                print(f"      key_metadata={filtered_meta}")
            else:
                print(f"      meta_data={meta_data}")
            print()
        
        print(f"  - 发现的source_type: {list(source_types)}")
        print(f"  - 数据来源: {list(sources)}")
        
        # 统计不同source_type的数量
        source_type_counts = {}
        for result in results:
            meta_data = result.get("meta_data", {})
            source_type = meta_data.get("source_type", "unknown") if isinstance(meta_data, dict) else "unknown"
            source_type_counts[source_type] = source_type_counts.get(source_type, 0) + 1
        
        print(f"  - source_type统计: {source_type_counts}")
        
        # # 如果是TestPoint_new集合，检查重复数据
        # if collection_name == "TestPoint_new" and len(results) > 0:
        #     check_duplicate_testpoints_in_results(results)
        
    except Exception as e:
        print(f"   检查集合数据失败: {e}")

def check_duplicate_testpoints_in_results(results):
    """检查结果中的重复TestPoint数据"""
    try:
        print(f"  - 检查重复数据...")
        
        from collections import Counter
        
        # 按文本内容统计
        text_counter = Counter()
        source_row_counter = Counter()
        
        for result in results:
            # 从meta_data重构文本内容
            meta_data = result.get("meta_data", {})
            text = ""
            
            if isinstance(meta_data, dict):
                # 重构文本内容（简化版本）
                testpoint_name = meta_data.get("testpoint_name", "")
                testpoint_category = meta_data.get("testpoint_category", "")
                if testpoint_name:
                    text = f"测试点名称：{testpoint_name}"
                    if testpoint_category:
                        text += f" | 测试点目录：{testpoint_category}"
            
            # 统计文本重复
            if text:
                text_counter[text] += 1
            
            # 统计source+row_id重复
            if isinstance(meta_data, dict):
                source = meta_data.get("source", "")
                row_id = meta_data.get("row_id", "")
                if source and str(row_id):
                    source_row_counter[f"{source}:row_{row_id}"] += 1
        
        # 检查重复
        duplicate_texts = {text: count for text, count in text_counter.items() if count > 1}
        duplicate_source_rows = {key: count for key, count in source_row_counter.items() if count > 1}
        
        if duplicate_texts:
            print(f"  ⚠️ 发现 {len(duplicate_texts)} 个重复文本")
            for text, count in list(duplicate_texts.items())[:3]:
                print(f"    重复{count}次: {text[:50]}...")
        
        if duplicate_source_rows:
            print(f"  ⚠️ 发现 {len(duplicate_source_rows)} 个重复的source+row_id")
            for key, count in list(duplicate_source_rows.items())[:3]:
                print(f"    重复{count}次: {key}")
        
        if not duplicate_texts and not duplicate_source_rows:
            print(f"   在前{len(results)}条数据中未发现重复")
            
    except Exception as e:
        print(f"   检查重复数据失败: {e}")

if __name__ == "__main__":
    check_collections_entities()
