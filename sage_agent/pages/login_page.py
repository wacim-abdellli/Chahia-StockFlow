"""Sage X3 login page object (supports interactive authorized manager sign-in)."""

from typing import Any

from sage_agent.discovery.locator_registry import LocatorRegistry


class LoginPage:
    """Interacts with Sage X3 login UI strictly via verified `sage_ui_map` locators."""

    PAGE_NAME = "login"

    def __init__(self, page: Any, registry: LocatorRegistry) -> None:
        self.page = page
        self.registry = registry

    def is_login_screen(self) -> bool:
        try:
            marker = self.registry.resolve(self.page, self.PAGE_NAME, "username_input")
            return marker.count() > 0 and marker.first.is_visible()
        except Exception:
            return False
