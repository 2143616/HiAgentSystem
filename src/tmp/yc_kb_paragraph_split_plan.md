## YC Guide 接口“段落分块（仅\n\n）”实现方案（仅此端点生效）

### 背景
- 现状：`/test_agent/v1/knowledge_base` 通过 `process_yc_guide_documents` → `GeneralKnowledgeProcessor` 使用 `ChineseRecursiveTextSplitter`，依赖 `chunk_size/chunk_overlap` 及多级分隔符。
- 诉求：仅该端点采用“按段切分（仅 `\n\n`）”的分块策略；不影响其他路径继续沿用现有分块方式。

### 目标
- 解耦该端点与 `GeneralKnowledgeProcessor` 的分块策略。
- 本端点中：不使用 `chunk_size/overlap`，仅以 `\n\n` 段落为单位切分。
- 其它调用（如 RAG 相关及通用知识处理）保持现状不变。

### 方案选择（本方案）
端点内“局部覆盖”：在 `build_yc_guide_kb` 中自行完成“读取 → 分段 → 封装 → 入库”，绕过 `GeneralKnowledgeProcessor`。不修改其余代码路径。

### 实现要点
- 遍历 `source_dir` 下文件（可按需要限制后缀，如 `.docx`/`.doc`）。
- 读取纯文本：优先复用现有 loader（与 `GeneralKnowledgeProcessor` 相同的 `RapidOCRDocLoader` 等），保证解析一致性；也可简化为直接读取纯文本文件。
- 分段：`text.split("\n\n")`，并 `strip()` 后过滤空段；可选兜底：若几乎无段落，允许按单个 `\n` 进一步聚合或原样保留。
- 封装：将每个段落构造成 `langchain.schema.Document`，补充元数据：`source_file`、`chunk_index`、`chunk_size`、`document_type='yc_guide_paragraph'`。
- 入库：沿用 `YcGuideStorage.store_documents(documents)`，其余逻辑与当前端点一致。

### 与现有逻辑的边界
- 本端点不再调用 `process_yc_guide_documents`/`GeneralKnowledgeProcessor`。
- 其它接口继续使用原有分块策略，不受影响。

### 伪代码（端点内实现示意）
```python
from pathlib import Path
from typing import List
from langchain.schema import Document

def _load_texts_from_dir(source_dir: str) -> List[tuple[str, str]]:
    # 返回 (file_path, text) 列表
    texts: List[tuple[str, str]] = []
    for p in Path(source_dir).rglob('*'):
        if not p.is_file():
            continue
        # 可按需限制后缀：if p.suffix.lower() not in {'.docx', '.doc'}: continue
        # 简化：若是纯文本直接读；若需解析 doc/docx，可复用现有 RapidOCR* loader
        try:
            if p.suffix.lower() in {'.txt', ''}:
                content = p.read_text(encoding='utf-8', errors='ignore')
                texts.append((str(p), content))
            else:
                from src.generate.knowledge_base.document_loaders.mydocloader import RapidOCRDocLoader
                loader = RapidOCRDocLoader(file_path=str(p))
                docs = loader.load()  # List[Document]
                merged = "\n".join(d.page_content for d in docs)
                texts.append((str(p), merged))
        except Exception:
            continue
    return texts

def _paragraph_split(text: str) -> List[str]:
    parts = [seg.strip() for seg in text.split("\n\n")]
    return [seg for seg in parts if seg]

def build_docs_by_paragraph(source_dir: str) -> List[Document]:
    documents: List[Document] = []
    for file_path, text in _load_texts_from_dir(source_dir):
        chunks = _paragraph_split(text)
        for idx, chunk in enumerate(chunks):
            documents.append(
                Document(
                    page_content=chunk,
                    metadata={
                        'source_file': file_path,
                        'chunk_index': idx,
                        'chunk_size': len(chunk),
                        'document_type': 'yc_guide_paragraph',
                    }
                )
            )
    return documents

# 在端点中替代原先的 process_yc_guide_documents 调用：
# documents = build_docs_by_paragraph(body.source_dir)
# storage = YcGuideStorage(rebuild=False)
# storage.store_documents(documents)
```

### 可选增强（按需采纳）
- 标题增强：若仍需，可在段落层面复用 `zh_title_enhance`，按段落前后上下文附加标题。
- 极长段落兜底：为避免异常长段落，可设置 `max_len`（如 2k-4k 字）做二次裁剪（可选、默认关闭）。
- 后缀白名单：在 `_load_texts_from_dir` 限定处理范围，减少误解析。

### 回滚与风险
- 回滚：将端点内实现恢复为 `process_yc_guide_documents(...)` 原调用即可。
- 风险：源文档若无 `\n\n` 段落，块数可能偏少；建议在验收期统计段落数分布，必要时加兜底策略。

### 验证建议
- 统计：返回处理统计（文档数、段落数分布）。
- 抽样：随机抽取若干段落，核验内容与元数据（`source_file/chunk_index`）。
- 入库：观察向量库条目数与召回质量变化（与旧策略对比）。

### 变更点（最小化）
- 仅修改 `src/service/chat_service.py` 中 `/test_agent/v1/knowledge_base` 端点实现，替换为上述“局部覆盖”流程。
- 其余模块与接口不改动。


