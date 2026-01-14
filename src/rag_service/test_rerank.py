#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Rerank文本打分脚本
========================================

功能说明：
- 使用Rerank模型对文本进行相关性打分
- 支持单个查询对多个文本进行评分
- 输入：查询文本 + 待评分文本列表
- 输出：每个文本的相关性分数
"""

import sys
import os
import json
import argparse
from typing import List, Dict, Any, Tuple, Optional
from pathlib import Path

# 添加 TestAgent 根目录到 Python 路径
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# 统一配置加载与服务客户端
from src.generate.utils.config_loader import get_local_embedding_service_config
from src.config.generate_rag_config import RERANK_CONFIG
try:
    from src.rag_service.rag_langchain import LocalEmbeddingServiceClient, get_rag_core_instance
except Exception as e:  # noqa: BLE001
    LocalEmbeddingServiceClient = None
    get_rag_core_instance = None
    _import_err = e


class RerankScorer:
    """仅使用本地/远程 rerank 服务的打分器"""
    
    def __init__(
        self,
        service_url: Optional[str] = None,
        service_model_path: Optional[str] = None,
        batch_size: Optional[int] = None,
        max_length: Optional[int] = None,
    ):
        """
        初始化Rerank打分器（服务模式）
        
        Args:
            service_url: rerank服务URL，未传则读取配置
            service_model_path: 服务端模型路径（可选）
            batch_size: 发送给服务的批大小（可选，默认读配置）
            max_length: 服务端最大长度（可选，默认读配置）
        """
        if LocalEmbeddingServiceClient is None:
            raise ImportError(f"未找到 LocalEmbeddingServiceClient: {_import_err}")
        
        service_config = get_local_embedding_service_config()
        config_url = (service_config.get("url") or "").strip() if isinstance(service_config, dict) else ""
        url = service_url or config_url
        if not url:
            raise ValueError("未配置rerank服务URL，请在config.yml的local_embedding.url中设置或通过--service-url传入")
        
        self.batch_size = batch_size or service_config.get("rerank_batch_size", 8)
        self.max_length = max_length or service_config.get("rerank_max_length", 512)
        self.model_path = service_model_path or service_config.get("rerank_path")
        
        self.client = LocalEmbeddingServiceClient(
            base_url=url,
            rerank_path=self.model_path,
            use_gpu=bool(service_config.get("use_gpu", True)),
            batch_size=self.batch_size,
            max_length=self.max_length,
        )
        print(f"使用rerank服务: url={url}, model={self.model_path or 'default'}")
    

def retrieve_knowledge(query: str, collections: Optional[List[str]], top_k: int) -> List[Dict[str, Any]]:
    """调用 RAG 检索"""
    if get_rag_core_instance is None:
        raise ImportError(f"未找到 RAGCoreService: {_import_err}")
    # 保持检索数与rerank结果一致
    RERANK_CONFIG["top_k_before_rerank"] = max(top_k, 1)
    RERANK_CONFIG["top_k_after_rerank"] = max(top_k, 1)
    rag = get_rag_core_instance()
    # 初始化（幂等）
    if not getattr(rag, "_initialized", False):
        rag.initialize(force_rebuild=False)
    return rag.search_knowledge(query, top_k=top_k, collection_names=collections)


def save_retrieval_results(query: str, collections: Optional[List[str]], results: List[Dict[str, Any]], output_file: str):
    """保存检索结果为 JSON 文件"""
    output_path = Path(output_file)
    payload = {
        "query": query,
        "collections": collections or [],
        "results": []
    }
    for i, item in enumerate(results, 1):
        payload["results"].append({
            "rank": i,
            "text": item.get("content", ""),
            "similarity_score": float(item.get("similarity_score", 0.0)) if item.get("similarity_score") is not None else None,
            "rerank_score": float(item.get("rerank_score", 0.0)) if item.get("rerank_score") is not None else None,
            "metadata": item.get("metadata", {})
        })
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"检索结果已保存到: {output_path}")

    def score_texts(self, query: str, texts: List[str], show_progress: bool = True) -> List[Tuple[str, float]]:
        """
        对文本列表进行打分
        
        Args:
            query: 查询文本
            texts: 待评分的文本列表
            show_progress: 是否显示进度
            
        Returns:
            List[Tuple[str, float]]: [(文本, 分数), ...] 按分数降序排列
        """
        if not texts:
            return []
        
        print(f"\n查询: {query}")
        print(f"待评分文本数量: {len(texts)}")
        
        scores = self.client.rerank(query, texts)
        results = list(zip(texts, scores))
        results.sort(key=lambda x: x[1], reverse=True)
        
        print("评分完成（服务模式）。")
        if results:
            print(f"分数范围: {min(s for _, s in results):.4f} ~ {max(s for _, s in results):.4f}")
        
        return results
    
    def score_single(self, query: str, text: str) -> float:
        """
        对单个文本进行打分
        
        Args:
            query: 查询文本
            text: 待评分文本
            
        Returns:
            float: 相关性分数
        """
        results = self.score_texts(query, [text], show_progress=False)
        return results[0][1] if results else 0.0


def load_texts_from_file(file_path: str) -> List[str]:
    """
    从文件加载文本列表
    
    支持的格式：
    - .txt: 每行一个文本
    - .json: JSON数组 ["text1", "text2", ...] 或对象数组 [{"text": "..."}, ...]
    - .jsonl: 每行一个JSON对象 {"text": "..."}
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        raise FileNotFoundError(f"文件不存在: {file_path}")
    
    texts = []
    
    if file_path.suffix == '.txt':
        # 文本文件：每行一个文本
        with open(file_path, 'r', encoding='utf-8') as f:
            texts = [line.strip() for line in f if line.strip()]
    
    elif file_path.suffix == '.json':
        # JSON文件
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, str):
                        texts.append(item)
                    elif isinstance(item, dict) and 'text' in item:
                        texts.append(item['text'])
                    elif isinstance(item, dict) and 'content' in item:
                        texts.append(item['content'])
            else:
                raise ValueError("JSON文件格式错误，应为数组")
    
    elif file_path.suffix == '.jsonl':
        # JSONL文件：每行一个JSON对象
        with open(file_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        if 'text' in item:
                            texts.append(item['text'])
                        elif 'content' in item:
                            texts.append(item['content'])
    else:
        raise ValueError(f"不支持的文件格式: {file_path.suffix}")
    
    print(f"📂 从文件加载了 {len(texts)} 个文本")
    return texts


def save_results(results: List[Tuple[str, float]], output_file: str, format: str = 'json'):
    """
    保存评分结果
    
    Args:
        results: 评分结果列表
        output_file: 输出文件路径
        format: 输出格式 ('json', 'jsonl', 'txt', 'csv')
    """
    output_path = Path(output_file)
    
    if format == 'json':
        # JSON格式
        output_data = [
            {"rank": i+1, "text": text, "score": float(score)}
            for i, (text, score) in enumerate(results)
        ]
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)
    
    elif format == 'jsonl':
        # JSONL格式
        with open(output_path, 'w', encoding='utf-8') as f:
            for i, (text, score) in enumerate(results):
                item = {"rank": i+1, "text": text, "score": float(score)}
                f.write(json.dumps(item, ensure_ascii=False) + '\n')
    
    elif format == 'txt':
        # 文本格式
        with open(output_path, 'w', encoding='utf-8') as f:
            for i, (text, score) in enumerate(results):
                f.write(f"#{i+1} [分数: {score:.4f}] {text}\n")
    
    elif format == 'csv':
        # CSV格式
        import csv
        with open(output_path, 'w', encoding='utf-8', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['rank', 'score', 'text'])
            for i, (text, score) in enumerate(results):
                writer.writerow([i+1, f"{score:.4f}", text])
    
    else:
        raise ValueError(f"不支持的输出格式: {format}")
    
    print(f"💾 结果已保存到: {output_path}")


