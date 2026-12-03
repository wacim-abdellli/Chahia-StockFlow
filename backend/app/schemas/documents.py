"""Pydantic schemas for Bon de sortie documents, lines, OCR results, and corrections."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.batches import ApprovalRead


def _normalize_decimal_input(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value.strip().replace(" ", "").replace(",", ".")
        return cleaned if cleaned else None
    return value


class DocumentLineRead(BaseModel):
    """Single article line inside a Bon de sortie."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    line_index: int
    raw_ocr_code: str | None
    raw_ocr_designation: str | None
    raw_ocr_qty: str | None
    article_id: UUID | None
    entered_article_code: str | None
    quantity: Decimal | None
    quantity_requested: Decimal | None = None
    unit: str | None
    lot_number: str | None = None
    match_type: str
    ocr_confidence: float | None
    match_score: float | None
    needs_review: bool
    is_confirmed: bool


class DocumentLineCreate(BaseModel):
    """Add an article line manually during worker verification."""

    article_code: str = Field(min_length=1, max_length=64)
    quantity: Decimal = Field(gt=0)
    quantity_requested: Decimal | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, max_length=32)
    lot_number: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default="manual_line_addition", max_length=255)
    expected_version: int | None = None

    @field_validator("quantity", "quantity_requested", mode="before")
    @classmethod
    def _coerce_comma_decimal(cls, value: Any) -> Any:
        return _normalize_decimal_input(value)


class DocumentLineUpdate(BaseModel):
    """Correct an OCR-extracted article line (recorded in correction_history)."""

    article_code: str | None = Field(default=None, min_length=1, max_length=64)
    quantity: Decimal | None = Field(default=None, gt=0)
    quantity_requested: Decimal | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    lot_number: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=255)
    expected_version: int | None = None

    @field_validator("quantity", "quantity_requested", mode="before")
    @classmethod
    def _coerce_comma_decimal(cls, value: Any) -> Any:
        return _normalize_decimal_input(value)


class DocumentHeaderUpdate(BaseModel):
    """Update header fields on a Bon de sortie (recorded in correction_history)."""

    paper_bon_number: str | None = Field(default=None, max_length=64)
    section_id: int | None = None
    bon_date: date | None = None
    has_signature: bool | None = None
    reason: str | None = Field(default=None, max_length=255)
    expected_version: int | None = None


class CorrectionHistoryRead(BaseModel):
    """Immutable record of a human edit to an extracted Bon field."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    document_line_id: UUID | None
    field_name: str
    old_value: str | None
    new_value: str | None
    reason: str | None
    corrected_by: UUID
    corrected_at: datetime


class OcrResultRead(BaseModel):
    """Raw OCR execution payload summary."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    engine_name: str
    engine_version: str
    raw_payload: dict[str, Any]
    processing_ms: int | None
    status: str
    error_message: str | None
    created_at: datetime


class AttachmentRead(BaseModel):
    """Stored image attachment metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    mime_type: str
    byte_size: int
    sha256: str
    created_at: datetime


class DuplicateWarning(BaseModel):
    """Warning when a newly scanned image matches an existing Bon SHA-256."""

    existing_document_id: UUID
    existing_document_number: str
    existing_status: str
    reason: str


class DocumentSummaryRead(BaseModel):
    """Compact Bon representation for list and batch views."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_number: str
    paper_bon_number: str | None
    section_id: int | None
    bon_date: date | None
    has_signature: bool | None
    status: str
    submitted_by: UUID
    verified_by: UUID | None
    verified_at: datetime | None
    sage_doc_ref: str | None
    line_count: int = 0
    needs_review_count: int = 0
    latest_return_comment: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentDetailRead(BaseModel):
    """Complete Bon view for worker verification and manager review."""

    id: UUID
    document_number: str
    paper_bon_number: str | None
    client_idempotency_key: UUID
    image_sha256: str
    section_id: int | None
    bon_date: date | None
    has_signature: bool | None
    status: str
    submitted_by: UUID
    verified_by: UUID | None
    verified_at: datetime | None
    sage_doc_ref: str | None
    version: int
    lines: list[DocumentLineRead]
    attachments: list[AttachmentRead]
    corrections: list[CorrectionHistoryRead]
    approvals: list[ApprovalRead] = Field(default_factory=list)
    latest_return_comment: str | None = None
    ocr_results: list[OcrResultRead] = Field(default_factory=list)
    duplicate_warnings: list[DuplicateWarning] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    """Response returned after uploading a Bon image (idempotent on client key)."""

    document: DocumentDetailRead
    idempotent_replay: bool
    duplicate_warnings: list[DuplicateWarning]


from app.schemas.batches import BatchDetailRead as _BatchDetailRead  # noqa: E402

_BatchDetailRead.model_rebuild(_types_namespace={"DocumentSummaryRead": DocumentSummaryRead})

