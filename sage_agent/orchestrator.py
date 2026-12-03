"""Playwright SageConnector implementation orchestrating independent Bon draft prep."""

from pathlib import Path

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

    def _load_registry(self) -> LocatorRegistry:
        return LocatorRegistry.from_file(self.ui_map_path, require_verified=True)

    def get_session_status(self) -> SageSessionStatus:
        registry = self._load_registry()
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

        browser = BrowserManager(
            headless=self.headless,
            storage_state_path=self.storage_state_path,
        )
        try:
            page = browser.start()
            session_mgr = SessionManager(registry, environment=self.environment)
            return session_mgr.check_status(page, base_url=self.base_url)
        finally:
            browser.close()

    def check_document_exists(self, payload: SageDocumentPayload) -> str | None:
        registry = self._load_registry()
        if not registry.ui_map.verified or not self.base_url:
            return None
        browser = BrowserManager(
            headless=self.headless,
            storage_state_path=self.storage_state_path,
        )
        try:
            page = browser.start()
            page.goto(self.base_url, wait_until="domcontentloaded")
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

        browser = BrowserManager(
            headless=self.headless,
            storage_state_path=self.storage_state_path,
        )
        try:
            page = browser.start()
            page.goto(self.base_url, wait_until="domcontentloaded")
            return execute_prepare_bon_workflow(
                page=page,
                registry=registry,
                payload=payload,
                artifacts_dir=self.artifacts_dir,
            )
        finally:
            browser.close()
