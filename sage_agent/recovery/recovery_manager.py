"""Sage X3 error detection and safe duplicate-preventing recovery."""

from typing import Any

from sage_agent.adapter import SageDocumentPayload
from sage_agent.browser.page_observer import PageObserver
from sage_agent.discovery.locator_registry import LocatorRegistry
from sage_agent.pages.sorties_diverses_page import SortiesDiversesPage


class ErrorDetector:
    """Reads visible Sage validation banners, modal errors, and session expiry markers."""

    def __init__(self, registry: LocatorRegistry, observer: PageObserver) -> None:
        self.registry = registry
        self.observer = observer

    def detect_errors(self, page: Any, page_name: str = "sorties_diverses") -> list[str]:
        obs = self.observer.observe(page, expected_page=page_name)
        errors = list(obs.visible_alerts)
        try:
            err_loc = self.registry.resolve(page, page_name, "error_banner")
            for i in range(min(err_loc.count(), 5)):
                txt = (err_loc.nth(i).inner_text() or "").strip()
                if txt and txt not in errors:
                    errors.append(txt)
        except Exception:
            pass
        return errors


class RecoveryManager:
    """Prevents blind retries by checking Sage read-back state first."""

    def __init__(self, sorties_page: SortiesDiversesPage) -> None:
        self.sorties_page = sorties_page

    def check_if_already_created(self, payload: SageDocumentPayload) -> str | None:
        """Verify in Sage whether a timed-out/failed submission actually created the document."""
        try:
            return self.sorties_page.find_document_by_reference(payload.document_number)
        except Exception:
            return None
