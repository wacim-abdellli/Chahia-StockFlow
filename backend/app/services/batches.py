"""Batch management (30-50 Bons, multi-worker submissions) and manager approvals."""

import uuid
from collections import Counter
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.domain.state_machine import (
    BatchStatus,
    DocumentStatus,
    RoleName,
    validate_document_transition,
)
from app.models.auth import User
from app.models.batches import Approval, Batch, BatchDocument
from app.models.documents import Document
from app.schemas.batches import (
    ApprovalRead,
    BatchDetailRead,
    BatchRead,
    BatchStatusCounts,
)
from app.services.audit import record_audit_log
from app.services.documents import to_document_summary


def _generate_batch_code(db: Session) -> str:
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    count = db.scalar(select(func.count(Batch.id))) or 0
    return f"BATCH-{today}-{count + 1:03d}-{uuid.uuid4().hex[:3].upper()}"


def create_batch(
    db: Session,
    *,
    title: str,
    target_count: int,
    actor: User,
    ip_address: str | None = None,
) -> Batch:
    """Create an open batch for up to ~50 Bons contributed by multiple workers."""
    batch = Batch(
        batch_code=_generate_batch_code(db),
        title=title.strip(),
        status=BatchStatus.OPEN.value,
        target_count=target_count,
        created_by=actor.id,
    )
    db.add(batch)
    db.flush()

    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="batch.created",
        entity_type="batch",
        entity_id=str(batch.id),
        details={"batch_code": batch.batch_code, "target_count": target_count},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(batch)
    return batch


def add_document_to_batch(
    db: Session,
    *,
    batch_id: UUID,
    document_id: UUID,
    actor: User,
    ip_address: str | None = None,
) -> BatchDetailRead:
    """Attach a verified Bon to an open batch, preserving 1-Bon-to-1-batch invariant."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id))
    if batch is None:
        raise LookupError("Batch not found")
    if batch.status != BatchStatus.OPEN.value:
        raise ValueError(f"Batch '{batch.batch_code}' is '{batch.status}' and cannot accept new Bons")

    doc = db.scalar(select(Document).where(Document.id == document_id))
    if doc is None:
        raise LookupError("Document not found")

    existing_link = db.scalar(
        select(BatchDocument).where(BatchDocument.document_id == document_id)
    )
    if existing_link is not None:
        raise FileExistsError(f"Document '{doc.document_number}' is already assigned to a batch")

    if doc.status != DocumentStatus.VERIFIED.value:
        raise ValueError(
            f"Document '{doc.document_number}' must be 'verified' before batching (current: '{doc.status}')"
        )

    max_seq = (
        db.scalar(
            select(func.max(BatchDocument.sequence_no)).where(BatchDocument.batch_id == batch_id)
        )
        or 0
    )
    link = BatchDocument(
        batch_id=batch.id,
        document_id=doc.id,
        sequence_no=max_seq + 1,
        added_by=actor.id,
    )
    db.add(link)

    validate_document_transition(
        DocumentStatus(doc.status),
        DocumentStatus.BATCHED,
        actor_role=RoleName(actor.role.name),
    )
    doc.status = DocumentStatus.BATCHED.value
    doc.version += 1

    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="batch.document_added",
        entity_type="batch",
        entity_id=str(batch.id),
        details={
            "batch_code": batch.batch_code,
            "document_id": str(doc.id),
            "document_number": doc.document_number,
            "sequence_no": link.sequence_no,
        },
        ip_address=ip_address,
    )
    db.commit()
    return get_batch_detail(db, batch.id)


def submit_batch_for_review(
    db: Session,
    *,
    batch_id: UUID,
    actor: User,
    ip_address: str | None = None,
) -> BatchDetailRead:
    """Lock an open batch and move its Bons to `awaiting_manager`."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id))
    if batch is None:
        raise LookupError("Batch not found")
    if batch.status != BatchStatus.OPEN.value:
        raise ValueError(f"Batch '{batch.batch_code}' cannot be submitted from '{batch.status}'")

    docs = list(
        db.scalars(
            select(Document)
            .join(BatchDocument, BatchDocument.document_id == Document.id)
            .where(BatchDocument.batch_id == batch_id)
        ).all()
    )
    if not docs:
        raise ValueError("Cannot submit an empty batch")

    for doc in docs:
        validate_document_transition(
            DocumentStatus(doc.status),
            DocumentStatus.AWAITING_MANAGER,
            actor_role=RoleName(actor.role.name),
        )
        doc.status = DocumentStatus.AWAITING_MANAGER.value
        doc.version += 1

    batch.status = BatchStatus.IN_REVIEW.value
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="batch.submitted",
        entity_type="batch",
        entity_id=str(batch.id),
        details={"batch_code": batch.batch_code, "document_count": len(docs)},
        ip_address=ip_address,
    )
    db.commit()
    return get_batch_detail(db, batch.id)


