"""Backend service orchestrating Sage X3 draft preparation via SageConnector."""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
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
from app.models.documents import Attachment, Document
from app.models.sage import SageMovement, SageSession
from app.schemas.sage import (
    SageBatchPrepareResponse,
    SageBatchReportItem,
    SageBatchReportResponse,
    SageMovementRead,
)
from app.services.audit import record_audit_log
from app.services.storage import save_document_attachment
from sage_agent.adapter import (
    SageArticleLinePayload,
    SageConnector,
    SageDocumentPayload,
    open_batch_connector_session,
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


def _sync_batch_status_from_docs(db: Session, batch_id: UUID | None) -> None:
    """Recalculate batch status cleanly after retries or final registrations."""
    if batch_id is None:
        return
    batch = db.scalar(select(Batch).where(Batch.id == batch_id))
    if batch is None or batch.status in {BatchStatus.OPEN.value, BatchStatus.IN_REVIEW.value}:
        return

    docs = list(
        db.scalars(
            select(Document)
            .join(BatchDocument, BatchDocument.document_id == Document.id)
            .where(BatchDocument.batch_id == batch_id)
        ).all()
    )
    active_docs = [d for d in docs if d.status != DocumentStatus.REJECTED.value]
    if not active_docs:
        return

    statuses = {d.status for d in active_docs}
    if DocumentStatus.FAILED.value in statuses:
        batch.status = BatchStatus.PARTIAL_FAILURE.value
    elif all(d.status == DocumentStatus.REGISTERED_IN_SAGE.value for d in active_docs):
        batch.status = BatchStatus.COMPLETED.value
    elif all(
        d.status in {DocumentStatus.PREPARED_IN_SAGE.value, DocumentStatus.REGISTERED_IN_SAGE.value}
        for d in active_docs
    ):
        batch.status = BatchStatus.PREPARED.value


def _attach_sage_diagnostic(
    db: Session,
    *,
    doc_id: UUID,
    screenshot_path: str | None,
) -> UUID | None:
    if not screenshot_path:
        return None
    p = Path(screenshot_path)
    if not p.is_file():
        return None
    try:
        content = p.read_bytes()
        info = save_document_attachment(
            document_id=doc_id,
            kind="sage_diagnostic",
            content=content,
            ext=".png",
            mime_type="image/png",
        )
        att = Attachment(
            document_id=doc_id,
            kind="sage_diagnostic",
            storage_path=info.relative_path,
            mime_type=info.mime_type,
            byte_size=info.byte_size,
            sha256=info.sha256,
        )
        db.add(att)
        db.flush()
        return att.id
    except Exception:
        return None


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
                quantity_requested=Decimal(line.quantity_requested)
                if line.quantity_requested is not None
                else None,
                unit=line.unit or (art.unit if art else "UN"),
                lot_number=line.lot_number,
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
        record_audit_log(
            db,
            actor_user_id=manager.id,
            actor_type=manager.role.name,
            action="sage.prepare_already_exists",
            entity_type="document",
            entity_id=str(doc.id),
            details={"document_number": doc.document_number, "sage_doc_ref": existing_ref},
            ip_address=ip_address,
        )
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

    diag_att_id = _attach_sage_diagnostic(
        db, doc_id=doc.id, screenshot_path=result.screenshot_path
    )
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
        screenshot_attachment_id=diag_att_id,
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
    """Prepare each approved/failed Bon sequentially with per-Bon commits."""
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
        db.commit()
        raise ValueError(session_status.message)

    batch.status = BatchStatus.PREPARING.value
    record_audit_log(
        db,
        actor_user_id=manager.id,
        actor_type=manager.role.name,
        action="sage.batch_prepare_started",
        entity_type="batch",
        entity_id=str(batch.id),
        details={"batch_code": batch.batch_code},
        ip_address=ip_address,
    )
    db.commit()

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

    movements: list[SageMovement] = []
    prepared_count = 0
    already_exists_count = 0
    failed_count = 0
    target_states = {DocumentStatus.AWAITING_MANAGER.value, DocumentStatus.FAILED.value}

    with open_batch_connector_session(connector):
        for link in links:
            doc = docs_by_id.get(link.document_id)
            if doc is None or doc.status not in target_states:
                continue
            try:
                mov = _prepare_single_document(
                    db,
                    doc=doc,
                    batch_id=batch.id,
                    session_id=sage_session.id,
                    connector=connector,
                    manager=manager,
                    ip_address=ip_address,
                )
                db.commit()
            except Exception as exc:
                db.rollback()
                # Reload doc and mark failed safely without losing prior Bons in this batch
                doc_reloaded = db.scalar(select(Document).where(Document.id == link.document_id))
                attempt_count = (
                    db.scalar(
                        select(func.count(SageMovement.id)).where(
                            SageMovement.document_id == link.document_id
                        )
                    )
                    or 0
                )
                if doc_reloaded is not None:
                    doc_reloaded.status = DocumentStatus.FAILED.value
                    doc_reloaded.version += 1
                mov = SageMovement(
                    document_id=link.document_id,
                    batch_id=batch.id,
                    sage_session_id=sage_session.id,
                    idempotency_key=f"sage-prep-{link.document_id}-attempt-{attempt_count + 1}",
                    attempt_number=attempt_count + 1,
                    status="failed",
                    error_code="UNEXPECTED_PREP_ERROR",
                    error_message=str(exc)[:1000],
                    execution_log={"steps": []},
                )
                db.add(mov)
                db.commit()

            movements.append(mov)
            if mov.status == "prepared_draft":
                prepared_count += 1
            elif mov.status == "already_exists":
                already_exists_count += 1
            else:
                failed_count += 1

    # Recompute overall batch state from ALL active documents in batch
    sage_session.ended_at = datetime.now(timezone.utc)
    _sync_batch_status_from_docs(db, batch.id)
    record_audit_log(
        db,
        actor_user_id=manager.id,
        actor_type=manager.role.name,
        action="sage.batch_prepare_finished",
        entity_type="batch",
        entity_id=str(batch.id),
        details={
            "batch_code": batch.batch_code,
            "batch_status": batch.status,
            "prepared_count": prepared_count,
            "already_exists_count": already_exists_count,
            "failed_count": failed_count,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(batch)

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
    batch_id = link.batch_id if link else None
    mov = _prepare_single_document(
        db,
        doc=doc,
        batch_id=batch_id,
        session_id=None,
        connector=connector,
        manager=manager,
        ip_address=ip_address,
    )
    _sync_batch_status_from_docs(db, batch_id)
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
    doc = db.scalar(
        select(Document).options(selectinload(Document.lines)).where(Document.id == document_id)
    )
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
    link = db.scalar(select(BatchDocument).where(BatchDocument.document_id == doc.id))
    _sync_batch_status_from_docs(db, link.batch_id if link else None)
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
                last_error=(
                    last_mov.error_message
                    if last_mov and doc.status == DocumentStatus.FAILED.value
                    else None
                ),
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
