"""极简日志：同时写 stderr 与按大小轮转的文件。"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler


def configure(log_path: str = "", level: int = logging.INFO, max_bytes: int = 1_000_000) -> logging.Logger:
    logger = logging.getLogger("gas_cs")
    logger.setLevel(level)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")

    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    logger.addHandler(stream)

    if log_path:
        try:
            directory = os.path.dirname(os.path.abspath(log_path))
            os.makedirs(directory, exist_ok=True)
            file_handler = RotatingFileHandler(log_path, maxBytes=max_bytes, backupCount=1, encoding="utf-8")
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        except OSError:
            logger.warning("无法写入日志文件 %s，仅输出到 stderr", log_path)

    return logger
