"""
通用知识处理器

负责处理通用知识文档的加载、分割和预处理
支持多种文档格式，使用优化的中文文本分割器
"""

import os
from pathlib import Path
import argparse
from typing import List, Dict, Any, Optional
import shutil
import subprocess

from langchain.schema import Document

# 导入文档加载器 - 修复相对导入问题
import sys
import os
from pathlib import Path
import argparse
from typing import List, Dict, Any, Optional
import shutil
import subprocess

from langchain.schema import Document

# 统一使用包导入，无需修改sys.path

from src.log_set import LogManager
import logging

from src.generate.utils.path_utils import GENERAL_KNOWLEDGE_DIR

# 导入数据脱敏工具
DataDesensitizer = None
try:
    from src.data_desensitization.data_desensi import DataDesensitizer  # 若无该包可继续忽略
except Exception:
    pass

from src.generate.knowledge_base.document_loaders.mydocloader import RapidOCRDocLoader
from src.generate.knowledge_base.document_loaders.mypptloader import RapidOCRPPTLoader
from src.generate.knowledge_base.document_loaders.mypdfloader import RapidOCRPDFLoader

# 导入文本分割器
from src.generate.knowledge_base.text_splitter.chinese_recursive_text_splitter import ChineseRecursiveTextSplitter
from src.generate.knowledge_base.text_splitter.zh_title_enhance import zh_title_enhance


