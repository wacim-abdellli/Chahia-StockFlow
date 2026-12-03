"""Backend service orchestrating Sage X3 draft preparation via SageConnector."""

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.domain.state_machine import (
    BatchStatus,
    DocumentStatus,
    RoleName,
    validate_document_transition,
)
from app.models.auth import User
from app.models.batches import Approval, Batch, BatchDocument
from app.models.catalogue import Article, Section
from app.models.documents import Document
from app.models.sage import SageMovement, SageSession
from app.schemas.sage import (
    SageBatchPrepareResponse,
    SageBatchReportItem,
    SageBatchReportResponse,
    SageMovementRead,
)
from app.services.audit import record_audit_log
from sage_agent.adapter import (
    SageArticleLinePayload,
    SageConnector,
    SageDocumentPayload,
)
from sage_agent.orchestrator import PlaywrightSageConnector


def get_sage_connector() -> SageConnector:
    """Instantiate configured SageConnector (overridable in tests)."""
    settings = get_settings()
    return PlaywrightSageConnector(
        base_url=settings.sage_base_url or None,
        environment=settings.sage_environment,
        storage_state_path=settings.sage_storage_state_path or None,
        headless=True,
    )


def _build_sage_payload(db: Session, doc: Document) -> SageDocumentPayload:
    section = (
        db.scalar(select(Section).where(Section.id == doc.section_id))
        if doc.section_id
        else None
    )
    article_ids = [line.article_id for line in doc.lines if line.article_id]
    articles_by_id = (
        {
            a.id: a
            for a in db.scalars(select(Article).where(Article.id.in_(article_ids))).all()
        }
        if article_ids
        else {}
    )
    lines: list[SageArticleLinePayload] = []
    for line in doc.lines:
        if not line.entered_article_code or line.quantity is None or Decimal(line.quantity) <= 0:
            raise ValueError(f"Document {doc.document_number} line {line.line_index} is incomplete")
        art = articles_by_id.get(line.article_id) if line.article_id else None
        lines.append(
            SageArticleLinePayload(
                line_index=line.line_index,
                article_code=line.entered_article_code,
                quantity=Decimal(line.quantity),
                unit=line.unit or (art.unit if art else "UN"),
                movement_family=art.movement_family if art else None,
            )
        )
    if not lines:
        raise ValueError(f"Document {doc.document_number} has no article lines")

    return SageDocumentPayload(
        document_id=doc.id,
        document_number=doc.document_number,
        paper_bon_number=doc.paper_bon_number,
        idempotency_key=f"sage-prep-{doc.id}",
        section_code=section.code if section else None,
        sage_section_code=section.sage_section_code if section else None,
        bon_date=doc.bon_date,
        lines=lines,
    )


def _prepare_single_document(
    db: Session,
    *,
    doc: Document,
    batch_id: UUID | None,
    session_id: UUID | None,
    connector: SageConnector,
    manager: User,
    ip_address: str | None = None,
) -> SageMovement:
    """Prepare one independent Bon in Sage X3, respecting idempotency and read-back."""
    payload = _build_sage_payload(db, doc)

    attempt_count = (
        db.scalar(
            select(func.count(SageMovement.id)).where(SageMovement.document_id == doc.id)
        )
        or 0
    )
    idem_key = f"{payload.idempotency_key}-attempt-{attempt_count + 1}"

    # Check if already created in Sage before invoking preparation
    existing_ref = connector.check_document_exists(payload)
    if existing_ref:
        if doc.status == DocumentStatus.AWAITING_MANAGER.value:
            validate_document_transition(
                DocumentStatus(doc.status),
                DocumentStatus.PREPARING_IN_SAGE,
                actor_role=RoleName(manager.role.name),
            )
            doc.status = DocumentStatus.PREPARING_IN_SAGE.value
        if doc.status in {DocumentStatus.PREPARING_IN_SAGE.value, DocumentStatus.FAILED.value}:
            if doc.status == DocumentStatus.FAILED.value:
                validate_document_transition(
                    DocumentStatus.FAILED,
                    DocumentStatus.PREPARING_IN_SAGE,
                    actor_role=RoleName(manager.role.name),
                )
            validate_document_transition(
                DocumentStatus.PREPARING_IN_SAGE, DocumentStatus.PREPARED_IN_SAGE
            )
            doc.status = DocumentStatus.PREPARED_IN_SAGE.value
        doc.sage_doc_ref = existing_ref
        doc.version += 1

        movement = SageMovement(
            document_id=doc.id,
            batch_id=batch_id,
            sage_session_id=session_id,
            idempotency_key=idem_key,
            attempt_number=attempt_count + 1,
            status="already_exists",
            sage_doc_ref=existing_ref,
            execution_log={"steps": [{"step": "pre_check", "status": "already_exists"}]},
        )
        db.add(movement)
        db.flush()
        return movement

    validate_document_transition(
        DocumentStatus(doc.status),
        DocumentStatus.PREPARING_IN_SAGE,
        actor_role=RoleName(manager.role.name),
    )
    doc.status = DocumentStatus.PREPARING_IN_SAGE.value
    doc.version += 1
    db.flush()

    result = connector.prepare_document(payload)
    if result.status in {"prepared_draft", "already_exists"}:
        validate_document_transition(
            DocumentStatus.PREPARING_IN_SAGE, DocumentStatus.PREPARED_IN_SAGE
        )
        doc.status = DocumentStatus.PREPARED_IN_SAGE.value
        doc.sage_doc_ref = result.sage_doc_ref
    else:
        validate_document_transition(DocumentStatus.PREPARING_IN_SAGE, DocumentStatus.FAILED)
        doc.status = DocumentStatus.FAILED.value
    doc.version += 1

    movement = SageMovement(
        document_id=doc.id,
        batch_id=batch_id,
        sage_session_id=session_id,
        idempotency_key=idem_key,
        attempt_number=attempt_count + 1,
        status=result.status,
        sage_doc_ref=result.sage_doc_ref,
        error_code=result.error_code,
        error_message=result.error_message,
        execution_log={"steps": result.execution_log},
    )
    db.add(movement)
    db.flush()

    record_audit_log(
        db,
        actor_user_id=manager.id,
        actor_type=manager.role.name,
        action=f"sage.prepare_{result.status}",
        entity_type="document",
        entity_id=str(doc.id),
        details={
            "document_number": doc.document_number,
            "sage_doc_ref": result.sage_doc_ref,
            "error_code": result.error_code,
        },
        ip_address=ip_address,
    )
    return movement


