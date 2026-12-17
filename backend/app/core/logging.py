"""Structured security logging with automatic secret & token redaction."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from app.core.time_utils import format_utc_iso


_SECRET_PATTERN = re.compile(
    r"(bearer\s+[a-zA-Z0-9\-_\.]+|eyJ[a-zA-Z0-9\-_]+\.[a-zA-Z0-9\-_]+\.[a-zA-Z0-9\-_]+|"
    r"(?:password|secret|token|api_key|authorization)\s*[:=]\s*['\"]?[^\s,'\"]+)",
    re.IGNORECASE,
)


def redact_sensitive(value: str) -> str:
    return _SECRET_PATTERN.sub("[REDACTED]", value)


class RedactingJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": format_utc_iso(datetime.now(timezone.utc)),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger("evidencetrace")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(RedactingJsonFormatter())
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger


logger = configure_logging()
