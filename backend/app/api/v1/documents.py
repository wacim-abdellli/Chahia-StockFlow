"""Document (Bon de sortie) ingestion, image retrieval, line editing, deletion, and confirmation."""

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import desc, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import User
from app.models.batches import Approval
from app.models.documents import Attachment, Document, OcrResult
from app.ocr.engine import OcrEngine, get_ocr_engine
from app.schemas.batches import ApprovalRead, DocumentRejectRequest
from app.schemas.documents import (
    DocumentDetailRead,
    DocumentHeaderUpdate,
    DocumentLineCreate,
    DocumentLineUpdate,
    DocumentSummaryRead,
    DocumentUploadResponse,
    OcrResultRead,
)
from app.services.batches import reject_or_return_document
from app.services.documents import (
    add_manual_document_line,
    assert_document_access,
    confirm_document,
    delete_document_line,
    delete_draft_document,
    get_document_with_relations,
    get_latest_return_comments,
    ingest_bon_image,
    reprocess_document_ocr,
    to_document_detail,
    to_document_summary,
    update_document_header,
    update_document_line,
)
from app.services.storage import MAX_IMAGE_BYTES, read_attachment_bytes, read_upload_limited
from app.workers.rq_tasks import enqueue_ocr_reprocess

router = APIRouter(prefix="/documents", tags=["documents"])


def get_ocr_engine_dep() -> OcrEngine:
    """FastAPI dependency returning the configured OCR engine (overridable in tests)."""
    return get_ocr_engine()


