"""Structured JSON logging (one JSON object per line) for operations and audit tooling.

Rule: never log request bodies, receipt text or names - only ids, codes, counts and timings.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime

_STD = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "level": record.levelname,
               "logger": record.name, "msg": record.getMessage()}
        out.update({k: v for k, v in vars(record).items() if k not in _STD})
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str, ensure_ascii=False)


def setup_logging() -> None:
    root = logging.getLogger()
    if any(getattr(h, "_rta", False) for h in root.handlers):
        return
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter() if os.getenv("LOG_FORMAT", "json") == "json" else logging.Formatter("%(levelname)s %(name)s %(message)s"))
    h._rta = True
    root.addHandler(h)
    root.setLevel(os.getenv("LOG_LEVEL", "INFO"))
