# 通用知识处理模块

这个模块专门用于处理通用知识的文档加载、分割、向量化和存储，与测试点生成等业务特定的RAG流程独立。

## 🔄 重构优化 (最新版本)

**核心改进**：直接复用 `rag_langchain.py` 的核心组件和方法，避免代码重复，确保与主RAG系统完全一致。

**技术亮点**：
- ✅ **零重复**：完全消除代码重复，直接导入并复用现有方法
- ✅ **高一致性**：与主RAG系统使用完全相同的存储机制
- ✅ **轻维护**：减少维护负担，修复主系统bug时自动同步
- ✅ **高性能**：复用成熟的去重、数据检查等优化逻辑

## 模块结构

```
general_knowledge/
├── __init__.py                 # 模块初始化
├── general_kb_processor.py     # 文档处理器
├── general_kb_storage.py       # 向量库存储
├── run_general_kb.py          # 一键运行脚本
└── README.md                  # 使用说明
```

## 主要功能

### 1. 文档处理 (GeneralKnowledgeProcessor)
- 支持多种文档格式：.docx, .doc, .pptx, .ppt
- 使用中文优化的递归文本分割器
- 支持标题增强处理
- 批量处理目录中的所有文档

### 2. 向量库存储 (GeneralKnowledgeStorage) - 🔄 重构版本
- **复用架构**：直接复用 `rag_langchain.py` 的 `TestPointRAG` 和 `CustomOllamaEmbeddings`
- **存储方式**：使用与主RAG系统完全相同的插入逻辑和字段结构
- **去重机制**：复用成熟的智能去重算法
- **连接管理**：复用 monkey patching 技术，确保连接配置一致
- **独立collection**：使用独立的向量库collection，不影响其他知识库
- **性能优化**：自动跳过已有足够数据的collection，支持增量更新

### 3. 一键运行脚本 (run_general_kb.py)
- 命令行界面
- 可配置参数
- 详细的处理日志

## 使用方法

### 方法1：使用一键脚本（推荐）

```bash
# 基本使用
cd /path/to/RAG_workspace_public_copy
python src/rag/knowledge_base/general_knowledge/run_general_kb.py

# 自定义参数
python src/rag/knowledge_base/general_knowledge/run_general_kb.py \
    --chunk-size 500 \
    --chunk-overlap 50 \
    --collection-name my_general_kb \
    --general-knowledge-dir /path/to/custom/general_knowledge \
    --rebuild \
    --verbose

# 查看帮助
python src/rag/knowledge_base/general_knowledge/run_general_kb.py --help
```

### 方法2：编程接口 - 🔄 重构版本

```python
from src.rag.knowledge_base.general_knowledge import (
    GeneralKnowledgeProcessor, 
    GeneralKnowledgeStorage,
    process_and_store_general_knowledge
)

# 一键处理和存储（重构版本 - 复用RAG组件）
result = process_and_store_general_knowledge(
    chunk_size=200,  # 优化后的默认参数
    chunk_overlap=20,
    collection_name="TestKnowledge",  # 与主系统一致的命名
    general_knowledge_dir="/path/to/custom/general_knowledge",  # 自定义路径
    rebuild=True
)

# 或者分步骤处理
# 1. 处理文档
processor = GeneralKnowledgeProcessor(chunk_size=200)
documents = processor.process_general_knowledge_directory("/path/to/custom/general_knowledge")

# 2. 存储到向量库（重构版本 - 直接复用RAG插入方法）
storage = GeneralKnowledgeStorage(collection_name="TestKnowledge")
result = storage.store_documents(documents)  # 内部复用 rag_langchain.py 的方法

# 3. 检索（保持原有接口）
similar_docs = storage.search_similar_documents("银行承兑汇票", k=5)
```

**重构优势**：
- 🔄 存储逻辑与 `rag_langchain.py` 完全一致
- ⚡ 自动复用成熟的去重和数据检查机制
- 🛡️ 减少代码维护，提高稳定性

## 配置说明

### 文本分割参数
- `chunk_size`: 文本块大小，默认200，建议200-500
- `chunk_overlap`: 文本块重叠，默认20，建议chunk_size的10-20%

### 向量库参数  
- `collection_name`: collection名称，默认"TestKnowledge"
- `rebuild`: 是否重建collection，首次运行建议设为True

### 路径配置
- `general_knowledge_dir`: 通用知识目录路径，默认从配置文件读取

