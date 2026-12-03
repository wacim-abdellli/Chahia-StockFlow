"""Document ingestion, OCR orchestration, line corrections, deletion, and worker confirmation."""

import shutil
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.domain.state_machine import (
    DocumentStatus,
    RoleName,
    validate_document_transition,
)
from app.models.auth import User
from app.models.batches import Approval, BatchDocument
from app.models.catalogue import Article, Section
from app.models.documents import (
    Attachment,
    CorrectionHistory,
    Document,
    DocumentLine,
    OcrResult,
)
from app.ocr.engine import OcrEngine, OcrOutput, get_ocr_engine
from app.ocr.parser import parse_ocr_output
from app.ocr.preprocessor import preprocess_bon_image, rotate_image_bytes_clockwise
from app.schemas.batches import ApprovalRead
from app.schemas.documents import (
    AttachmentRead,
    CorrectionHistoryRead,
    DocumentDetailRead,
    DocumentHeaderUpdate,
    DocumentLineCreate,
    DocumentLineRead,
    DocumentLineUpdate,
    DocumentSummaryRead,
    DocumentUploadResponse,
    DuplicateWarning,
    OcrResultRead,
)
from app.services.audit import record_audit_log
from app.services.storage import (
    compute_sha256,
    read_attachment_bytes,
    save_document_attachment,
    validate_image_bytes,
)


def assert_document_access(doc: Document, actor: User) -> None:
    """Restrict workers to their own Bons while allowing managers/admins full access."""
    if actor.role.name == RoleName.WORKER.value and doc.submitted_by != actor.id:
        raise PermissionError("Workers may only view or edit their own Bons de sortie")


def _generate_document_number() -> str:
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"BON-{today}-{uuid.uuid4().hex[:8].upper()}"


def find_duplicate_warnings(db: Session, doc: Document) -> list[DuplicateWarning]:
    """Detect other non-rejected documents sharing the same image SHA-256."""
    matches = db.scalars(
        select(Document).where(
            Document.image_sha256 == doc.image_sha256,
            Document.id != doc.id,
            Document.status != DocumentStatus.REJECTED.value,
        )
    ).all()
    return [
        DuplicateWarning(
            existing_document_id=other.id,
            existing_document_number=other.document_number,
            existing_status=other.status,
            reason="Identical image SHA-256 already submitted",
        )
        for other in matches
    ]


def get_latest_return_comments(db: Session, document_ids: list[UUID]) -> dict[UUID, str]:
    """Fetch the latest manager return/rejection comment per document ID."""
    if not document_ids:
        return {}
    rows = db.scalars(
        select(Approval)
        .where(
            Approval.document_id.in_(document_ids),
            Approval.decision.in_(["returned_for_correction", "rejected"]),
        )
        .order_by(desc(Approval.decided_at))
    ).all()
    comments: dict[UUID, str] = {}
    for row in rows:
        if row.document_id and row.document_id not in comments and row.comment:
            comments[row.document_id] = row.comment
    return comments


