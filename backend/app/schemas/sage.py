"""Pydantic schemas for Sage X3 preparation, movements, and manager registration."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SageMovementRead(BaseModel):
    """Execution record for a Bon preparation attempt in Sage X3."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    batch_id: UUID | None
    sage_session_id: UUID | None
    idempotency_key: str
    attempt_number: int
    status: str
    sage_doc_ref: str | None
    error_code: str | None
    error_message: str | None
    execution_log: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class SageBatchPrepareResponse(BaseModel):
    """Summary returned after sequentially preparing approved Bons in Sage."""

    batch_id: UUID
    batch_code: str
    batch_status: str
    total_targeted: int
    prepared_count: int
    already_exists_count: int
    failed_count: int
    movements: list[SageMovementRead]


class SageMarkRegisteredRequest(BaseModel):
    """Manager confirmation after manually performing final Enregistrer in Sage X3."""

    sage_doc_ref: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=500)


class SageBatchReportItem(BaseModel):
    """Per-Bon row in a batch Sage preparation & reconciliation report."""

    document_id: UUID
    document_number: str
    paper_bon_number: str | None
    status: str
    line_count: int
    sage_doc_ref: str | None
    attempt_count: int
    last_error: str | None


class SageBatchReportResponse(BaseModel):
    """Complete preparation report for manager review and interrupted-batch resume."""

    batch_id: UUID
    batch_code: str
    batch_status: str
    total_documents: int
    awaiting_manager: int
    prepared_in_sage: int
    registered_in_sage: int
    failed: int
    rejected: int
    can_resume: bool
    items: list[SageBatchReportItem]