def approve_batch_for_sage(
    db: Session,
    *,
    batch_id: UUID,
    comment: str | None,
    manager: User,
    ip_address: str | None = None,
) -> BatchDetailRead:
    """Manager approves a reviewed batch so Sage preparation can proceed."""
    batch = db.scalar(select(Batch).where(Batch.id == batch_id))
    if batch is None:
        raise LookupError("Batch not found")
    if batch.status != BatchStatus.IN_REVIEW.value:
        raise ValueError(f"Batch '{batch.batch_code}' must be 'in_review' before approval")

    docs = list(
        db.scalars(
            select(Document)
            .join(BatchDocument, BatchDocument.document_id == Document.id)
            .where(BatchDocument.batch_id == batch_id)
        ).all()
    )
    blocking = [
        d.document_number
        for d in docs
        if d.status not in {DocumentStatus.AWAITING_MANAGER.value, DocumentStatus.REJECTED.value}
    ]
    if blocking:
        raise ValueError(
            f"Batch contains unready documents: {', '.join(blocking[:5])}"
        )

    batch.status = BatchStatus.APPROVED_FOR_SAGE.value
    batch.approved_by = manager.id
    batch.approved_at = datetime.now(timezone.utc)

    db.add(
        Approval(
            batch_id=batch.id,
            decision="approved",
            comment=comment,
            decided_by=manager.id,
        )
    )
    record_audit_log(
        db,
        actor_user_id=manager.id,
        actor_type=manager.role.name,
        action="batch.approved_for_sage",
        entity_type="batch",
        entity_id=str(batch.id),
        details={"batch_code": batch.batch_code, "comment": comment},
        ip_address=ip_address,
    )
    db.commit()
    return get_batch_detail(db, batch.id)


def reject_or_return_document(
    db: Session,
    *,
    document_id: UUID,
    return_for_correction: bool,
    comment: str,
    manager: User,
    ip_address: str | None = None,
) -> ApprovalRead:
    """Manager rejects a Bon or returns it to `needs_correction` with an audit trail."""
    doc = db.scalar(select(Document).where(Document.id == document_id))
    if doc is None:
        raise LookupError("Document not found")

    target = (
        DocumentStatus.NEEDS_CORRECTION if return_for_correction else DocumentStatus.REJECTED
    )
    validate_document_transition(
        DocumentStatus(doc.status),
        target,
        actor_role=RoleName(manager.role.name),
    )
    doc.status = target.value
    doc.version += 1

    if return_for_correction:
        link = db.scalar(
            select(BatchDocument).where(BatchDocument.document_id == doc.id)
        )
        if link is not None:
            db.delete(link)

    decision = "returned_for_correction" if return_for_correction else "rejected"
    approval = Approval(
        document_id=doc.id,
        decision=decision,
        comment=comment,
        decided_by=manager.id,
    )
    db.add(approval)
    db.flush()

    record_audit_log(
        db,
        actor_user_id=manager.id,
        actor_type=manager.role.name,
        action=f"document.{decision}",
        entity_type="document",
        entity_id=str(doc.id),
        details={"document_number": doc.document_number, "comment": comment},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(approval)
    return ApprovalRead.model_validate(approval)


def get_batch_detail(db: Session, batch_id: UUID) -> BatchDetailRead:
    """Build operational batch view with per-status counts, contributors, and duplicate alerts."""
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
    docs_by_id: dict[UUID, Document] = {}
    if doc_ids:
        loaded = db.scalars(
            select(Document)
            .options(selectinload(Document.lines))
            .where(Document.id.in_(doc_ids))
        ).all()
        docs_by_id = {d.id: d for d in loaded}

    ordered_docs = [docs_by_id[link.document_id] for link in links if link.document_id in docs_by_id]
    status_counter = Counter(doc.status for doc in ordered_docs)

    user_ids = {doc.submitted_by for doc in ordered_docs} | {link.added_by for link in links}
    usernames: list[str] = []
    if user_ids:
        usernames = list(
            db.scalars(
                select(User.username).where(User.id.in_(user_ids)).order_by(User.username)
            ).all()
        )

    sha_counts = Counter(doc.image_sha256 for doc in ordered_docs)
    bon_num_counts = Counter(
        doc.paper_bon_number for doc in ordered_docs if doc.paper_bon_number
    )
    warnings: list[str] = []
    for sha, count in sha_counts.items():
        if count > 1:
            warnings.append(f"Duplicate image SHA-256 ({sha[:12]}...) appears {count} times")
    for bon_num, count in bon_num_counts.items():
        if count > 1:
            warnings.append(f"Duplicate paper Bon number '{bon_num}' appears {count} times")

    counts = BatchStatusCounts(
        total=len(ordered_docs),
        batched=status_counter.get(DocumentStatus.BATCHED.value, 0),
        awaiting_manager=status_counter.get(DocumentStatus.AWAITING_MANAGER.value, 0),
        preparing_in_sage=status_counter.get(DocumentStatus.PREPARING_IN_SAGE.value, 0),
        prepared_in_sage=status_counter.get(DocumentStatus.PREPARED_IN_SAGE.value, 0),
        registered_in_sage=status_counter.get(DocumentStatus.REGISTERED_IN_SAGE.value, 0),
        needs_correction=status_counter.get(DocumentStatus.NEEDS_CORRECTION.value, 0),
        rejected=status_counter.get(DocumentStatus.REJECTED.value, 0),
        failed=status_counter.get(DocumentStatus.FAILED.value, 0),
    )

    return BatchDetailRead(
        batch=BatchRead.model_validate(batch),
        counts=counts,
        contributor_usernames=usernames,
        duplicate_warnings=warnings,
        documents=[to_document_summary(doc) for doc in ordered_docs],
    )
