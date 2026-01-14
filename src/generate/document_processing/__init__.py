# Document processing module
# 文档处理模块

from src.generate.document_processing.offline_pipeline import run_offline_pipeline
from src.generate.document_processing.extract_funcPoint import extract_function_points as extract_offline_points
from src.generate.document_processing.chunk import chunk_main
from src.generate.document_processing.doc_parser import parse_doc_structure

__all__ = ['run_offline_pipeline', 'extract_offline_points', 'chunk_main', 'parse_doc_structure']