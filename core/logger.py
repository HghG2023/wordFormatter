import logging
import sys
from pathlib import Path
from typing import Dict, Optional


class PipelineLogger:
    _initialized = False
    _loggers: Dict[str, logging.Logger] = {}
    _stage = ""
    _summary = {"info": 0, "warning": 0, "error": 0, "success": 0}
    _root_logger: Optional[logging.Logger] = None

    LOG_LEVEL_MAP = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARN": logging.WARNING,
        "FAIL": logging.ERROR,
    }

    @classmethod
    def init(
        cls,
        log_dir: Optional[str] = None,
        console_level: str = "INFO",
        file_level: str = "DEBUG",
    ):
        if cls._initialized:
            return
        cls._initialized = True

        cls._root_logger = logging.getLogger("WF")
        cls._root_logger.setLevel(logging.DEBUG)

        console = logging.StreamHandler(sys.stdout)
        console.setLevel(getattr(logging, console_level.upper(), logging.INFO))
        console.setFormatter(logging.Formatter(
            "[%(levelname)-5s] [%(name)-12s] %(message)s"
        ))
        cls._root_logger.addHandler(console)

        if log_dir:
            log_path = Path(log_dir) / "pipeline.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            fh = logging.FileHandler(str(log_path), encoding="utf-8")
            fh.setLevel(getattr(logging, file_level.upper(), logging.DEBUG))
            fh.setFormatter(logging.Formatter(
                "%(asctime)s | %(levelname)-5s | %(name)-15s | %(message)s"
            ))
            cls._root_logger.addHandler(fh)

    @classmethod
    def get_logger(cls, module_name: str) -> logging.Logger:
        if module_name not in cls._loggers:
            logger = logging.getLogger(f"WF.{module_name}")
            cls._loggers[module_name] = logger
        return cls._loggers[module_name]

    @classmethod
    def set_stage(cls, stage: str):
        cls._stage = stage

    @classmethod
    def get_summary(cls) -> Dict[str, int]:
        return dict(cls._summary)

    @classmethod
    def _count(cls, level: str):
        key = level.lower()
        if key in cls._summary:
            cls._summary[key] += 1


def get_logger(module_name: str) -> logging.Logger:
    return PipelineLogger.get_logger(module_name)