def to_document_detail(db: Session, doc: Document) -> DocumentDetailRead:
    """Serialize a Document with lines, attachments, corrections, approvals, OCR, and duplicates."""
    approvals = list(
        db.scalars(
            select(Approval)
            .where(Approval.document_id == doc.id)
            .order_by(desc(Approval.decided_at))
        ).all()
    )
    ocr_results = list(
        db.scalars(
            select(OcrResult)
            .where(OcrResult.document_id == doc.id)
            .order_by(desc(OcrResult.created_at))
        ).all()
    )
    latest_return_comment = next(
        (
            a.comment
            for a in approvals
            if a.decision in {"returned_for_correction", "rejected"} and a.comment
        ),
        None,
    )
    return DocumentDetailRead(
        id=doc.id,
        document_number=doc.document_number,
        paper_bon_number=doc.paper_bon_number,
        client_idempotency_key=doc.client_idempotency_key,
        image_sha256=doc.image_sha256,
        section_id=doc.section_id,
        bon_date=doc.bon_date,
        has_signature=doc.has_signature,
        status=doc.status,
        submitted_by=doc.submitted_by,
        verified_by=doc.verified_by,
        verified_at=doc.verified_at,
        sage_doc_ref=doc.sage_doc_ref,
        version=doc.version,
        lines=[DocumentLineRead.model_validate(line) for line in doc.lines],
        attachments=[AttachmentRead.model_validate(att) for att in doc.attachments],
        corrections=[CorrectionHistoryRead.model_validate(c) for c in doc.corrections],
        approvals=[ApprovalRead.model_validate(a) for a in approvals],
        latest_return_comment=latest_return_comment,
        ocr_results=[OcrResultRead.model_validate(o) for o in ocr_results],
        duplicate_warnings=find_duplicate_warnings(db, doc),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def to_document_summary(
    doc: Document,
    *,
    latest_return_comment: str | None = None,
) -> DocumentSummaryRead:
    """Serialize compact Document summary with review line count."""
    return DocumentSummaryRead(
        id=doc.id,
        document_number=doc.document_number,
        paper_bon_number=doc.paper_bon_number,
        section_id=doc.section_id,
        bon_date=doc.bon_date,
        has_signature=doc.has_signature,
        status=doc.status,
        submitted_by=doc.submitted_by,
        verified_by=doc.verified_by,
        verified_at=doc.verified_at,
        sage_doc_ref=doc.sage_doc_ref,
        line_count=len(doc.lines),
        needs_review_count=sum(1 for line in doc.lines if line.needs_review),
        latest_return_comment=latest_return_comment,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def get_document_with_relations(db: Session, document_id: UUID) -> Document | None:
    """Load Document with lines, attachments, and correction history."""
    return db.scalar(
        select(Document)
        .options(
            selectinload(Document.lines),
            selectinload(Document.attachments),
            selectinload(Document.corrections),
        )
        .where(Document.id == document_id)
        .execution_options(populate_existing=True)
    )


def ingest_bon_image(
    db: Session,
    *,
    user: User,
    image_bytes: bytes,
    client_idempotency_key: UUID,
    ocr_engine: OcrEngine | None = None,
    ip_address: str | None = None,
    run_ocr: bool = True,
    rotate_deg: int = 0,
) -> DocumentUploadResponse:
    """Persist immutable Bon image, detect duplicates, and run OpenCV + OCR extraction."""
    existing = db.scalar(
        select(Document)
        .options(
            selectinload(Document.lines),
            selectinload(Document.attachments),
            selectinload(Document.corrections),
        )
        .where(
            Document.client_idempotency_key == client_idempotency_key,
            Document.submitted_by == user.id,
        )
    )
    if existing is not None:
        warnings = find_duplicate_warnings(db, existing)
        return DocumentUploadResponse(
            document=to_document_detail(db, existing),
            idempotent_replay=True,
            duplicate_warnings=warnings,
        )

    ext, mime_type = validate_image_bytes(image_bytes)
    if rotate_deg % 360 != 0:
        out_fmt = "PNG" if ext == ".png" else "JPEG"
        image_bytes = rotate_image_bytes_clockwise(image_bytes, rotate_deg, output_format=out_fmt)
        ext, mime_type = validate_image_bytes(image_bytes)
    image_sha = compute_sha256(image_bytes)

    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        document_number=_generate_document_number(),
        client_idempotency_key=client_idempotency_key,
        image_sha256=image_sha,
        status=DocumentStatus.DRAFT.value,
        submitted_by=user.id,
    )
    db.add(doc)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing_retry = db.scalar(
            select(Document)
            .options(
                selectinload(Document.lines),
                selectinload(Document.attachments),
                selectinload(Document.corrections),
            )
            .where(
                Document.client_idempotency_key == client_idempotency_key,
                Document.submitted_by == user.id,
            )
        )
        if existing_retry is not None:
            warnings = find_duplicate_warnings(db, existing_retry)
            return DocumentUploadResponse(
                document=to_document_detail(db, existing_retry),
                idempotent_replay=True,
                duplicate_warnings=warnings,
            )
        raise ValueError("Duplicate idempotency key conflicts with an existing submission")

    orig_file = save_document_attachment(
        document_id=doc.id,
        kind="original",
        content=image_bytes,
        ext=ext,
        mime_type=mime_type,
    )
    db.add(
        Attachment(
            document_id=doc.id,
            kind="original",
            storage_path=orig_file.relative_path,
            mime_type=orig_file.mime_type,
            byte_size=orig_file.byte_size,
            sha256=orig_file.sha256,
        )
    )

    if run_ocr:
        validate_document_transition(DocumentStatus(doc.status), DocumentStatus.PROCESSING)
        doc.status = DocumentStatus.PROCESSING.value
        _run_preprocessing_and_ocr(
            db,
            doc=doc,
            raw_bytes=image_bytes,
            ocr_engine=ocr_engine or get_ocr_engine(),
        )

    record_audit_log(
        db,
        actor_user_id=user.id,
        actor_type=user.role.name,
        action="document.uploaded",
        entity_type="document",
        entity_id=str(doc.id),
        details={
            "document_number": doc.document_number,
            "sha256": image_sha,
            "status": doc.status,
            "run_ocr": run_ocr,
        },
        ip_address=ip_address,
    )
    db.commit()
    reloaded = get_document_with_relations(db, doc.id)
    if reloaded is None:
        raise RuntimeError("Failed to reload persisted document")
    warnings = find_duplicate_warnings(db, reloaded)
    return DocumentUploadResponse(
        document=to_document_detail(db, reloaded),
        idempotent_replay=False,
        duplicate_warnings=warnings,
    )


def _run_preprocessing_and_ocr(
    db: Session,
    *,
    doc: Document,
    raw_bytes: bytes,
    ocr_engine: OcrEngine,
) -> None:
    started = time.perf_counter()
    try:
        prep = preprocess_bon_image(raw_bytes)
        prep_file = save_document_attachment(
            document_id=doc.id,
            kind="preprocessed",
            content=prep.png_bytes,
            ext=".png",
            mime_type="image/png",
        )
        db.add(
            Attachment(
                document_id=doc.id,
                kind="preprocessed",
                storage_path=prep_file.relative_path,
                mime_type=prep_file.mime_type,
                byte_size=prep_file.byte_size,
                sha256=prep_file.sha256,
            )
        )
        ocr_output: OcrOutput = ocr_engine.extract(prep.png_bytes)
        parsed = parse_ocr_output(db, ocr_output)
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        db.add(
            OcrResult(
                document_id=doc.id,
                engine_name=ocr_output.engine_name,
                engine_version=ocr_output.engine_version,
                raw_payload={
                    **ocr_output.raw_payload,
                    "preprocessing": {
                        "original_size": [prep.original_width, prep.original_height],
                        "processed_size": [prep.processed_width, prep.processed_height],
                        "perspective_applied": prep.perspective_applied,
                        "skew_angle_deg": prep.skew_angle_deg,
                    },
                },
                processing_ms=elapsed_ms,
                status="completed",
            )
        )

        if parsed.paper_bon_number and not doc.paper_bon_number:
            doc.paper_bon_number = parsed.paper_bon_number
        if parsed.bon_date and not doc.bon_date:
            doc.bon_date = parsed.bon_date
        if parsed.section_id and not doc.section_id:
            doc.section_id = parsed.section_id
        if parsed.has_signature is not None and doc.has_signature is None:
            doc.has_signature = parsed.has_signature

        for line in parsed.lines:
            db.add(
                DocumentLine(
                    document_id=doc.id,
                    line_index=line.line_index,
                    raw_ocr_code=line.raw_ocr_code,
                    raw_ocr_designation=line.raw_ocr_designation,
                    raw_ocr_qty=line.raw_ocr_qty,
                    article_id=line.article_id,
                    entered_article_code=line.entered_article_code,
                    quantity=line.quantity,
                    quantity_requested=line.quantity_requested,
                    unit=line.unit,
                    lot_number=line.lot_number,
                    match_type=line.match_type,
                    ocr_confidence=line.ocr_confidence,
                    match_score=line.match_score,
                    needs_review=line.needs_review,
                    is_confirmed=False,
                )
            )

        validate_document_transition(DocumentStatus(doc.status), DocumentStatus.NEEDS_CORRECTION)
        doc.status = DocumentStatus.NEEDS_CORRECTION.value
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        engine_label = type(ocr_engine).__name__
        db.add(
            OcrResult(
                document_id=doc.id,
                engine_name=engine_label,
                engine_version=str(getattr(ocr_engine, "_version", "unknown")),
                raw_payload={},
                processing_ms=elapsed_ms,
                status="failed",
                error_message=str(exc)[:1000],
            )
        )
        validate_document_transition(DocumentStatus(doc.status), DocumentStatus.FAILED)
        doc.status = DocumentStatus.FAILED.value


def _record_correction(
    db: Session,
    *,
    doc: Document,
    line_id: UUID | None,
    field_name: str,
    old_value: object,
    new_value: object,
    reason: str | None,
    actor: User,
) -> None:
    old_str = None if old_value is None else str(old_value)
    new_str = None if new_value is None else str(new_value)
    if old_str == new_str:
        return
    db.add(
        CorrectionHistory(
            document_id=doc.id,
            document_line_id=line_id,
            field_name=field_name,
            old_value=old_str,
            new_value=new_str,
            reason=reason,
            corrected_by=actor.id,
        )
    )


def _resolve_active_article(db: Session, article_code: str) -> Article:
    cleaned = article_code.strip()
    article = db.scalar(
        select(Article).where(Article.code == cleaned, Article.is_active.is_(True))
    )
    if article is None:
        raise ValueError(f"Unknown or inactive article code '{cleaned}'")
    return article


def _ensure_editable_document(doc: Document, *, expected_version: int | None = None) -> None:
    editable = {
        DocumentStatus.DRAFT.value,
        DocumentStatus.NEEDS_CORRECTION.value,
        DocumentStatus.VERIFIED.value,
        DocumentStatus.FAILED.value,
    }
    if doc.status not in editable:
        raise ValueError(f"Document in status '{doc.status}' cannot be edited")
    if expected_version is not None and doc.version != expected_version:
        raise FileExistsError("Document was modified concurrently; please refresh before saving")


def _invalidate_verification_if_needed(db: Session, doc: Document, actor: User) -> None:
    """Revert `verified` to `needs_correction` when a verified Bon is modified."""
    if doc.status == DocumentStatus.VERIFIED.value:
        validate_document_transition(
            DocumentStatus.VERIFIED,
            DocumentStatus.NEEDS_CORRECTION,
            actor_role=RoleName(actor.role.name),
        )
        _record_correction(
            db,
            doc=doc,
            line_id=None,
            field_name="status",
            old_value=DocumentStatus.VERIFIED.value,
            new_value=DocumentStatus.NEEDS_CORRECTION.value,
            reason="Modified after verification",
            actor=actor,
        )
        doc.status = DocumentStatus.NEEDS_CORRECTION.value
        doc.verified_by = None
        doc.verified_at = None


def update_document_header(
    db: Session,
    *,
    doc: Document,
    payload: DocumentHeaderUpdate,
    actor: User,
    ip_address: str | None = None,
) -> Document:
    """Update Bon header metadata and record every change in correction_history."""
    assert_document_access(doc, actor)
    _ensure_editable_document(doc, expected_version=payload.expected_version)

    changed_material = False
    if payload.section_id is not None:
        section = db.scalar(
            select(Section).where(Section.id == payload.section_id, Section.is_active.is_(True))
        )
        if section is None:
            raise ValueError(f"Unknown or inactive section_id '{payload.section_id}'")
        if doc.section_id != payload.section_id:
            changed_material = True
        _record_correction(
            db,
            doc=doc,
            line_id=None,
            field_name="section_id",
            old_value=doc.section_id,
            new_value=payload.section_id,
            reason=payload.reason,
            actor=actor,
        )
        doc.section_id = payload.section_id

    if payload.paper_bon_number is not None:
        cleaned_bon = payload.paper_bon_number.strip() or None
        if doc.paper_bon_number != cleaned_bon:
            changed_material = True
        _record_correction(
            db,
            doc=doc,
            line_id=None,
            field_name="paper_bon_number",
            old_value=doc.paper_bon_number,
            new_value=cleaned_bon,
            reason=payload.reason,
            actor=actor,
        )
        doc.paper_bon_number = cleaned_bon

    if payload.bon_date is not None:
        if doc.bon_date != payload.bon_date:
            changed_material = True
        _record_correction(
            db,
            doc=doc,
            line_id=None,
            field_name="bon_date",
            old_value=doc.bon_date,
            new_value=payload.bon_date,
            reason=payload.reason,
            actor=actor,
        )
        doc.bon_date = payload.bon_date

    if payload.has_signature is not None:
        if doc.has_signature != payload.has_signature:
            changed_material = True
        _record_correction(
            db,
            doc=doc,
            line_id=None,
            field_name="has_signature",
            old_value=doc.has_signature,
            new_value=payload.has_signature,
            reason=payload.reason,
            actor=actor,
        )
        doc.has_signature = payload.has_signature

    if changed_material:
        _invalidate_verification_if_needed(db, doc, actor)

    doc.version += 1
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="document.header_updated",
        entity_type="document",
        entity_id=str(doc.id),
        details={"version": doc.version},
        ip_address=ip_address,
    )
    db.commit()
    return get_document_with_relations(db, doc.id)  # type: ignore[return-value]


