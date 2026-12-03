"""Structured execution logging with automatic credential and cookie redaction."""

import re
from datetime import datetime, timezone
from typing import Any

SENSITIVE_KEY_PATTERN = re.compile(r"(password|secret|token|cookie|auth|credential)", re.IGNORECASE)


def sanitize_log_data(data: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive keys before persisting execution logs."""
    cleaned: dict[str, Any] = {}
    for key, val in data.items():
        if SENSITIVE_KEY_PATTERN.search(key):
            cleaned[key] = "[REDACTED]"
        elif isinstance(val, dict):
            cleaned[key] = sanitize_log_data(val)
        else:
            cleaned[key] = val
    return cleaned


class ExecutionLogger:
    """Records step-by-step observe -> understand -> act -> verify events."""

    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    def log(self, step: str, status: str, **details: Any) -> None:
        self.entries.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "step": step,
                "status": status,
                "details": sanitize_log_data(details),
            }
        )
