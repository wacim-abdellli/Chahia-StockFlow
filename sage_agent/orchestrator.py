"""Playwright SageConnector implementation orchestrating independent Bon draft prep."""

from contextlib import contextmanager
from ipaddress import ip_address
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

from sage_agent.adapter import (
    SageConnector,
    SageDocumentPayload,
    SagePreparationResult,
    SageSessionStatus,
)
from sage_agent.browser.browser_manager import BrowserManager
from sage_agent.browser.page_observer import PageObserver
from sage_agent.browser.session_manager import SessionManager
from sage_agent.discovery.locator_registry import LocatorRegistry
from sage_agent.pages.dashboard_page import DashboardPage
from sage_agent.pages.sorties_diverses_page import SortiesDiversesPage
from sage_agent.workflows.create_document import execute_prepare_bon_workflow


def validate_sage_base_url(url: str, *, environment: str) -> str:
    """Validate SAGE_BASE_URL scheme and block cloud-metadata / unsafe targets."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid SAGE_BASE_URL format")
    host = (parsed.hostname or "").lower()
    if environment == "prod" and parsed.scheme != "https" and host not in {"localhost", "127.0.0.1"}:
        raise ValueError("SAGE_BASE_URL must use https:// in production")
    try:
        addr = ip_address(host)
        if addr.is_link_local:
            raise ValueError("Link-local SSRF targets are forbidden for SAGE_BASE_URL")
    except ValueError as exc:
        if "SSRF" in str(exc):
            raise
    return url.strip()


class PlaywrightSageConnector(SageConnector):
    """Real Playwright Sage X3 connector driven by versioned `sage_ui_map.json`."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        environment: str = "test",
        ui_map_path: str | Path | None = None,
        storage_state_path: str | Path | None = None,
        headless: bool = True,
        artifacts_dir: str = "sage_agent/artifacts",
    ) -> None:
        self.base_url = base_url
        self.environment = environment
        self.ui_map_path = ui_map_path
        self.storage_state_path = storage_state_path
        self.headless = headless
        self.artifacts_dir = artifacts_dir
        self._active_browser: BrowserManager | None = None
        self._active_page = None

    def _load_registry(self) -> LocatorRegistry:
        return LocatorRegistry.from_file(self.ui_map_path, require_verified=True)

    @contextmanager
    def batch_session(self) -> Iterator[None]:
        """Keep a single Chromium browser alive across an entire batch run."""
        if not self.base_url:
            yield
            return
        safe_url = validate_sage_base_url(self.base_url, environment=self.environment)
        browser = BrowserManager(
            headless=self.headless,
            storage_state_path=self.storage_state_path,
        )
        self._active_browser = browser
        try:
            self._active_page = browser.start()
            self._active_page.goto(safe_url, wait_until="domcontentloaded")
            yield
        finally:
            self._active_page = None
            self._active_browser = None
            browser.close()

    def get_session_status(self) -> SageSessionStatus:
        try:
            registry = self._load_registry()
        except Exception as exc:
            return SageSessionStatus(
                environment=self.environment if self.environment in {"test", "prod"} else "mock",
                is_authenticated=False,
                ui_map_verified=False,
                current_url=self.base_url,
                message=f"Unable to load Sage UI map: {exc}",
            )

        if not registry.ui_map.verified:
            return SageSessionStatus(
                environment=self.environment if self.environment in {"test", "prod"} else "mock",
                is_authenticated=False,
                ui_map_verified=False,
                current_url=self.base_url,
                message="Sage UI map is unverified; run Phase 9a live browser discovery first.",
            )
        if not self.base_url:
            return SageSessionStatus(
                environment=self.environment if self.environment in {"test", "prod"} else "mock",
                is_authenticated=False,
                ui_map_verified=True,
                current_url=None,
                message="SAGE_BASE_URL is not configured.",
            )

        safe_url = validate_sage_base_url(self.base_url, environment=self.environment)
        if self._active_page is not None:
            session_mgr = SessionManager(registry, environment=self.environment)
            return session_mgr.check_status(self._active_page, base_url=safe_url)

        browser = BrowserManager(
            headless=self.headless,
            storage_state_path=self.storage_state_path,
        )
        try:
            page = browser.start()
            session_mgr = SessionManager(registry, environment=self.environment)
            return session_mgr.check_status(page, base_url=safe_url)
        finally:
            browser.close()

    def check_document_exists(self, payload: SageDocumentPayload) -> str | None:
        registry = self._load_registry()
        if not registry.ui_map.verified or not self.base_url:
            return None
        safe_url = validate_sage_base_url(self.base_url, environment=self.environment)

        if self._active_page is not None:
            self._active_page.goto(safe_url, wait_until="domcontentloaded")
            observer = PageObserver(registry)
            dashboard = DashboardPage(self._active_page, registry, observer)
            dashboard.open_sorties_diverses()
            sorties = SortiesDiversesPage(self._active_page, registry, observer)
            return sorties.find_document_by_reference(payload.document_number)

        browser = BrowserManager(
            headless=self.headless,
            storage_state_path=self.storage_state_path,
        )
        try:
            page = browser.start()
            page.goto(safe_url, wait_until="domcontentloaded")
            observer = PageObserver(registry)
            dashboard = DashboardPage(page, registry, observer)
            dashboard.open_sorties_diverses()
            sorties = SortiesDiversesPage(page, registry, observer)
            return sorties.find_document_by_reference(payload.document_number)
        finally:
            browser.close()

    def prepare_document(self, payload: SageDocumentPayload) -> SagePreparationResult:
        registry = self._load_registry()
        if not registry.ui_map.verified:
            return SagePreparationResult(
                status="failed",
                error_code="UNVERIFIED_UI_MAP",
                error_message="Sage UI map is unverified; run Phase 9a live browser discovery first.",
            )
        if not self.base_url:
            return SagePreparationResult(
                status="failed",
                error_code="MISSING_SAGE_URL",
                error_message="SAGE_BASE_URL is not configured.",
            )
        safe_url = validate_sage_base_url(self.base_url, environment=self.environment)

        if self._active_page is not None:
            self._active_page.goto(safe_url, wait_until="domcontentloaded")
            return execute_prepare_bon_workflow(
                page=self._active_page,
                registry=registry,
                payload=payload,
                artifacts_dir=self.artifacts_dir,
            )

        browser = BrowserManager(
            headless=self.headless,
            storage_state_path=self.storage_state_path,
        )
        try:
            page = browser.start()
            page.goto(safe_url, wait_until="domcontentloaded")
            return execute_prepare_bon_workflow(
                page=page,
                registry=registry,
                payload=payload,
                artifacts_dir=self.artifacts_dir,
            )
        finally:
            browser.close()