def add_manual_document_line(
    db: Session,
    *,
    doc: Document,
    payload: DocumentLineCreate,
    actor: User,
    ip_address: str | None = None,
) -> Document:
    """Append a verified article line to a Bon and log correction history."""
    assert_document_access(doc, actor)
    _ensure_editable_document(doc, expected_version=payload.expected_version)
    article = _resolve_active_article(db, payload.article_code)
    next_idx = max((line.line_index for line in doc.lines), default=0) + 1
    unit = (payload.unit or article.unit).strip()
    lot_num = payload.lot_number.strip() if payload.lot_number else None

    line = DocumentLine(
        document_id=doc.id,
        line_index=next_idx,
        article_id=article.id,
        entered_article_code=article.code,
        quantity=payload.quantity,
        quantity_requested=payload.quantity_requested,
        unit=unit,
        lot_number=lot_num,
        match_type="manual",
        needs_review=False,
        is_confirmed=True,
    )
    db.add(line)
    db.flush()

    _record_correction(
        db,
        doc=doc,
        line_id=line.id,
        field_name="line_added",
        old_value=None,
        new_value=f"{article.code} x {payload.quantity} {unit}",
        reason=payload.reason,
        actor=actor,
    )
    _invalidate_verification_if_needed(db, doc, actor)
    doc.version += 1
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="document.line_added",
        entity_type="document",
        entity_id=str(doc.id),
        details={"line_id": str(line.id), "article_code": article.code},
        ip_address=ip_address,
    )
    db.commit()
    return get_document_with_relations(db, doc.id)  # type: ignore[return-value]


