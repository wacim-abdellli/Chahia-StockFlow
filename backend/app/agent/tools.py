"""Restricted, typed Python business tools for workflow orchestration (Phase 8).

The AI orchestrator uses ONLY these deterministic functions:
- Never invents article codes or quantities.
- Never mutates verified data without authorization.
- Never bypasses workflow states.
- Never performs final Sage stock registration.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.domain.state_machine import DocumentStatus, RoleName
from app.models.auth import User
from app.models.batches import Approval, Batch, BatchDocument
from app.models.catalogue import Article
from app.models.documents import Document
from app.models.sage import SageMovement
from app.ocr.engine import OcrEngine
from app.schemas.batches import BatchDetailRead, BatchRead
from app.schemas.catalogue import ArticleRead
from app.schemas.documents import DocumentDetailRead, DocumentLineUpdate, DuplicateWarning
from app.schemas.sage import SageMovementRead
from app.services.audit import record_audit_log
from app.services.batches import (
    add_document_to_batch as svc_add_doc,
    create_batch as svc_create_batch,
    get_batch_detail as svc_batch_detail,
)
from app.services.catalogue import search_articles as svc_search_articles
from app.services.documents import (
    confirm_document as svc_confirm_doc,
    find_duplicate_warnings,
    get_document_with_relations,
    ingest_bon_image,
    to_document_detail,
    update_document_line,
)
from app.services.sage import _prepare_single_document, get_sage_connector
from sage_agent.adapter import SageConnector, SageSessionStatus


class DocumentValidationReport(BaseModel):
    """Deterministic readiness report for a Bon de sortie."""

    document_id: UUID
    document_number: str
    status: str
    is_valid: bool
    errors: list[str] = Field(default_factory=list)


class ReconciliationReport(BaseModel):
    """Batch reconciliation between StockFlow prepared documents and Sage movements."""

    batch_id: UUID
    batch_code: str
    total_documents: int
    prepared_in_sage: int
    registered_in_sage: int
    failed: int
    missing_sage_ref_doc_numbers: list[str] = Field(default_factory=list)
    movements: list[SageMovementRead] = Field(default_factory=list)


def _load_actor(db: Session, actor_user_id: UUID) -> User:
    user = db.scalar(
        select(User).options(joinedload(User.role)).where(User.id == actor_user_id)
    )
    if user is None or not user.is_active:
        raise PermissionError("Actor user not found or inactive")
    return user


def _require_manager(actor: User) -> None:
    if actor.role.name not in {RoleName.MANAGER.value, RoleName.ADMIN.value}:
        raise PermissionError("Only manager or admin can perform this operation")


def get_article_catalogue(db: Session, *, limit: int = 200) -> list[ArticleRead]:
    """Tool 1: Return active authorized Chahia articles."""
    rows = db.scalars(
        select(Article).where(Article.is_active.is_(True)).order_by(Article.code).limit(limit)
    ).all()
    return [ArticleRead.model_validate(r) for r in rows]


def search_article(db: Session, *, query: str, limit: int = 10) -> list[ArticleRead]:
    """Tool 2: Search articles deterministically and via RapidFuzz."""
    rows = svc_search_articles(db, query=query, limit=limit)
    return [ArticleRead.model_validate(r) for r in rows]


def process_document_image(
    db: Session,
    *,
    actor_user_id: UUID,
    image_path: str,
    client_idempotency_key: UUID,
    ocr_engine: OcrEngine | None = None,
) -> DocumentDetailRead:
    """Tool 3: Ingest a Bon image file confined under `storage_root` and execute OCR."""
    actor = _load_actor(db, actor_user_id)
    storage_root = Path(get_settings().storage_root).resolve()
    resolved = Path(image_path).resolve()
    if storage_root not in resolved.parents or not resolved.is_file():
        raise PermissionError("image_path must point to a valid file inside STORAGE_ROOT")
    image_bytes = resolved.read_bytes()
    res = ingest_bon_image(
        db,
        user=actor,
        image_bytes=image_bytes,
        client_idempotency_key=client_idempotency_key,
        ocr_engine=ocr_engine,
    )
    return res.document


def validate_document(db: Session, *, document_id: UUID) -> DocumentValidationReport:
    """Tool 4: Deterministically check whether a Bon is ready for confirmation."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise LookupError("Document not found")
    errors: list[str] = []
    if doc.section_id is None:
        errors.append("Missing factory section/department")
    if not doc.lines:
        errors.append("Document has zero article lines")
    for line in doc.lines:
        if line.article_id is None or not line.entered_article_code:
            errors.append(f"Line {line.line_index} missing verified catalogue article")
        if line.quantity is None or Decimal(line.quantity) <= 0:
            errors.append(f"Line {line.line_index} missing positive quantity")
        if not line.unit:
            errors.append(f"Line {line.line_index} missing unit")
    return DocumentValidationReport(
        document_id=doc.id,
        document_number=doc.document_number,
        status=doc.status,
        is_valid=len(errors) == 0,
        errors=errors,
    )


