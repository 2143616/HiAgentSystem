""" 
Word文档加载器
Word文档解析器，支持.doc和.docx格式
支持文本、表格内容的提取和处理
"""

from typing import List
import tqdm
from langchain_community.document_loaders.unstructured import UnstructuredFileLoader


class RapidOCRDocLoader(UnstructuredFileLoader):
    """
    基于RapidOCR的Word文档加载器
    
    继承自UnstructuredFileLoader，专门用于处理Word文档（.docx）
    能够提取文档中的文本内容和表格数据，并生成LangChain Document对象
    
    主要功能：
    1. 解析Word文档的段落文本
    2. 提取表格中的数据
    3. 保持文档结构和格式
    4. 显示处理进度
    
    继承链：
    RapidOCRDocLoader -> UnstructuredFileLoader -> BaseLoader
    """
    def _get_elements(self) -> List:
        """
        重写父类方法，提取Word文档中的所有元素
        
        这是UnstructuredFileLoader的核心方法，负责将文档内容
        解析为unstructured库可以处理的元素列表
        
        Returns:
            List: 包含文档内容的元素列表，用于后续的文档分割和处理
        
        处理流程：
        1. 调用doc2text函数提取文档文本
        2. 使用unstructured库的partition_text进行文本分割
        3. 返回结构化的文档元素
        """
        def doc2text(filepath):
            """
            将Word文档转换为纯文本内容
            
            Args:
                filepath (str): Word文档的文件路径
                
            Returns:
                str: 提取的文本内容，包含段落和表格数据
                
            处理逻辑：
            1. 使用python-docx库解析Word文档
            2. 遍历文档中的所有块级元素（段落和表格）
            3. 提取文本内容并合并为字符串
            4. 显示处理进度条
            """
            # 导入必要的库
            from io import BytesIO
            import numpy as np
            from docx import Document, ImagePart
            from docx.oxml.table import CT_Tbl      # 表格XML对象
            from docx.oxml.text.paragraph import CT_P  # 段落XML对象
            from docx.table import Table, _Cell     # 表格和单元格对象
            from docx.text.paragraph import Paragraph  # 段落对象
            # 使用python-docx加载Word文档
            doc = Document(filepath)
            resp = ""  # 存储提取的文本内容
            def iter_block_items(parent):
                """
                迭代文档中的所有块级元素（段落和表格）
                
                这是一个递归函数，能够遍历Word文档的完整结构
                包括嵌套在表格单元格中的段落和表格
                
                Args:
                    parent: 父级元素，可以是Document或_Cell对象
                    
                Yields:
                    Union[Paragraph, Table]: 段落或表格对象
                    
                支持的结构：
                - 文档级别的段落和表格
                - 表格单元格中的段落
                - 嵌套表格结构
                """
                from docx.document import Document
                
                # 根据父级元素类型获取XML元素
                if isinstance(parent, Document):
                    # 如果是文档对象，获取文档主体
                    parent_elm = parent.element.body
                elif isinstance(parent, _Cell):
                    # 如果是表格单元格，获取单元格的XML元素
                    parent_elm = parent._tc
                else:
                    # 不支持的父级元素类型
                    raise ValueError("RapidOCRDocLoader parse fail")
                # 遍历所有子元素
                for child in parent_elm.iterchildren():
                    if isinstance(child, CT_P):
                        # 如果是段落XML元素，创建Paragraph对象
                        yield Paragraph(child, parent)
                    elif isinstance(child, CT_Tbl):
                        # 如果是表格XML元素，创建Table对象
                        yield Table(child, parent)
            # 创建进度条，显示文档处理进度
            # 总数 = 段落数 + 表格数
            b_unit = tqdm.tqdm(
                total=len(doc.paragraphs) + len(doc.tables),
                desc="RapidOCRDocLoader block index: 0",
            )
            # 遍历文档中的所有块级元素
            for i, block in enumerate(iter_block_items(doc)):
                # 更新进度条描述
                b_unit.set_description("RapidOCRDocLoader block index: {}".format(i))
                b_unit.refresh()
                
                if isinstance(block, Paragraph):
                    # 处理段落：提取文本内容
                    resp += block.text.strip() + "\n"
                elif isinstance(block, Table):
                    # 处理表格：遍历所有行和列
                    for row in block.rows:
                        for cell in row.cells:
                            # 提取每个单元格中所有段落的文本
                            for paragraph in cell.paragraphs:
                                resp += paragraph.text.strip() + "\n"
                
                # 更新进度条
                b_unit.update(1)
            # 返回提取的完整文本内容
            return resp
        # 调用doc2text函数提取Word文档的文本内容
        text = doc2text(self.file_path)
        
        # 使用unstructured库对文本进行分割和结构化处理
        from unstructured.partition.text import partition_text
        return partition_text(text=text, **self.unstructured_kwargs) 

# 测试代码示例
if __name__ == "__main__":
    """
    使用示例：加载并解析Word文档
    
    这个示例展示了如何使用RapidOCRDocLoader：
    1. 创建加载器实例
    2. 调用load()方法解析文档
    3. 获取Document对象列表
    """
    # 指定要处理的Word文档路径
    import os
    from pathlib import Path
    current_dir = Path(__file__).parent.parent.parent.parent.parent  # 返回RAG_workspace_public_copy
    # print("当前目录：", current_dir)
    path1 = current_dir / "data" / "raw" / "documents" / "general_knowledge" / "外汇概念.doc"
    
    # 创建文档加载器实例
    loader = RapidOCRDocLoader(file_path=path1)
    
    # 加载并解析文档，返回LangChain Document对象列表
    docs = loader.load()
    
    # 打印解析结果
    # print(docs)

    # 保存解析结果到临时文件夹/data/temp
    try:
        # 提取文件名（不含扩展名）
        file_name = Path(path1).stem
        save_filename = f"doc_parse_{file_name}.txt"
        
        # 构造保存路径
        save_dir = current_dir / "data" / "temp"
        save_dir.mkdir(parents=True, exist_ok=True)
        save_path = save_dir / save_filename
        # print("保存路径: ", save_path)
        # 提取docs内容并保存
        # content = "\n\n".join([doc.page_content for doc in docs])
        with open(save_path, 'w', encoding='utf-8') as f:
            f.write(str(docs))
            # f.write(content)
        print(f"解析结果已保存到: {save_path}")
    except Exception as e:
        print(f"保存失败: {e}")