def print_results(results: List[Tuple[str, float]], top_k: int = None):
    """
    打印评分结果
    
    Args:
        results: 评分结果列表
        top_k: 只显示前k个结果，None则显示全部
    """
    if top_k:
        results = results[:top_k]
    
    print(f"\n{'='*80}")
    print(f"📊 评分结果（共{len(results)}条）")
    print(f"{'='*80}")
    
    for i, (text, score) in enumerate(results, 1):
        # # 截断过长的文本
        # display_text = text if len(text) <= 100 else text[:97] + "..."
        print(f"\n#{i} [分数: {score:.4f}]")
        print(f"   {text}")
    
    print(f"\n{'='*80}")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='使用Rerank模型对文本进行相关性打分',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  # 基本用法
  python test_rerank.py -q "数据管理" -f texts.txt
  
  # 指定输出文件
  python test_rerank.py -q "用户登录" -f texts.json -o results.json
    
  # 启用检索并输出结果
  python test_rerank.py -q "查询" --retrieve --collections TestDemandListContent_testCaseEval1,TestCase_test_1119 --retrieval-output retrieved.json
        """
    )
    
    parser.add_argument('-q', '--query', type=str, required=True,
                        help='查询文本')
    parser.add_argument('-f', '--file', type=str, required=False,
                        help='输入文本文件路径 (支持 .txt, .json, .jsonl)')
    parser.add_argument('-o', '--output', type=str, default=None,
                        help='输出文件路径（可选）')
    parser.add_argument('--format', type=str, default='json',
                        choices=['json', 'jsonl', 'txt', 'csv'],
                        help='输出格式（默认: json）')
    parser.add_argument('--batch-size', type=int, default=8,
                        help='批处理大小（默认: 8）')
    parser.add_argument('--max-length', type=int, default=512,
                        help='最大序列长度（默认: 512）')
    parser.add_argument('--top-k', type=int, default=None,
                        help='只显示/保存前k个结果（可选）')
    parser.add_argument('--service-url', type=str, default=None,
                        help='rerank服务URL（优先级高于配置文件）')
    parser.add_argument('--service-model-path', type=str, default=None,
                        help='rerank服务模型路径（可选）')
    parser.add_argument('--retrieve', action='store_true',
                        help='启用检索并保存结果')
    parser.add_argument('--collections', type=str, default=None,
                        help='检索集合，逗号分隔（可选）')
    parser.add_argument('--retrieval-top-k', type=int, default=5,
                        help='检索top_k（默认: 5）')
    parser.add_argument('--retrieval-output', type=str, default="retrieval_results.json",
                        help='检索结果输出文件（默认: retrieval_results.json）')
    
    args = parser.parse_args()
    
    try:
        # 评分流程（如果提供了文件）
        if args.file:
            print(f"\n{'='*80}")
            print("开始处理打分...")
            print(f"{'='*80}\n")
            
            texts = load_texts_from_file(args.file)
            
            if not texts:
                print("❌ 没有加载到任何文本")
                return 1
            
            scorer = RerankScorer(
                batch_size=args.batch_size,
                max_length=args.max_length,
                service_url=args.service_url,
                service_model_path=args.service_model_path
            )
            
            results = scorer.score_texts(args.query, texts)
            
            if args.top_k:
                results = results[:args.top_k]
            
            print_results(results, top_k=20)  # 终端最多显示20条
            
            if args.output:
                save_results(results, args.output, format=args.format)
        
        # 检索流程
        if args.retrieve:
            collections = None
            if args.collections:
                collections = [c.strip() for c in args.collections.split(",") if c.strip()]
            print(f"\n{'='*80}")
            print("开始检索...")
            print(f"{'='*80}\n")
            retrieved = retrieve_knowledge(args.query, collections, top_k=args.retrieval_top_k)
            save_retrieval_results(args.query, collections, retrieved, args.retrieval_output)
        
        print(f"\n处理完成！")
        return 0
        
    except Exception as e:
        print(f"\n❌ 错误: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())

