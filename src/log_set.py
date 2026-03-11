#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project : TestAgent
Env     : conda env TestAgent / conda env GUIAgent
Author  : huxing
Date    : 2025-09-02
"""
import sys
import os
import yaml
import logging
import logging.handlers
from typing import Optional

# 项目根目录
_PROJECT_ROOT = "/root/TestAgent"


class LogManager:
    """
    单例封装：读取 config.yml 并按其中 logging 配置初始化 logging 模块。
    使用：
        from log_config import LogManager
        logger = LogManager().get_logger(__name__)
    """
    _instance: Optional["LogManager"] = None
    _inited = False                # 防止 __init__ 被多次执行

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, config_name: str = "config.yml"):
        if LogManager._inited:          # 单例只初始化一次
            return
        self.config_path = os.path.join(_PROJECT_ROOT, config_name)
        self._setup()
        LogManager._inited = True

    # --------------------------------------------------
    def _setup(self) -> None:
        """真正的初始化逻辑"""
        with open(self.config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)["Log"]

        log_dir = cfg["log_dir"]
        filename = cfg["filename"]
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, filename)

        root_logger = logging.getLogger()
        root_logger.setLevel(cfg["level"])
        # 设置一些DEV环境中不需要的默认配置
        logging.getLogger("PIL").setLevel(logging.WARNING)       
        logging.getLogger("openai").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        # 避免 urllib3 在 root level=DEBUG 时刷屏（requests/urllib3 会继承 root level）
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("urllib3.connectionpool").setLevel(logging.WARNING)

        # 清理历史 handler，避免重复
        for h in root_logger.handlers[:]:
            root_logger.removeHandler(h)

        # ---- 文件 handler ----
        rot = cfg["rotation"]
        mode = rot.get("mode", "time").lower()
        if mode == "size":
            h_file = logging.handlers.RotatingFileHandler(
                log_path,
                maxBytes=rot["max_bytes"],
                backupCount=rot["backup_count"],
                encoding="utf-8"
            )
        elif mode == "time":
            h_file = logging.handlers.TimedRotatingFileHandler(
                log_path,
                when=rot.get("when", "D"),
                interval=rot.get("interval", 7),
                backupCount=rot.get("backup_count", 30),
                encoding="utf-8"
            )
        else:
            raise ValueError("config.yml rotation.mode 只能为 size 或 time")

        fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        h_file.setFormatter(logging.Formatter(fmt))
        root_logger.addHandler(h_file)

        # ---- 控制台 handler ----
        if cfg.get("console", True):
            h_console = logging.StreamHandler()
            h_console.setFormatter(logging.Formatter(fmt))
            root_logger.addHandler(h_console)

    # --------------------------------------------------
    @staticmethod
    def get_logger(name: Optional[str] = None) -> logging.Logger:
        """
        返回指定名字的 logger，若 name 为空则返回根 logger。
        第一次调用时会触发 LogManager 初始化。
        """
        # 第一次使用才实例化
        if LogManager._instance is None:
            LogManager()
        return logging.getLogger(name)


class HealthCheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # Uvicorn 的 access log 格式里，URI 在 args 元组第 2 个元素
        # 记录示例：'192.168.84.77:46134 - "GET /healthCheck HTTP/1.1" 200 OK'
        if len(record.args) >= 3 and record.args[2] == "/healthCheck":
            return False      # 丢弃
        return True             # 保留