class GeneralKnowledgeProcessor:
    """
    通用知识处理器
    
    主要功能：
    1. 批量加载通用知识文档
    2. 使用中文优化的文本分割器进行分割
    3. 应用标题增强处理
    4. 生成用于向量化的Document对象
    """
    
    def __init__(
        self, 
        chunk_size: int = 200,
        chunk_overlap: int = 20,
        enable_title_enhance: bool = True,
        enable_desensitization: bool = False
    ):
        """
        初始化处理器
        
        Args:
            chunk_size: 文本块大小
            chunk_overlap: 文本块重叠大小
            enable_title_enhance: 是否启用标题增强
            enable_desensitization: 是否启用数据脱敏
        """
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.enable_title_enhance = enable_title_enhance
        self.enable_desensitization = enable_desensitization
        
        # 初始化数据脱敏器（如果启用且可用）
        self.desensitizer = None
        if enable_desensitization and DataDesensitizer is not None:
            try:
                self.desensitizer = DataDesensitizer()
            except Exception as e:
                pass  # 在__init__中还不能使用logger
        
        # 初始化日志系统
        self.logger = LogManager.get_logger(self.__class__.__name__)
        self.logger.info("GeneralKnowledgeProcessor 模块初始化...")
        
        # 初始化文本分割器
        self.text_splitter = ChineseRecursiveTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            keep_separator=True,
            is_separator_regex=True
        )
        
        # 支持的文件格式
        self.supported_formats = {
            '.docx': RapidOCRDocLoader,
            '.pdf': RapidOCRPDFLoader,
            '.doc': RapidOCRDocLoader,
            # '.pptx': RapidOCRPPTLoader,
            # '.ppt': RapidOCRPPTLoader
        }
        
        # 初始化数据脱敏器（如果启用且可用）
        if enable_desensitization and DataDesensitizer is not None:
            try:
                self.desensitizer = DataDesensitizer()
                self.logger.info("数据脱敏器初始化成功")
            except Exception as e:
                self.logger.warning(f"数据脱敏器初始化失败: {e}")
        elif enable_desensitization:
            self.logger.warning("启用了数据脱敏功能，但未找到数据脱敏模块")
        
        self.logger.info(f"通用知识处理器初始化完成 - chunk_size: {chunk_size}, chunk_overlap: {chunk_overlap}, desensitization: {enable_desensitization}")
    
    def _desensitize_content(self, content: str) -> str:
        """
        对内容进行脱敏处理
        
        Args:
            content: 原始内容
            
        Returns:
            str: 脱敏后的内容
        """
        if not self.enable_desensitization or not self.desensitizer:
            return content
        
        try:
            desensitized_content = self.desensitizer.desensitize_text(content)
            self.logger.debug("内容脱敏处理完成")
            return desensitized_content
        except Exception as e:
            self.logger.warning(f"内容脱敏处理失败: {e}，返回原始内容")
            return content
    
    def _desensitize_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """
        对元数据进行脱敏处理
        
        Args:
            metadata: 原始元数据
            
        Returns:
            Dict[str, Any]: 脱敏后的元数据
        """
        if not self.enable_desensitization or not self.desensitizer:
            return metadata
        
        try:
            desensitized_metadata = self.desensitizer.desensitize_dict(metadata)
            self.logger.debug("元数据脱敏处理完成")
            return desensitized_metadata
        except Exception as e:
            self.logger.warning(f"元数据脱敏处理失败: {e}，返回原始元数据")
            return metadata
    
    def load_documents_from_directory(self, directory_path: str) -> List[Document]:
        """
        从目录批量加载文档
        
        Args:
            directory_path: 文档目录路径
            
        Returns:
            List[Document]: 加载的文档列表
        """
        directory = Path(directory_path)
        if not directory.exists():
            raise FileNotFoundError(f"目录不存在: {directory_path}")
        
        all_documents = []
        
        # 遍历目录中的所有文件
        for file_path in directory.rglob('*'):
            if file_path.is_file() and file_path.suffix.lower() in self.supported_formats:
                try:
                    self.logger.info(f"正在加载文档: {file_path}")
                    docs = self.load_single_document(str(file_path))
                    all_documents.extend(docs)
                    self.logger.info(f"成功加载文档: {file_path}, 生成 {len(docs)} 个文档块")
                except Exception as e:
                    self.logger.error(f"加载文档失败: {file_path}, 错误: {e}")
        
        self.logger.info(f"目录加载完成，共加载 {len(all_documents)} 个文档块")
        return all_documents
    
    def load_single_document(self, file_path: str) -> List[Document]:
        """
        加载单个文档
        
        Args:
            file_path: 文档文件路径
            
        Returns:
            List[Document]: 分割后的文档块列表
        """
        file_path_obj = Path(file_path)
        original_file_path = file_path_obj
        converted_temp = False
        temp_converted_path: Optional[Path] = None
        if not file_path_obj.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")
        
        # 获取文件扩展名并选择对应的加载器
        file_extension = file_path_obj.suffix.lower()
        if file_extension not in self.supported_formats:
            raise ValueError(f"不支持的文件格式: {file_extension}")
        
        # 若为 .doc，先转换为 .docx 再继续（依赖 libreoffice/soffice）
        if file_extension == '.doc':
            soffice = shutil.which('soffice') or shutil.which('libreoffice')
            if not soffice:
                raise RuntimeError('缺少转换工具: 未找到 libreoffice/soffice，请安装后再试')
            try:
                out_dir = file_path_obj.parent.resolve()
                cmd = [
                    soffice,
                    '--headless',
                    '--convert-to', 'docx',
                    '--outdir', str(out_dir),
                    str(file_path_obj)
                ]
                result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                if result.returncode != 0:
                    err_msg = result.stderr.decode(errors='ignore') or result.stdout.decode(errors='ignore')
                    raise RuntimeError(f'.doc 转换失败: {err_msg}')
                converted = file_path_obj.with_suffix('.docx')
                if not converted.exists():
                    raise RuntimeError('转换后文件未找到')
                self.logger.info('生成临时文件 %s', str(converted))
                file_path_obj = converted
                file_extension = '.docx'
                converted_temp = True
                temp_converted_path = converted
                self.logger.info('已将 .doc 转换为 .docx: %s', str(file_path_obj))
            except subprocess.TimeoutExpired:
                raise RuntimeError('.doc 转换超时')
        
        loader_class = self.supported_formats[file_extension]
        loader = loader_class(file_path=str(file_path_obj))
        try:
            # 加载原始文档
            raw_documents = loader.load()
            
            # 分割文档
            split_documents = []
            for doc in raw_documents:
                # 如果启用了脱敏，先对内容进行脱敏处理
                if self.enable_desensitization and self.desensitizer:
                    doc.page_content = self._desensitize_content(doc.page_content)
                    doc.metadata = self._desensitize_metadata(doc.metadata)
                
                # 使用中文递归分割器
                chunks = self.text_splitter.split_text(doc.page_content)
                
                for i, chunk in enumerate(chunks):
                    # 如果启用了脱敏，对每个chunk也进行脱敏处理
                    if self.enable_desensitization and self.desensitizer:
                        chunk = self._desensitize_content(chunk)
                    
                    # 创建新的Document对象，保持原有元数据
                    new_doc = Document(
                        page_content=chunk,
                        metadata={
                            **doc.metadata,
                            'source_file': str(original_file_path),
                            'chunk_index': i,
                            'chunk_size': len(chunk),
                            'document_type': 'general_knowledge'
                        }
                    )
                    split_documents.append(new_doc)
            
            # 应用标题增强（如果启用）
            if self.enable_title_enhance:
                split_documents = zh_title_enhance(split_documents)
            
            return split_documents
        except Exception as e:
            # 针对个别 .docx 提示 "File is not a zip file" 的文件，使用 python-docx 兜底解析文本
            msg = str(e)
            if file_extension == '.docx' and 'zip file' in msg.lower():
                try:
                    from docx import Document as _DocxDocument
                    docx_obj = _DocxDocument(str(file_path_obj))
                    text_parts = []
                    for p in docx_obj.paragraphs:
                        if p.text:
                            text_parts.append(p.text)
                    fallback_text = "\n".join(text_parts).strip()
                    if not fallback_text:
                        raise
                    # 直接走分割
                    chunks = self.text_splitter.split_text(fallback_text)
                    split_documents = []
                    for i, chunk in enumerate(chunks):
                        new_doc = Document(
                            page_content=chunk,
                            metadata={
                                'source_file': str(original_file_path),
                                'chunk_index': i,
                                'chunk_size': len(chunk),
                                'document_type': 'general_knowledge'
                            }
                        )
                        split_documents.append(new_doc)
                    if self.enable_title_enhance:
                        split_documents = zh_title_enhance(split_documents)
                    self.logger.info(f"使用python-docx解析成功: {file_path_obj}")
                    return split_documents
                except Exception as e2:
                    self.logger.error(f"python-docx兜底解析失败: {file_path_obj}, 错误: {e2}")
                    raise
            # 其他异常继续抛出
            raise
        finally:
            # 清理临时转换文件
            if (
                converted_temp 
                and temp_converted_path 
                and temp_converted_path.exists() 
                and temp_converted_path.suffix.lower() == '.docx'
            ):
                try:
                    os.remove(temp_converted_path)
                    self.logger.info('删除临时文件 %s', str(temp_converted_path))
                except Exception as e:
                    self.logger.warning('删除临时 .docx 失败: %s', str(e))
    
    def process_general_knowledge_directory(self, general_knowledge_dir: Optional[str] = None) -> List[Document]:
        """
        处理通用知识目录
        
        Args:
            general_knowledge_dir: 通用知识目录路径，如果为None则使用默认配置路径
            
        Returns:
            List[Document]: 处理后的所有文档块
        """
        if general_knowledge_dir is None:
            # 使用配置文件中的默认路径
            general_knowledge_dir = str(GENERAL_KNOWLEDGE_DIR)
        
        general_knowledge_path = Path(general_knowledge_dir)
        
        self.logger.info(f"开始处理通用知识目录: {general_knowledge_path}")
        
        if not general_knowledge_path.exists():
            raise FileNotFoundError(f"通用知识目录不存在: {general_knowledge_path}")
        
        documents = self.load_documents_from_directory(str(general_knowledge_path))
        
        self.logger.info(f"通用知识处理完成，共生成 {len(documents)} 个文档块")
        return documents


