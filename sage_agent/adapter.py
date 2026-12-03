"""Sage X3 integration adapter boundary and typed preparation contracts."""

from contextlib import nullcontext
from datetime import date
from decimal import Decimal
from typing import Any, ContextManager, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, Field


class SageArticleLinePayload(BaseModel):
    """Verified article line belonging to one independent Bon de sortie."""

    line_index: int = Field(ge=1)
    article_code: str = Field(min_length=1, max_length=64)
    quantity: Decimal = Field(gt=0)
    quantity_requested: Decimal | None = None
    unit: str = Field(min_length=1, max_length=32)
    lot_number: str | None = None
    movement_family: str | None = None


class SageDocumentPayload(BaseModel):
    """Complete verified Bon payload prepared as one independent Sage X3 document."""

    document_id: UUID
    document_number: str
    paper_bon_number: str | None = None
    idempotency_key: str
    section_code: str | None = None
    sage_section_code: str | None = None
    bon_date: date | None = None
    lines: list[SageArticleLinePayload] = Field(min_length=1)


class SagePreparationResult(BaseModel):
    """Result of preparing one independent Bon in Sage (never final registration)."""

    status: Literal[
        "prepared_draft",
        "already_exists",
        "failed",
        "uncertain_needs_check",
    ]
    sage_doc_ref: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    execution_log: list[dict[str, Any]] = Field(default_factory=list)
    screenshot_path: str | None = None


class SageSessionStatus(BaseModel):
    """Current status of the authorized Sage X3 browser session."""

    environment: Literal["test", "prod", "mock"]
    is_authenticated: bool
    ui_map_verified: bool
    current_url: str | None = None
    message: str


class SageConnector(Protocol):
    """Adapter interface decoupling StockFlow backend from Playwright or future Sage APIs."""

    def get_session_status(self) -> SageSessionStatus:
        """Inspect whether an authorized Sage session is ready without mutating data."""
        ...

    def check_document_exists(self, payload: SageDocumentPayload) -> str | None:
        """Read-back check returning existing Sage document ref if already created, else None."""
        ...

    def prepare_document(self, payload: SageDocumentPayload) -> SagePreparationResult:
        """Prepare one Bon as an unvalidated/draft Sage document (never final Enregistrer)."""
        ...


def open_batch_connector_session(connector: object) -> ContextManager[None]:
    """Reuse a persistent Playwright session across a batch if supported by `connector`."""
    session_fn = getattr(connector, "batch_session", None)
    if callable(session_fn):
        return session_fn()
    return nullcontext()