通用知识目录路径默认配置在 `utils/path_utils.py` 文件中的 `GENERAL_KNOWLEDGE_DIR` 变量中，当前默认值为：
```
data/raw/documents/general_knowledge/
```

如果需要修改默认路径，可以：
1. 修改 `utils/path_utils.py` 文件中的 `GENERAL_KNOWLEDGE_DIR` 变量
2. 在运行脚本时使用 `--general-knowledge-dir` 参数指定自定义路径

### 支持的文档格式
- Microsoft Word: .docx, .doc
- Microsoft PowerPoint: .pptx, .ppt

## 目录结构要求

脚本会自动处理以下目录中的文档：
```
data/raw/documents/general_knowledge/
├── AB柜面常见业务20140725.docx
├── TMMi_Framework_R1.3（中文版）.pdf
├── 商票系统业务知识01（自己积累）.docx
├── 外汇概念.doc
└── ...其他文档
```

## 依赖要求

确保已安装以下依赖：
- langchain
- langchain-milvus  
- python-docx
- python-pptx
- pymilvus
- tqdm

**重构版本额外说明**：
- 📦 **无新增依赖**：重构版本完全复用现有依赖，无需额外安装
- 🔗 **依赖共享**：与 `rag_langchain.py` 共享相同的依赖环境
- ⚡ **向后兼容**：保持原有API接口不变，平滑升级

## 日志和监控

- 日志文件：`logs/general_kb.log`
- 支持详细模式：`--verbose`
- 处理进度条显示

## 注意事项

### 🔄 重构版本要点
1. **复用架构**：此模块现在直接复用 `rag_langchain.py` 的核心组件，确保一致性
2. **独立存储**：虽然复用核心方法，但仍使用独立的collection，不会影响其他知识库
3. **连接一致**：与主RAG系统使用相同的Milvus连接配置和参数
4. **自动优化**：继承主系统的去重、数据检查等优化机制

### 通用要点
1. **性能**：大量文档处理可能需要较长时间，建议分批处理
2. **存储**：确保Milvus服务正常运行且有足够存储空间
3. **配置**：embedding和数据库配置需与主RAG系统保持一致

## 故障排除

### 常见问题

1. **文档加载失败**
   - 检查文档格式是否支持
   - 确认文档未损坏

2. **向量库连接失败**
   - 检查Milvus服务状态
   - 验证连接配置（现在与主RAG系统共享配置）
   - 确保 `config.yml` 中的数据库配置正确

3. **内存不足**
   - 减小chunk_size
   - 分批处理文档

### 调试技巧

使用verbose模式获取详细日志：
```bash
python run_general_kb.py --verbose
```

检查collection状态：
```python
storage = GeneralKnowledgeStorage()
stats = storage.get_collection_stats()
print(stats)
```

## 🔄 重构版本技术细节

### 核心架构变化

**重构前**：
```python
# 独立实现所有逻辑
class GeneralKnowledgeStorage:
    def store_documents(self, documents):
        # 重新实现插入逻辑
        # 重新实现去重逻辑
        # 重新实现数据检查
        pass
```

**重构后**：
```python
# 直接复用RAG核心组件
from rag_langchain import TestPointRAG, CustomOllamaEmbeddings

class GeneralKnowledgeStorage:
    def _insert_documents_using_rag_method(self, documents):
        # 创建临时RAG实例
        temp_rag = TestPointRAG()
        temp_rag.embeddings = self.embeddings
        temp_rag.milvus_ops = self.milvus_ops
        
        # 直接复用RAG的方法
        return rag_instance._collection_has_sufficient_data(collection_name)
        return rag_instance.milvus_ops.create_entity(collection_name, entities)
```

### 复用的核心组件

| 组件 | 复用方式 | 好处 |
|------|----------|------|
| `CustomOllamaEmbeddings` | 直接导入 | 统一embedding生成 |
| `_collection_has_sufficient_data` | 调用RAG方法 | 智能数据检查 |
| `milvus_ops.create_entity` | 复用插入接口 | 一致的存储格式 |
| monkey patching连接 | 复用连接技术 | 统一配置管理 |
| 去重算法 | 复用查询和过滤 | 成熟的去重逻辑 |

### 优势总结

- 🎯 **零重复**：~200行重复代码 → ~50行适配代码
- ⚡ **高性能**：继承主系统的所有优化
- 🛡️ **高可靠**：使用经过验证的成熟逻辑
- 🔧 **易维护**：主系统更新自动同步
- 📊 **强一致**：与主RAG系统行为完全一致