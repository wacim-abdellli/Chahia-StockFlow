"""Pydantic schemas for batch management and manager approvals."""

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:
    from app.schemas.documents import DocumentSummaryRead


class BatchCreate(BaseModel):
    """Create a new shared batch (30-50 Bons target)."""

    title: str = Field(min_length=2, max_length=120)
    target_count: int = Field(default=40, ge=1, le=100)


class BatchRead(BaseModel):
    """Basic batch metadata with live document/completion counts."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    batch_code: str
    title: str
    status: str
    target_count: int
    document_count: int = 0
    registered_count: int = 0
    created_by: UUID
    approved_by: UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class BatchStatusCounts(BaseModel):
    """Per-status document breakdown inside a batch."""

    total: int
    batched: int = 0
    awaiting_manager: int = 0
    preparing_in_sage: int = 0
    prepared_in_sage: int = 0
    registered_in_sage: int = 0
    needs_correction: int = 0
    rejected: int = 0
    failed: int = 0


class BatchDetailRead(BaseModel):
    """Operational batch view including contributors, counts, warnings, and documents."""

    batch: BatchRead
    counts: BatchStatusCounts
    contributor_usernames: list[str]
    duplicate_warnings: list[str]
    documents: list["DocumentSummaryRead"]


class BatchAddDocumentRequest(BaseModel):
    """Assign a verified Bon de sortie to a batch."""

    document_id: UUID


class BatchApproveRequest(BaseModel):
    """Manager approval comment when approving a batch for Sage preparation."""

    comment: str | None = Field(default=None, max_length=500)


class DocumentRejectRequest(BaseModel):
    """Manager decision to reject a Bon or return it to the worker for correction."""

    return_for_correction: bool = False
    comment: str = Field(min_length=3, max_length=500)


class ApprovalRead(BaseModel):
    """Manager approval or rejection record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    batch_id: UUID | None
    document_id: UUID | None
    decision: str
    comment: str | None
    decided_by: UUID
    decided_at: datetime
