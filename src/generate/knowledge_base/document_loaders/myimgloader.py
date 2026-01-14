# 迁移自 chatchat/server/file_rag/document_loaders/myimgloader.py
# 如有依赖未迁移请补充 

class MyImgLoader:
    def __init__(self, path):
        self.path = path
    def load(self):
        # 返回空列表或模拟文档
        return [] 