def update_document_line(
    db: Session,
    *,
    doc: Document,
    line_id: UUID,
    payload: DocumentLineUpdate,
    actor: User,
    ip_address: str | None = None,
) -> Document:
    """Correct an OCR-extracted line and record field-level correction history."""
    assert_document_access(doc, actor)
    _ensure_editable_document(doc, expected_version=payload.expected_version)
    line = next((item for item in doc.lines if item.id == line_id), None)
    if line is None:
        raise LookupError("Document line not found")

    if payload.article_code is not None:
        article = _resolve_active_article(db, payload.article_code)
        _record_correction(
            db,
            doc=doc,
            line_id=line.id,
            field_name="article_code",
            old_value=line.entered_article_code or line.raw_ocr_code,
            new_value=article.code,
            reason=payload.reason,
            actor=actor,
        )
        line.article_id = article.id
        line.entered_article_code = article.code
        line.match_type = "manual"
        line.match_score = 100.0
        if payload.unit is None and not line.unit:
            line.unit = article.unit

    if payload.quantity is not None:
        _record_correction(
            db,
            doc=doc,
            line_id=line.id,
            field_name="quantity",
            old_value=line.quantity if line.quantity is not None else line.raw_ocr_qty,
            new_value=payload.quantity,
            reason=payload.reason,
            actor=actor,
        )
        line.quantity = payload.quantity

    if payload.quantity_requested is not None:
        line.quantity_requested = payload.quantity_requested

    if payload.unit is not None:
        cleaned_unit = payload.unit.strip()
        _record_correction(
            db,
            doc=doc,
            line_id=line.id,
            field_name="unit",
            old_value=line.unit,
            new_value=cleaned_unit,
            reason=payload.reason,
            actor=actor,
        )
        line.unit = cleaned_unit

    if payload.lot_number is not None:
        cleaned_lot = payload.lot_number.strip() or None
        _record_correction(
            db,
            doc=doc,
            line_id=line.id,
            field_name="lot_number",
            old_value=line.lot_number,
            new_value=cleaned_lot,
            reason=payload.reason,
            actor=actor,
        )
        line.lot_number = cleaned_lot

    if line.article_id is not None and line.quantity is not None and line.quantity > 0 and line.unit:
        line.needs_review = False
        line.is_confirmed = True

    _invalidate_verification_if_needed(db, doc, actor)
    doc.version += 1
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="document.line_corrected",
        entity_type="document",
        entity_id=str(doc.id),
        details={"line_id": str(line.id), "article_code": line.entered_article_code},
        ip_address=ip_address,
    )
    db.commit()
    return get_document_with_relations(db, doc.id)  # type: ignore[return-value]


