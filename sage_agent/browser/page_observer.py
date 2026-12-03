"""Controlled page state observer for the observe -> understand -> act -> verify loop."""

from typing import Any

from pydantic import BaseModel, Field

from sage_agent.discovery.locator_registry import LocatorRegistry


class PageObservation(BaseModel):
    """Observable page state before or after an automation step."""

    url: str
    title: str
    is_busy: bool = False
    visible_alerts: list[str] = Field(default_factory=list)
    active_page_name: str = "unknown"


class PageObserver:
    """Inspects current page readiness, busy indicators, and alert/dialog banners."""

    def __init__(self, registry: LocatorRegistry) -> None:
        self.registry = registry

    def wait_until_idle(self, page: Any, page_name: str, timeout_ms: int = 10_000) -> None:
        """Wait for any configured Sage busy/spinner element to disappear."""
        page_map = self.registry.ui_map.pages.get(page_name)
        if page_map and page_map.busy_indicator_css:
            busy = page.locator(page_map.busy_indicator_css)
            try:
                if busy.count() > 0:
                    busy.first.wait_for(state="hidden", timeout=timeout_ms)
            except Exception:
                pass

    def observe(self, page: Any, expected_page: str = "unknown") -> PageObservation:
        """Capture sanitized current page state without exposing sensitive values."""
        clean_url = str(getattr(page, "url", "")).split("?")[0]
        title = str(page.title())
        alerts: list[str] = []
        try:
            alert_loc = page.locator("[role='alert'], [role='alertdialog']")
            for idx in range(min(alert_loc.count(), 5)):
                txt = (alert_loc.nth(idx).inner_text() or "").strip()
                if txt:
                    alerts.append(txt[:250])
        except Exception:
            pass

        is_busy = False
        page_map = self.registry.ui_map.pages.get(expected_page)
        if page_map and page_map.busy_indicator_css:
            try:
                busy = page.locator(page_map.busy_indicator_css)
                is_busy = busy.count() > 0 and busy.first.is_visible()
            except Exception:
                is_busy = False

        return PageObservation(
            url=clean_url,
            title=title,
            is_busy=is_busy,
            visible_alerts=alerts,
            active_page_name=expected_page,
        )
