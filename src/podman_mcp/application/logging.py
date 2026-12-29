from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import TextIO

_STANDARD_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _remove_stdout_handlers(target_logger: logging.Logger) -> None:
    for handler in list(target_logger.handlers):
        if isinstance(handler, logging.StreamHandler) and handler.stream is sys.stdout:
            target_logger.removeHandler(handler)


def configure_logging(
    level: str = "INFO",
    *,
    stream: TextIO | None = None,
) -> logging.Logger:
    """Configure structured JSON logging strictly to stderr (never stdout)."""
    target_stream = sys.stderr if stream is None else stream
    if target_stream is sys.stdout:
        raise ValueError("Logging to sys.stdout is prohibited to protect MCP stdio framing.")

    numeric_level = getattr(logging, level.upper(), logging.INFO)

    root_logger = logging.getLogger()
    _remove_stdout_handlers(root_logger)

    logger = logging.getLogger("podman_mcp")
    logger.setLevel(numeric_level)
    logger.propagate = False
    logger.handlers.clear()

    handler = logging.StreamHandler(target_stream)
    handler.setLevel(numeric_level)
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)

    return logger