def correct_document_line(
    db: Session,
    *,
    actor_user_id: UUID,
    document_id: UUID,
    line_id: UUID,
    article_code: str | None = None,
    quantity: Decimal | None = None,
    unit: str | None = None,
    reason: str | None = None,
) -> DocumentDetailRead:
    """Tool 5: Apply an audited human correction to one article line."""
    actor = _load_actor(db, actor_user_id)
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise LookupError("Document not found")
    updated = update_document_line(
        db,
        doc=doc,
        line_id=line_id,
        payload=DocumentLineUpdate(
            article_code=article_code,
            quantity=quantity,
            unit=unit,
            reason=reason,
        ),
        actor=actor,
    )
    return to_document_detail(db, updated)


def confirm_document(
    db: Session,
    *,
    actor_user_id: UUID,
    document_id: UUID,
) -> DocumentDetailRead:
    """Tool 6: Confirm a validated Bon (`verified`)."""
    actor = _load_actor(db, actor_user_id)
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise LookupError("Document not found")
    confirmed = svc_confirm_doc(db, doc=doc, actor=actor)
    return to_document_detail(db, confirmed)


def create_batch(
    db: Session,
    *,
    actor_user_id: UUID,
    title: str,
    target_count: int = 40,
) -> BatchRead:
    """Tool 7: Create a shared warehouse batch (target 30-50 Bons)."""
    actor = _load_actor(db, actor_user_id)
    batch = svc_create_batch(db, title=title, target_count=target_count, actor=actor)
    return BatchRead.model_validate(batch)


def add_document_to_batch(
    db: Session,
    *,
    actor_user_id: UUID,
    batch_id: UUID,
    document_id: UUID,
) -> BatchDetailRead:
    """Tool 8: Add one verified Bon to an open batch."""
    actor = _load_actor(db, actor_user_id)
    return svc_add_doc(db, batch_id=batch_id, document_id=document_id, actor=actor)


def get_batch_summary(db: Session, *, batch_id: UUID) -> BatchDetailRead:
    """Tool 9: Return batch counts, contributors, duplicate warnings, and Bon list."""
    return svc_batch_detail(db, batch_id)


def check_duplicates(db: Session, *, document_id: UUID) -> list[DuplicateWarning]:
    """Tool 10: Check image SHA-256 duplicates for a Bon."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise LookupError("Document not found")
    return find_duplicate_warnings(db, doc)


def prepare_sage_document(
    db: Session,
    *,
    actor_user_id: UUID,
    document_id: UUID,
    connector: SageConnector | None = None,
) -> SageMovementRead:
    """Tool 11: Manager-authorized draft preparation for one Bon in Sage (never final Enregistrer)."""
    actor = _load_actor(db, actor_user_id)
    _require_manager(actor)
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise LookupError("Document not found")
    if doc.status != DocumentStatus.AWAITING_MANAGER.value:
        raise ValueError(
            f"Document '{doc.document_number}' must be 'awaiting_manager' (current: '{doc.status}')"
        )
    link = db.scalar(select(BatchDocument).where(BatchDocument.document_id == doc.id))
    mov = _prepare_single_document(
        db,
        doc=doc,
        batch_id=link.batch_id if link else None,
        session_id=None,
        connector=connector or get_sage_connector(),
        manager=actor,
    )
    db.commit()
    db.refresh(mov)
    return SageMovementRead.model_validate(mov)


def get_sage_session_status(connector: SageConnector | None = None) -> SageSessionStatus:
    """Tool 12: Check whether the authorized Sage X3 session and UI map are ready."""
    return (connector or get_sage_connector()).get_session_status()


def request_manager_approval(
    db: Session,
    *,
    actor_user_id: UUID,
    batch_id: UUID,
    note: str = "",
) -> dict[str, Any]:
    """Tool 13: Record an explicit request for the warehouse manager to review a batch."""
    actor = _load_actor(db, actor_user_id)
    detail = svc_batch_detail(db, batch_id)
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="batch.manager_approval_requested",
        entity_type="batch",
        entity_id=str(batch_id),
        details={"batch_code": detail.batch.batch_code, "note": note},
    )
    db.add(
        Approval(
            batch_id=batch_id,
            decision="approval_requested",
            comment=note or "Batch ready for manager review",
            decided_by=actor.id,
        )
    )
    db.commit()
    return {
        "batch_id": str(batch_id),
        "batch_code": detail.batch.batch_code,
        "status": detail.batch.status,
        "total_documents": detail.counts.total,
        "awaiting_manager": detail.counts.awaiting_manager,
    }


def reconcile_sage_movements(db: Session, *, batch_id: UUID) -> ReconciliationReport:
    """Tool 14: Compare StockFlow batch documents against Sage preparation records."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id))
    if batch is None:
        raise LookupError("Batch not found")

    detail = svc_batch_detail(db, batch_id)
    movements = [
        SageMovementRead.model_validate(m)
        for m in db.scalars(
            select(SageMovement).where(SageMovement.batch_id == batch_id)
        ).all()
    ]
    missing_refs = [
        d.document_number
        for d in detail.documents
        if d.status in {DocumentStatus.PREPARED_IN_SAGE.value, DocumentStatus.REGISTERED_IN_SAGE.value}
        and not d.sage_doc_ref
    ]
    return ReconciliationReport(
        batch_id=batch.id,
        batch_code=batch.batch_code,
        total_documents=detail.counts.total,
        prepared_in_sage=detail.counts.prepared_in_sage,
        registered_in_sage=detail.counts.registered_in_sage,
        failed=detail.counts.failed,
        missing_sage_ref_doc_numbers=missing_refs,
        movements=movements,
    )
