"""Diagnostic screenshot capture with safe local storage paths."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def capture_diagnostic_screenshot(
    page: Any,
    *,
    document_number: str,
    stage: str,
    artifacts_dir: str | Path = "sage_agent/artifacts",
) -> str:
    """Save a diagnostic screenshot locally for manager/operator troubleshooting."""
    base = Path(artifacts_dir)
    base.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_doc = "".join(c for c in document_number if c.isalnum() or c in {"-", "_"})
    safe_stage = "".join(c for c in stage if c.isalnum() or c in {"-", "_"})
    path = base / f"{safe_doc}_{safe_stage}_{ts}.png"
    page.screenshot(path=str(path), full_page=False)
    return str(path)