def prepare_batch_in_sage(
    db: Session,
    *,
    batch_id: UUID,
    connector: SageConnector,
    manager: User,
    ip_address: str | None = None,
) -> SageBatchPrepareResponse:
    """Prepare each approved Bon in an approved batch sequentially (never final registration)."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id))
    if batch is None:
        raise LookupError("Batch not found")
    if batch.status not in {
        BatchStatus.APPROVED_FOR_SAGE.value,
        BatchStatus.PARTIAL_FAILURE.value,
    }:
        raise ValueError(
            f"Batch '{batch.batch_code}' must be 'approved_for_sage' before preparation "
            f"(current: '{batch.status}')"
        )

    session_status = connector.get_session_status()
    sage_session = SageSession(
        operator_user_id=manager.id,
        environment=session_status.environment,
        status="active" if session_status.is_authenticated else "locked",
    )
    db.add(sage_session)
    db.flush()

    if not session_status.ui_map_verified or not session_status.is_authenticated:
        raise ValueError(session_status.message)

    batch.status = BatchStatus.PREPARING.value
    links = list(
        db.scalars(
            select(BatchDocument)
            .where(BatchDocument.batch_id == batch_id)
            .order_by(BatchDocument.sequence_no)
        ).all()
    )
    doc_ids = [link.document_id for link in links]
    docs_by_id = {
        d.id: d
        for d in db.scalars(
            select(Document).options(selectinload(Document.lines)).where(Document.id.in_(doc_ids))
        ).all()
    }

    movements: list[SageMovement] = []
    prepared_count = 0
    already_exists_count = 0
    failed_count = 0

    for link in links:
        doc = docs_by_id.get(link.document_id)
        if doc is None or doc.status != DocumentStatus.AWAITING_MANAGER.value:
            continue
        mov = _prepare_single_document(
            db,
            doc=doc,
            batch_id=batch.id,
            session_id=sage_session.id,
            connector=connector,
            manager=manager,
            ip_address=ip_address,
        )
        movements.append(mov)
        if mov.status == "prepared_draft":
            prepared_count += 1
        elif mov.status == "already_exists":
            already_exists_count += 1
        else:
            failed_count += 1

    batch.status = (
        BatchStatus.PARTIAL_FAILURE.value if failed_count > 0 else BatchStatus.PREPARED.value
    )
    sage_session.ended_at = datetime.now(timezone.utc)
    db.commit()

    return SageBatchPrepareResponse(
        batch_id=batch.id,
        batch_code=batch.batch_code,
        batch_status=batch.status,
        total_targeted=len(movements),
        prepared_count=prepared_count,
        already_exists_count=already_exists_count,
        failed_count=failed_count,
        movements=[SageMovementRead.model_validate(m) for m in movements],
    )


def retry_document_in_sage(
    db: Session,
    *,
    document_id: UUID,
    connector: SageConnector,
    manager: User,
    ip_address: str | None = None,
) -> SageMovementRead:
    """Safely retry a failed Bon after checking Sage read-back to avoid duplicates."""
    doc = db.scalar(
        select(Document).options(selectinload(Document.lines)).where(Document.id == document_id)
    )
    if doc is None:
        raise LookupError("Document not found")
    if doc.status != DocumentStatus.FAILED.value:
        raise ValueError(f"Only 'failed' documents can be retried (current: '{doc.status}')")

    link = db.scalar(select(BatchDocument).where(BatchDocument.document_id == doc.id))
    mov = _prepare_single_document(
        db,
        doc=doc,
        batch_id=link.batch_id if link else None,
        session_id=None,
        connector=connector,
        manager=manager,
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(mov)
    return SageMovementRead.model_validate(mov)


def mark_document_registered(
    db: Session,
    *,
    document_id: UUID,
    sage_doc_ref: str | None,
    comment: str | None,
    manager: User,
    ip_address: str | None = None,
) -> Document:
    """Manager-only reconciliation after manually clicking final Enregistrer in Sage X3."""
    doc = db.scalar(select(Document).where(Document.id == document_id))
    if doc is None:
        raise LookupError("Document not found")

    validate_document_transition(
        DocumentStatus(doc.status),
        DocumentStatus.REGISTERED_IN_SAGE,
        actor_role=RoleName(manager.role.name),
    )
    resolved_ref = (sage_doc_ref or doc.sage_doc_ref or "").strip()
    if not resolved_ref:
        raise ValueError("sage_doc_ref is required to mark a Bon as registered_in_sage")

    doc.sage_doc_ref = resolved_ref
    doc.status = DocumentStatus.REGISTERED_IN_SAGE.value
    doc.version += 1

    db.add(
        Approval(
            document_id=doc.id,
            decision="registered_in_sage",
            comment=comment,
            decided_by=manager.id,
        )
    )
    latest_mov = db.scalar(
        select(SageMovement)
        .where(SageMovement.document_id == doc.id)
        .order_by(desc(SageMovement.created_at))
    )
    if latest_mov is not None:
        latest_mov.status = "registered_by_manager"
        latest_mov.sage_doc_ref = resolved_ref

    record_audit_log(
        db,
        actor_user_id=manager.id,
        actor_type=manager.role.name,
        action="sage.manager_registered",
        entity_type="document",
        entity_id=str(doc.id),
        details={"document_number": doc.document_number, "sage_doc_ref": resolved_ref},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(doc)
    return doc


def build_batch_preparation_report(db: Session, *, batch_id: UUID) -> SageBatchReportResponse:
    """Generate a structured preparation report showing every Bon's Sage state and resume status."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id))
    if batch is None:
        raise LookupError("Batch not found")

    links = list(
        db.scalars(
            select(BatchDocument)
            .where(BatchDocument.batch_id == batch_id)
            .order_by(BatchDocument.sequence_no)
        ).all()
    )
    doc_ids = [link.document_id for link in links]
    docs_by_id = (
        {
            d.id: d
            for d in db.scalars(
                select(Document).options(selectinload(Document.lines)).where(Document.id.in_(doc_ids))
            ).all()
        }
        if doc_ids
        else {}
    )
    movements = (
        list(
            db.scalars(
                select(SageMovement)
                .where(SageMovement.document_id.in_(doc_ids))
                .order_by(SageMovement.attempt_number)
            ).all()
        )
        if doc_ids
        else []
    )
    movs_by_doc: dict[UUID, list[SageMovement]] = {}
    for m in movements:
        movs_by_doc.setdefault(m.document_id, []).append(m)

    items: list[SageBatchReportItem] = []
    awaiting = prepared = registered = failed = rejected = 0

    for link in links:
        doc = docs_by_id.get(link.document_id)
        if doc is None:
            continue
        doc_movs = movs_by_doc.get(doc.id, [])
        last_mov = doc_movs[-1] if doc_movs else None

        if doc.status == DocumentStatus.AWAITING_MANAGER.value:
            awaiting += 1
        elif doc.status == DocumentStatus.PREPARED_IN_SAGE.value:
            prepared += 1
        elif doc.status == DocumentStatus.REGISTERED_IN_SAGE.value:
            registered += 1
        elif doc.status == DocumentStatus.FAILED.value:
            failed += 1
        elif doc.status == DocumentStatus.REJECTED.value:
            rejected += 1

        items.append(
            SageBatchReportItem(
                document_id=doc.id,
                document_number=doc.document_number,
                paper_bon_number=doc.paper_bon_number,
                status=doc.status,
                line_count=len(doc.lines),
                sage_doc_ref=doc.sage_doc_ref,
                attempt_count=len(doc_movs),
                last_error=last_mov.error_message if last_mov and doc.status == DocumentStatus.FAILED.value else None,
            )
        )

    return SageBatchReportResponse(
        batch_id=batch.id,
        batch_code=batch.batch_code,
        batch_status=batch.status,
        total_documents=len(items),
        awaiting_manager=awaiting,
        prepared_in_sage=prepared,
        registered_in_sage=registered,
        failed=failed,
        rejected=rejected,
        can_resume=(awaiting > 0 or failed > 0),
        items=items,
    )
