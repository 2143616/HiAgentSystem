"""
Ali文本分割器

基于self-chatchat的AliTextSplitter实现
使用达摩院的文档语义分割模型进行智能分割
"""

import re
from typing import List

from langchain.text_splitter import CharacterTextSplitter


class AliTextSplitter(CharacterTextSplitter):
    """
    Ali文本分割器
    
    使用达摩院开源的NLP模型进行文档语义分割
    基于 BERT 的文档分割模型，能够理解文档的语义结构
    
    主要特点：
    1. 支持PDF文档的特殊处理
    2. 使用机器学习模型进行语义分割
    3. 适用于中文文档的语义理解
    
    注意：
    需要安装 modelscope[nlp]：pip install "modelscope[nlp]"
    """
    
    def __init__(self, pdf: bool = False, **kwargs):
        """
        初始化Ali文本分割器
        
        Args:
            pdf: 是否为PDF文档，PDF文档需要特殊的格式清理
            **kwargs: 其他参数传递给父类
        """
        super().__init__(**kwargs)
        self.pdf = pdf

    def split_text(self, text: str) -> List[str]:
        """
        使用达摩院的文档语义分割模型进行文本分割
        
        Args:
            text: 输入文本
            
        Returns:
            List[str]: 分割后的文本列表
        
        模型信息：
        - 任务类型: document-segmentation
        - 模型名称: damo/nlp_bert_document-segmentation_chinese-base
        - 论文参考: https://arxiv.org/abs/2107.09278
        
        注意：
        为了兼容低配置GPU，默认使用CPU计算
        如有需要可以修改device参数为显卡ID
        """
        # PDF文档预处理
        if self.pdf:
            text = re.sub(r"\n{3,}", r"\n", text)
            text = re.sub(r"\s", " ", text)
            text = re.sub(r"\n\n", "", text)
        
        try:
            from modelscope.pipelines import pipeline
        except ImportError:
            raise ImportError(
                "Could not import modelscope python package. "
                "Please install modelscope with `pip install modelscope`. "
            )

        # 创建文档分割管道
        # 使用达摩院开源的BERT文档分割模型
        p = pipeline(
            task="document-segmentation",
            model="damo/nlp_bert_document-segmentation_chinese-base",
            device="cpu",  # 使用CPU计算，可根据需要修改为"cuda:0"等
        )
        
        # 执行文档分割
        result = p(documents=text)
        
        # 处理结果
        # 模型输出的结果中，各个段落由\n\t分隔
        sent_list = [i for i in result["text"].split("\n\t") if i]
        
        return sent_list


if __name__ == "__main__":
    """
    测试代码示例
    
    注意：运行此测试需要先安装 modelscope：
    pip install "modelscope[nlp]" -f https://modelscope.oss-cn-beijing.aliyuncs.com/releases/repo.html
    """
    text_splitter = AliTextSplitter(pdf=False)
    
    # 测试文本
    test_text = """中国对外贸易形势报告显示，前10个月，一般贸易进出口19.5万亿元，增长25.1%。

其中，一般贸易出口10.6万亿元，增长25.3%；进口8.9万亿元，增长24.9%。

加工贸易进出口6.8万亿元，增长11.8%。此外，以保税物流方式进出口3.96万亿元，增长27.9%。"""
    
    try:
        chunks = text_splitter.split_text(test_text)
        print("分割结果：")
        for i, chunk in enumerate(chunks, 1):
            print(f"\n=== 段落 {i} ===")
            print(chunk)
            print(f"长度: {len(chunk)} 字符")
    except ImportError as e:
        print(f"错误：{e}")
        print("请先安装 modelscope: pip install 'modelscope[nlp]'")
    except Exception as e:
        print(f"模型加载或运行错误：{e}") 