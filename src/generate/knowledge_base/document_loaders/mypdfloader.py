from langchain_community.document_loaders import PyPDFLoader
from langchain.schema import Document
from pathlib import Path
import tqdm


class RapidOCRPDFLoader(PyPDFLoader):
    """使用 PyPDFLoader 的简化 PDF 加载器，输出格式与 DocX 解析器保持一致"""
    
    def load(self):
        """
        重写load方法，使PDF解析结果格式与DocX解析器保持一致
        
        返回格式：
        [Document(metadata={'source': PosixPath(file_path)}, page_content='合并的文档内容')]
        
        这样可以确保PDF和DocX解析结果的格式完全一致
        """
        # 调用父类的load方法获取原始的 Document 列表
        docs = super().load()
        
        # 使用进度条合并所有页面的内容
        combined_parts = []
        pbar = tqdm.tqdm(total=len(docs), desc="PyPDFLoader page index: 0")
        for i, d in enumerate(docs):
            pbar.set_description(f"PyPDFLoader page index: {i}")
            pbar.refresh()
            combined_parts.append(d.page_content)
            pbar.update(1)
        combined_content = "\n\n".join(combined_parts)
        
        # 创建简化的 metadata，只保留 source 字段，与 DocX 格式保持一致
        simplified_metadata = {
            'source': Path(self.file_path)
        }
        
        # 返回单个Document对象的列表，格式与DocX解析器一致
        return [Document(
            metadata=simplified_metadata,
            page_content=combined_content
        )] 
if __name__ == "__main__":
    current_dir = Path(__file__).parent.parent.parent.parent.parent  # 返回 RAG_workspace_public_copy
    sample_pdf = current_dir / "data" / "raw" / "documents" / "general_knowledge" / "TMMi_Framework_R1.3（中文版）.pdf"
    loader = RapidOCRPDFLoader(file_path=str(sample_pdf))
    docs = loader.load()
    try:
        file_name = Path(sample_pdf).stem
        save_filename = f"pdf_parse_{file_name}.txt"
        save_dir = current_dir / "data" / "temp"
        save_dir.mkdir(parents=True, exist_ok=True)
        save_path = save_dir / save_filename
        with open(save_path, 'w', encoding='utf-8') as f:
            f.write(str(docs))
        print(f"解析结果已保存到: {save_path}")
    except Exception as e:
        print(f"保存失败: {e}")
