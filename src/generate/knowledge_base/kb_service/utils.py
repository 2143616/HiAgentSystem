import importlib
import json
import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode
from typing import Dict, Generator, List, Tuple, Union

import chardet
import langchain_community.document_loaders
from langchain.docstore.document import Document
from langchain.text_splitter import MarkdownHeaderTextSplitter, TextSplitter
from langchain_community.document_loaders import JSONLoader, TextLoader

# from chatchat.settings import Settings
# from chatchat.server.file_rag.text_splitter import (
#     zh_title_enhance as func_zh_title_enhance,
# )
# from chatchat.server.utils import run_in_process_pool, run_in_thread_pool
# from chatchat.utils import build_logger

# 迁移时请将上述依赖适配到 testpointRAG 的实际实现 