"""Document (Bon de sortie) ingestion, image retrieval, line correction, and confirmation endpoints."""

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
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import User
from app.models.documents import Attachment, Document
from app.ocr.engine import OcrEngine, get_ocr_engine
from app.schemas.batches import ApprovalRead, DocumentRejectRequest
from app.schemas.documents import (
    DocumentDetailRead,
    DocumentHeaderUpdate,
    DocumentLineCreate,
    DocumentLineUpdate,
    DocumentSummaryRead,
    DocumentUploadResponse,
)
from app.services.batches import reject_or_return_document
from app.services.documents import (
    add_manual_document_line,
    confirm_document,
    get_document_with_relations,
    ingest_bon_image,
    reprocess_document_ocr,
    to_document_detail,
    to_document_summary,
    update_document_header,
    update_document_line,
)
from app.services.storage import read_attachment_bytes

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
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
    ocr_engine: OcrEngine = Depends(get_ocr_engine_dep),
) -> DocumentUploadResponse:
    """Upload a captured Bon de sortie image idempotently and run local OCR."""
    image_bytes = await file.read()
    try:
        return ingest_bon_image(
            db,
            user=caller,
            image_bytes=image_bytes,
            client_idempotency_key=idempotency_key,
            ocr_engine=ocr_engine,
            ip_address=get_client_ip(request),
            run_ocr=run_ocr,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("", response_model=list[DocumentSummaryRead])
def list_documents(
    status_filter: str | None = Query(default=None, alias="status"),
    submitted_by: UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSummaryRead]:
    """List Bons de sortie with optional status and submitter filters."""
    stmt = select(Document).options(selectinload(Document.lines))
    if status_filter:
        stmt = stmt.where(Document.status == status_filter)
    if submitted_by:
        stmt = stmt.where(Document.submitted_by == submitted_by)
    stmt = stmt.order_by(desc(Document.created_at)).limit(limit)
    docs = db.scalars(stmt).all()
    return [to_document_summary(doc) for doc in docs]


@router.get("/{document_id}", response_model=DocumentDetailRead)
def get_document_detail(
    document_id: UUID,
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetailRead:
    """Return full Bon details, extracted lines, attachments, corrections, and duplicates."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return to_document_detail(db, doc)


@router.get("/{document_id}/image/{kind}")
def get_document_image(
    document_id: UUID,
    kind: str,
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Serve stored `original` or `preprocessed` image for worker/manager review."""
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
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(content=data, media_type=attachment.mime_type)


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
    """Correct an OCR-extracted article code, quantity, or unit."""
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
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, updated)


@router.post("/{document_id}/reprocess", response_model=DocumentDetailRead)
def reprocess_bon_ocr(
    document_id: UUID,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
    ocr_engine: OcrEngine = Depends(get_ocr_engine_dep),
) -> DocumentDetailRead:
    """Re-run OpenCV preprocessing and local OCR on an unconfirmed Bon image."""
    doc = get_document_with_relations(db, document_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    try:
        updated = reprocess_document_ocr(
            db,
            doc=doc,
            actor=caller,
            ocr_engine=ocr_engine,
            ip_address=get_client_ip(request),
        )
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
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_detail(db, confirmed)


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