if __name__ == "__main__":
    """
    测试代码示例 / 命令行入口
    - 不带参数：批处理默认目录
    - --file <path>：处理单个文件（支持 .doc/.docx/.pdf）
    """
    parser = argparse.ArgumentParser(description="GeneralKnowledgeProcessor CLI")
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="单个文件的绝对路径，若不提供则处理默认目录"
    )
    args = parser.parse_args()

    processor = GeneralKnowledgeProcessor(
        chunk_size=200,
        chunk_overlap=20,
        enable_title_enhance=True
    )

    try:
        if args.file:
            documents = processor.load_single_document(args.file)
        else:
            documents = processor.process_general_knowledge_directory()

        print(f"\n=== 处理结果统计 ===")
        print(f"总文档块数: {len(documents)}")

        # 显示前3个文档块作为示例
        print(f"\n=== 前3个文档块预览 ===")
        for i, doc in enumerate(documents[:3], 1):
            print(f"\n--- 文档块 {i} ---")
            print(f"来源: {doc.metadata.get('source_file', 'Unknown')}")
            print(f"长度: {doc.metadata.get('chunk_size', 0)} 字符")
            print(f"内容预览: {doc.page_content[:100]}...")
            if 'related_title' in doc.metadata:
                print(f"相关标题: {doc.metadata['related_title']}")

    except Exception as e:
        print(f"处理失败: {e}")