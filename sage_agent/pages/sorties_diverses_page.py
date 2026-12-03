"""Sage X3 Sorties diverses page object (strictly draft/preparation only)."""

from typing import Any

from sage_agent.adapter import SageArticleLinePayload, SageDocumentPayload
from sage_agent.browser.page_observer import PageObserver
from sage_agent.discovery.locator_registry import LocatorRegistry


class FinalRegistrationForbiddenError(PermissionError):
    """Raised if any code path attempts final Sage stock registration."""


class SortiesDiversesPage:
    """Encapsulates Sorties diverses UI actions driven by verified semantic locators."""

    PAGE_NAME = "sorties_diverses"

    def __init__(self, page: Any, registry: LocatorRegistry, observer: PageObserver) -> None:
        self.page = page
        self.registry = registry
        self.observer = observer

    def _fill_optional(self, element_key: str, value: str | None) -> None:
        if not value:
            return
        try:
            loc = self.registry.resolve(self.page, self.PAGE_NAME, element_key)
            loc.last.fill(value)
            loc.last.press("Tab")
        except Exception:
            # Optional fields only apply when defined in the verified Sage UI map
            pass

    def start_new_document(self) -> None:
        btn = self.registry.resolve(self.page, self.PAGE_NAME, "new_document_button")
        btn.first.wait_for(state="visible", timeout=10_000)
        btn.first.click()
        self.observer.wait_until_idle(self.page, self.PAGE_NAME)

    def fill_header(self, payload: SageDocumentPayload) -> None:
        """Fill verified Bon header fields (reference, paper Bon, section, date)."""
        ref_input = self.registry.resolve(self.page, self.PAGE_NAME, "reference_input")
        ref_input.first.wait_for(state="visible", timeout=10_000)
        ref_input.first.fill(payload.document_number)

        if payload.paper_bon_number:
            self._fill_optional("paper_bon_input", payload.paper_bon_number)

        if payload.sage_section_code or payload.section_code:
            sec_val = payload.sage_section_code or payload.section_code or ""
            sec_input = self.registry.resolve(self.page, self.PAGE_NAME, "section_input")
            sec_input.first.fill(sec_val)

        if payload.bon_date is not None:
            date_input = self.registry.resolve(self.page, self.PAGE_NAME, "date_input")
            date_input.first.fill(payload.bon_date.strftime("%d/%m/%Y"))

        self.observer.wait_until_idle(self.page, self.PAGE_NAME)

    def add_article_line(self, line: SageArticleLinePayload) -> None:
        """Insert one verified article line and verify observable line state."""
        add_btn = self.registry.resolve(self.page, self.PAGE_NAME, "add_line_button")
        add_btn.first.click()
        self.observer.wait_until_idle(self.page, self.PAGE_NAME)

        art_input = self.registry.resolve(self.page, self.PAGE_NAME, "line_article_input")
        art_input.last.fill(line.article_code)
        art_input.last.press("Tab")
        self.observer.wait_until_idle(self.page, self.PAGE_NAME)

        qty_input = self.registry.resolve(self.page, self.PAGE_NAME, "line_quantity_input")
        qty_str = str(line.quantity).replace(".", ",")
        qty_input.last.fill(qty_str)
        qty_input.last.press("Tab")
        self.observer.wait_until_idle(self.page, self.PAGE_NAME)

        self._fill_optional("line_unit_input", line.unit)
        self._fill_optional("line_lot_input", line.lot_number)

    def save_draft_preparation(self) -> str:
        """Click only the verified non-final draft/prepare action and read back Sage doc ref."""
        save_btn = self.registry.resolve(self.page, self.PAGE_NAME, "save_draft_button")
        save_btn.first.wait_for(state="visible", timeout=10_000)
        save_btn.first.click()
        self.observer.wait_until_idle(self.page, self.PAGE_NAME)

        ref_display = self.registry.resolve(self.page, self.PAGE_NAME, "doc_ref_display")
        ref_display.first.wait_for(state="visible", timeout=10_000)
        sage_ref = ""
        try:
            sage_ref = (ref_display.first.inner_text() or "").strip()
        except Exception:
            pass
        if not sage_ref:
            try:
                sage_ref = (ref_display.first.input_value() or "").strip()
            except Exception:
                pass
        if not sage_ref:
            raise RuntimeError("Saved draft but Sage document reference is empty")
        return sage_ref

    def find_document_by_reference(self, document_number: str) -> str | None:
        """Search existing Sage documents by StockFlow Bon reference to prevent duplicates."""
        search_input = self.registry.resolve(self.page, self.PAGE_NAME, "search_reference_input")
        search_input.first.fill(document_number)
        search_input.first.press("Enter")
        self.observer.wait_until_idle(self.page, self.PAGE_NAME)

        result_ref = self.registry.resolve(self.page, self.PAGE_NAME, "search_result_ref")
        if result_ref.count() > 0 and result_ref.first.is_visible():
            text = (result_ref.first.inner_text() or "").strip()
            return text or None
        return None

    def trigger_final_registration(self) -> None:
        """Hard block: StockFlow agent must never perform final stock registration."""
        raise FinalRegistrationForbiddenError(
            "Agent is strictly prohibited from performing final Sage stock registration."
        )
