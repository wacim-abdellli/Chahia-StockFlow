"""Sage X3 landing dashboard page object."""

from typing import Any

from sage_agent.browser.page_observer import PageObserver
from sage_agent.discovery.locator_registry import LocatorRegistry


class DashboardPage:
    """Navigates from authorized Sage X3 landing page to Sorties diverses."""

    PAGE_NAME = "dashboard"

    def __init__(self, page: Any, registry: LocatorRegistry, observer: PageObserver) -> None:
        self.page = page
        self.registry = registry
        self.observer = observer

    def open_sorties_diverses(self) -> None:
        """Navigate to the Sorties diverses module and wait for form readiness."""
        nav = self.registry.resolve(self.page, self.PAGE_NAME, "nav_sorties_diverses")
        nav.first.wait_for(state="visible", timeout=10_000)
        nav.first.click()
        self.observer.wait_until_idle(self.page, "sorties_diverses")
        ready = self.registry.resolve(self.page, "sorties_diverses", "new_document_button")
        ready.first.wait_for(state="visible", timeout=10_000)
