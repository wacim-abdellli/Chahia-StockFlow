"""Authorized Sage X3 session readiness and expiration detection."""

from typing import Any

from sage_agent.adapter import SageSessionStatus
from sage_agent.discovery.locator_registry import LocatorRegistry, UnverifiedLocatorError


class SessionManager:
    """Checks authorized Sage X3 authentication state without bypassing controls."""

    def __init__(self, registry: LocatorRegistry, *, environment: str = "test") -> None:
        self.registry = registry
        self.environment = environment

    def check_status(self, page: Any, *, base_url: str | None = None) -> SageSessionStatus:
        """Observe current page to determine if Sage session is authenticated and UI map verified."""
        if not self.registry.ui_map.verified:
            return SageSessionStatus(
                environment=self.environment if self.environment in {"test", "prod"} else "mock",
                is_authenticated=False,
                ui_map_verified=False,
                current_url=getattr(page, "url", None),
                message="Sage UI map is unverified; run Phase 9a read-only discovery first.",
            )

        if base_url and (not getattr(page, "url", None) or page.url == "about:blank"):
            page.goto(base_url, wait_until="domcontentloaded")

        try:
            dashboard_ready = self.registry.resolve(page, "dashboard", "ready_marker")
            if dashboard_ready.count() > 0 and dashboard_ready.first.is_visible():
                return SageSessionStatus(
                    environment=self.environment if self.environment in {"test", "prod"} else "mock",
                    is_authenticated=True,
                    ui_map_verified=True,
                    current_url=str(page.url).split("?")[0],
                    message="Authorized Sage session is active.",
                )
        except (KeyError, UnverifiedLocatorError):
            pass

        return SageSessionStatus(
            environment=self.environment if self.environment in {"test", "prod"} else "mock",
            is_authenticated=False,
            ui_map_verified=self.registry.ui_map.verified,
            current_url=str(getattr(page, "url", "")).split("?")[0] or None,
            message="Sage session requires authorized manager login.",
        )
