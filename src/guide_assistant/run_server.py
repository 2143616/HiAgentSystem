"""
Guide Assistant 最小可运行服务
启动后暴露 /chat/kb_chat 接口，便于本地测试

启动方式：
  python -m src.guide_assistant.run_server
或：
  GUIDE_HOST=0.0.0.0 GUIDE_PORT=20400 python -m src.guide_assistant.run_server
"""

import os
import sys
from fastapi import FastAPI
import uvicorn

try:
    # 作为包模块运行（推荐：python -m src.guide_assistant.run_server）
    from .api import chat_router
except Exception:
    # 兼容直接脚本运行：将项目根与src目录加入 sys.path 后再导入
    _CURR_DIR = os.path.dirname(os.path.abspath(__file__))
    _SRC_DIR = os.path.abspath(os.path.join(_CURR_DIR, '..'))           # /workspace/src
    _PROJECT_ROOT = os.path.abspath(os.path.join(_SRC_DIR, '..'))       # /workspace
    for p in (_PROJECT_ROOT, _SRC_DIR):
        if p not in sys.path:
            sys.path.insert(0, p)
    try:
        from src.guide_assistant.api import chat_router  # type: ignore
    except Exception:
        from guide_assistant.api import chat_router  # type: ignore

# 初始化日志（读取项目根目录 config.yml 的 Log 配置）
try:
    try:
        from src.log_set import LogManager  # type: ignore
    except Exception:
        from log_set import LogManager  # type: ignore
    _logger = LogManager.get_logger("GuideServer")
    _logger.info("日志系统已初始化 (LogManager)")
except Exception as _e:
    print(f"[GuideServer] 日志初始化失败：{_e}")


def create_app() -> FastAPI:
    app = FastAPI(title="Guide Assistant", version="0.1.0")
    app.include_router(chat_router)
    return app


if __name__ == "__main__":
    host = os.environ.get("GUIDE_HOST", "0.0.0.0")
    port = int(os.environ.get("GUIDE_PORT", "20400"))
    uvicorn.run(create_app(), host=host, port=port)


