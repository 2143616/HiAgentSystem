"""
Guide Assistant 模块
提供轻量级的知识库对话功能
"""

from typing import TYPE_CHECKING

__all__ = ["kb_chat_sync", "chat_router"]


def kb_chat_sync(*args, **kwargs):
    """惰性导入 kb_chat_full.kb_chat_sync，避免包导入时的沉重依赖。"""
    from .kb_chat_full import kb_chat_sync as _impl
    return _impl(*args, **kwargs)


def chat_router(*args, **kwargs):
    """惰性导入 api.chat_router。"""
    from .api import chat_router as _router
    return _router(*args, **kwargs)


if TYPE_CHECKING:  # 仅用于类型检查，不在运行时触发重依赖导入
    from .kb_chat_full import kb_chat_sync as kb_chat_sync  # noqa: F401
    from .api import chat_router as chat_router  # noqa: F401