def delete_document_line(
    db: Session,
    *,
    doc: Document,
    line_id: UUID,
    actor: User,
    ip_address: str | None = None,
) -> Document:
    """Remove a spurious/unwanted line from an unbatched Bon and audit it."""
    assert_document_access(doc, actor)
    _ensure_editable_document(doc)
    line = next((item for item in doc.lines if item.id == line_id), None)
    if line is None:
        raise LookupError("Document line not found")

    summary = (
        f"{line.entered_article_code or line.raw_ocr_code or '?'} x "
        f"{line.quantity if line.quantity is not None else line.raw_ocr_qty or '?'}"
    )
    _record_correction(
        db,
        doc=doc,
        line_id=line.id,
        field_name="line_deleted",
        old_value=summary,
        new_value=None,
        reason="Removed spurious or unwanted line",
        actor=actor,
    )
    db.delete(line)
    db.flush()

    _invalidate_verification_if_needed(db, doc, actor)
    doc.version += 1
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="document.line_deleted",
        entity_type="document",
        entity_id=str(doc.id),
        details={"line_id": str(line_id), "removed_summary": summary},
        ip_address=ip_address,
    )
    db.commit()
    return get_document_with_relations(db, doc.id)  # type: ignore[return-value]


def confirm_document(
    db: Session,
    *,
    doc: Document,
    actor: User,
    ip_address: str | None = None,
) -> Document:
    """Deterministically validate all lines and confirm Bon as `verified`."""
    assert_document_access(doc, actor)
    if not doc.lines:
        raise ValueError("Cannot confirm a Bon with zero article lines")
    if doc.section_id is None:
        raise ValueError("Factory section/department must be selected before confirmation")

    for line in doc.lines:
        if line.article_id is None or not line.entered_article_code:
            raise ValueError(
                f"Line {line.line_index} does not have a verified catalogue article"
            )
        if line.quantity is None or Decimal(line.quantity) <= 0:
            raise ValueError(f"Line {line.line_index} must have a positive quantity")
        if not line.unit:
            raise ValueError(f"Line {line.line_index} must have a unit")
        line.needs_review = False
        line.is_confirmed = True

    validate_document_transition(
        DocumentStatus(doc.status),
        DocumentStatus.VERIFIED,
        actor_role=RoleName(actor.role.name),
    )
    doc.status = DocumentStatus.VERIFIED.value
    doc.verified_by = actor.id
    doc.verified_at = datetime.now(timezone.utc)
    doc.version += 1

    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="document.confirmed",
        entity_type="document",
        entity_id=str(doc.id),
        details={
            "document_number": doc.document_number,
            "line_count": len(doc.lines),
        },
        ip_address=ip_address,
    )
    db.commit()
    return get_document_with_relations(db, doc.id)  # type: ignore[return-value]


