import logging
import os
from pathlib import Path
import sys


def setup_logger() -> logging.Logger:
    """
    Cấu hình logging cho cả môi trường local (console + file app.log)
    và môi trường serverless Vercel (stdout để tránh lỗi read-only filesystem).
    """
    logger = logging.getLogger("ita203_assignment")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(logging.INFO)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    # Trên Vercel filesystem của app là read-only; chỉ ghi file log khi chạy local
    if not os.getenv("VERCEL"):
        log_path = Path(__file__).resolve().parent / "app.log"
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


logger = setup_logger()