@router.post("", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_bon_document(
    request: Request,
    file: UploadFile = File(...),
    idempotency_key: UUID = Header(..., alias="Idempotency-Key"),
    run_ocr: bool = Query(default=True),
    async_ocr: bool = Query(default=False),
    rotate_deg: int = Query(default=0),
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
    ocr_engine: OcrEngine = Depends(get_ocr_engine_dep),
) -> DocumentUploadResponse:
    """Upload a captured Bon de sortie image idempotently and run local OCR."""
    try:
        image_bytes = await read_upload_limited(file, MAX_IMAGE_BYTES)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc

    ip_addr = get_client_ip(request)
    try:
        # Execute CPU-bound preprocessing + PaddleOCR in worker threadpool so the event loop stays free
        result = await run_in_threadpool(
            ingest_bon_image,
            db,
            user=caller,
            image_bytes=image_bytes,
            client_idempotency_key=idempotency_key,
            ocr_engine=ocr_engine,
            ip_address=ip_addr,
            run_ocr=run_ocr and not async_ocr,
            rotate_deg=rotate_deg,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if run_ocr and async_ocr and not result.idempotent_replay:
        try:
            enqueue_ocr_reprocess(result.document.id)
        except Exception:
            # Graceful inline fallback if Redis worker is unavailable
            updated = await run_in_threadpool(
                reprocess_document_ocr,
                db,
                doc=get_document_with_relations(db, result.document.id),  # type: ignore[arg-type]
                actor=caller,
                ocr_engine=ocr_engine,
                ip_address=ip_addr,
            )
            result = DocumentUploadResponse(
                document=to_document_detail(db, updated),
                idempotent_replay=False,
                duplicate_warnings=result.duplicate_warnings,
            )

    return result


@router.get("", response_model=list[DocumentSummaryRead])
def list_documents(
    response: Response,
    status_filter: str | None = Query(default=None, alias="status"),
    submitted_by: UUID | None = Query(default=None),
    section_id: int | None = Query(default=None),
    search: str | None = Query(default=None, max_length=64),
    returned_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSummaryRead]:
    """List Bons de sortie with filtering, pagination, and worker ownership scoping."""
    stmt = select(Document).options(selectinload(Document.lines))
    count_stmt = select(func.count(Document.id))

    def _apply(pred):
        nonlocal stmt, count_stmt
        stmt = stmt.where(pred)
        count_stmt = count_stmt.where(pred)

    if caller.role.name == RoleName.WORKER.value:
        _apply(Document.submitted_by == caller.id)
    elif submitted_by:
        _apply(Document.submitted_by == submitted_by)

    if status_filter:
        statuses = [s.strip() for s in status_filter.split(",") if s.strip()]
        if statuses:
            _apply(Document.status.in_(statuses))

    if section_id is not None:
        _apply(Document.section_id == section_id)

    if search and search.strip():
        escaped = search.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        _apply(
            or_(
                Document.document_number.ilike(f"%{escaped}%", escape="\\"),
                Document.paper_bon_number.ilike(f"%{escaped}%", escape="\\"),
                Document.sage_doc_ref.ilike(f"%{escaped}%", escape="\\"),
            )
        )

    if returned_only:
        has_return = exists().where(
            Approval.document_id == Document.id,
            Approval.decision == "returned_for_correction",
        )
        _apply(has_return)

    total_count = db.scalar(count_stmt) or 0
    response.headers["X-Total-Count"] = str(total_count)

    docs = list(
        db.scalars(stmt.order_by(desc(Document.created_at)).offset(offset).limit(limit)).all()
    )
    comment_map = get_latest_return_comments(db, [d.id for d in docs])
    return [
        to_document_summary(doc, latest_return_comment=comment_map.get(doc.id))
        for doc in docs
    ]


@router.get("/{document_id}", response_model=DocumentDetailRead)
def get_document_detail(
    document_id: UUID,
    caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetailRead:
    """Return full Bon details, extracted lines, attachments, corrections, and duplicates."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        assert_document_access(doc, caller)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    return to_document_detail(db, doc)


@router.get("/{document_id}/ocr-results", response_model=list[OcrResultRead])
def get_document_ocr_results(
    document_id: UUID,
    caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OcrResultRead]:
    """Return raw OCR execution history for a Bon."""
    doc = db.scalar(select(Document).where(Document.id == document_id))
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        assert_document_access(doc, caller)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    rows = db.scalars(
        select(OcrResult)
        .where(OcrResult.document_id == document_id)
        .order_by(desc(OcrResult.created_at))
    ).all()
    return [OcrResultRead.model_validate(r) for r in rows]


@router.get("/{document_id}/image/{kind}")
def get_document_image(
    document_id: UUID,
    kind: str,
    caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Serve stored `original` or `preprocessed` image for worker/manager review."""
    allowed_kinds = {"original", "preprocessed"}
    if caller.role.name in {RoleName.MANAGER.value, RoleName.ADMIN.value}:
        allowed_kinds.add("sage_diagnostic")
    if kind not in allowed_kinds:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported attachment kind")

    doc = db.scalar(select(Document).where(Document.id == document_id))
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        assert_document_access(doc, caller)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    attachment = db.scalar(
        select(Attachment)
        .where(Attachment.document_id == document_id, Attachment.kind == kind)
        .order_by(desc(Attachment.created_at))
    )
    if attachment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
    try:
        data = read_attachment_bytes(attachment.storage_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file not found") from exc
    return Response(
        content=data,
        media_type=attachment.mime_type,
        headers={"Cache-Control": "private, no-store"},
    )


@router.patch("/{document_id}", response_model=DocumentDetailRead)
def patch_document_header(
    document_id: UUID,
    payload: DocumentHeaderUpdate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentDetailRead:
    """Correct Bon header metadata (section, date, Bon number, signature)."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        updated = update_document_header(
            db,
            doc=doc,
            payload=payload,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, updated)


@router.post("/{document_id}/lines", response_model=DocumentDetailRead, status_code=status.HTTP_201_CREATED)
def add_document_line(
    document_id: UUID,
    payload: DocumentLineCreate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentDetailRead:
    """Manually add a verified article line to a Bon."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        updated = add_manual_document_line(
            db,
            doc=doc,
            payload=payload,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, updated)


@router.patch("/{document_id}/lines/{line_id}", response_model=DocumentDetailRead)
def patch_document_line(
    document_id: UUID,
    line_id: UUID,
    payload: DocumentLineUpdate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentDetailRead:
    """Correct an OCR-extracted article code, quantity, unit, or lot number."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        updated = update_document_line(
            db,
            doc=doc,
            line_id=line_id,
            payload=payload,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, updated)


@router.delete("/{document_id}/lines/{line_id}", response_model=DocumentDetailRead)
def remove_document_line(
    document_id: UUID,
    line_id: UUID,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentDetailRead:
    """Delete an unwanted or false-positive line from an editable Bon."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        updated = delete_document_line(
            db,
            doc=doc,
            line_id=line_id,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, updated)


@router.post("/{document_id}/reprocess", response_model=DocumentDetailRead)
async def reprocess_bon_ocr(
    document_id: UUID,
    request: Request,
    async_mode: bool = Query(default=False),
    rotate_deg: int = Query(default=0),
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
    ocr_engine: OcrEngine = Depends(get_ocr_engine_dep),
) -> DocumentDetailRead:
    """Re-run OpenCV preprocessing and local OCR on an unconfirmed Bon image."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        assert_document_access(doc, caller)
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    if async_mode:
        try:
            enqueue_ocr_reprocess(doc.id)
            return to_document_detail(db, doc)
        except Exception:
            pass

    try:
        updated = await run_in_threadpool(
            reprocess_document_ocr,
            db,
            doc=doc,
            actor=caller,
            ocr_engine=ocr_engine,
            ip_address=get_client_ip(request),
            rotate_deg=rotate_deg,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, updated)


@router.post("/{document_id}/confirm", response_model=DocumentDetailRead)
def confirm_bon_document(
    document_id: UUID,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentDetailRead:
    """Validate all lines and mark the Bon `verified`."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        confirmed = confirm_document(
            db,
            doc=doc,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, confirmed)


@router.delete("/{document_id}")
def delete_bon_document(
    document_id: UUID,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Delete an unbatched draft, failed, needs_correction, or rejected Bon."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        delete_draft_document(
            db,
            doc=doc,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"status": "deleted", "document_id": str(document_id)}


@router.post("/{document_id}/reject", response_model=ApprovalRead)
def reject_bon_document(
    document_id: UUID,
    payload: DocumentRejectRequest,
    request: Request,
    manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> ApprovalRead:
    """Manager rejects a Bon or returns it to `needs_correction`."""
    try:
        return reject_or_return_document(
            db,
            document_id=document_id,
            return_for_correction=payload.return_for_correction,
            comment=payload.comment,
            manager=manager,
            ip_address=get_client_ip(request),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