def reprocess_document_ocr(
    db: Session,
    *,
    doc: Document,
    actor: User,
    ocr_engine: OcrEngine | None = None,
    ip_address: str | None = None,
    rotate_deg: int = 0,
) -> Document:
    """Re-run OpenCV preprocessing and OCR on an unconfirmed/failed Bon image."""
    assert_document_access(doc, actor)
    allowed = {
        DocumentStatus.DRAFT.value,
        DocumentStatus.NEEDS_CORRECTION.value,
        DocumentStatus.FAILED.value,
    }
    if doc.status not in allowed:
        raise ValueError(f"Cannot reprocess OCR when document status is '{doc.status}'")

    orig = next((att for att in doc.attachments if att.kind == "original"), None)
    if orig is None:
        raise FileNotFoundError("Original image attachment missing")
    raw_bytes = read_attachment_bytes(orig.storage_path)

    if rotate_deg % 360 != 0:
        ext, _ = validate_image_bytes(raw_bytes)
        out_fmt = "PNG" if ext == ".png" else "JPEG"
        raw_bytes = rotate_image_bytes_clockwise(raw_bytes, rotate_deg, output_format=out_fmt)
        ext, mime_type = validate_image_bytes(raw_bytes)
        rotated_file = save_document_attachment(
            document_id=doc.id,
            kind="original",
            content=raw_bytes,
            ext=ext,
            mime_type=mime_type,
        )
        orig.storage_path = rotated_file.relative_path
        orig.mime_type = rotated_file.mime_type
        orig.byte_size = rotated_file.byte_size
        orig.sha256 = rotated_file.sha256
        doc.image_sha256 = rotated_file.sha256

    for line in list(doc.lines):
        db.delete(line)
    db.flush()

    validate_document_transition(DocumentStatus(doc.status), DocumentStatus.PROCESSING)
    doc.status = DocumentStatus.PROCESSING.value
    _run_preprocessing_and_ocr(
        db,
        doc=doc,
        raw_bytes=raw_bytes,
        ocr_engine=ocr_engine or get_ocr_engine(),
    )
    doc.version += 1
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="document.ocr_reprocessed",
        entity_type="document",
        entity_id=str(doc.id),
        details={"document_number": doc.document_number, "status": doc.status},
        ip_address=ip_address,
    )
    db.commit()
    return get_document_with_relations(db, doc.id)  # type: ignore[return-value]


