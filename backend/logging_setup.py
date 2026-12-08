"""Structured (JSON-lines) logging to logs/app.log plus stderr."""
from __future__ import annotations

import json
import logging
import logging.handlers
import time

from . import config

_configured = False


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + "Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "fields", None)
        if extra:
            out.update(extra)
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def setup() -> None:
    global _configured
    if _configured:
        return
    config.LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("sei")
    root.setLevel(config.LOG_LEVEL)
    fh = logging.handlers.RotatingFileHandler(
        config.LOG_PATH, maxBytes=2_000_000, backupCount=2
    )
    fh.setFormatter(JsonFormatter())
    sh = logging.StreamHandler()
    sh.setFormatter(JsonFormatter())
    root.addHandler(fh)
    root.addHandler(sh)
    root.propagate = False
    _configured = True


def get(name: str) -> logging.Logger:
    setup()
    return logging.getLogger(f"sei.{name}")


def log(logger: logging.Logger, level: int, msg: str, **fields) -> None:
    logger.log(level, msg, extra={"fields": fields})
