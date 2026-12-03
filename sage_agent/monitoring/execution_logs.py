"""Structured execution logging with automatic credential and cookie redaction."""

import re
from datetime import datetime, timezone
from typing import Any

SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|mot_de_passe|secret|token|cookie|auth|credential|session|bearer|jwt|apikey)",
    re.IGNORECASE,
)


def _sanitize_value(val: Any) -> Any:
    if isinstance(val, dict):
        return sanitize_log_data(val)
    if isinstance(val, list):
        return [_sanitize_value(item) for item in val]
    return val


def sanitize_log_data(data: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive keys recursively (including inside nested dicts and lists)."""
    cleaned: dict[str, Any] = {}
    for key, val in data.items():
        if SENSITIVE_KEY_PATTERN.search(str(key)):
            cleaned[key] = "[REDACTED]"
        else:
            cleaned[key] = _sanitize_value(val)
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