def delete_draft_document(
    db: Session,
    *,
    doc: Document,
    actor: User,
    ip_address: str | None = None,
) -> None:
    """Delete an unbatched draft, failed, needs_correction, or rejected Bon."""
    assert_document_access(doc, actor)
    deletable = {
        DocumentStatus.DRAFT.value,
        DocumentStatus.NEEDS_CORRECTION.value,
        DocumentStatus.FAILED.value,
        DocumentStatus.REJECTED.value,
    }
    if doc.status not in deletable:
        raise ValueError(f"Document in status '{doc.status}' cannot be deleted")
    linked = db.scalar(select(BatchDocument).where(BatchDocument.document_id == doc.id))
    if linked is not None:
        raise ValueError("Remove Bon from batch before deleting it")

    doc_num = doc.document_number
    doc_id = str(doc.id)
    storage_dir = (Path(get_settings().storage_root).resolve() / "documents" / doc_id).resolve()

    db.delete(doc)
    record_audit_log(
        db,
        actor_user_id=actor.id,
        actor_type=actor.role.name,
        action="document.deleted",
        entity_type="document",
        entity_id=doc_id,
        details={"document_number": doc_num},
        ip_address=ip_address,
    )
    db.commit()

    if storage_dir.is_dir():
        shutil.rmtree(storage_dir, ignore_errors=True)
