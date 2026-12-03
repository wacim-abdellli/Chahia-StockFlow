"""Batch management and manager approval API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, get_current_user, require_roles
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import User
from app.models.batches import Batch
from app.schemas.batches import (
    BatchAddDocumentRequest,
    BatchApproveRequest,
    BatchCreate,
    BatchDetailRead,
    BatchRead,
)
from app.services.batches import (
    add_document_to_batch,
    approve_batch_for_sage,
    create_batch,
    get_batch_detail,
    submit_batch_for_review,
)

router = APIRouter(prefix="/batches", tags=["batches"])


@router.post("", response_model=BatchRead, status_code=status.HTTP_201_CREATED)
def create_new_batch(
    payload: BatchCreate,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> BatchRead:
    """Create a shared batch for multiple workers (target 30-50 Bons)."""
    batch = create_batch(
        db,
        title=payload.title,
        target_count=payload.target_count,
        actor=caller,
        ip_address=get_client_ip(request),
    )
    return BatchRead.model_validate(batch)


@router.get("", response_model=list[BatchRead])
def list_batches(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BatchRead]:
    """List warehouse batches."""
    stmt = select(Batch)
    if status_filter:
        stmt = stmt.where(Batch.status == status_filter)
    stmt = stmt.order_by(desc(Batch.created_at)).limit(limit)
    return [BatchRead.model_validate(b) for b in db.scalars(stmt).all()]


@router.get("/{batch_id}", response_model=BatchDetailRead)
def read_batch_detail(
    batch_id: UUID,
    _caller: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BatchDetailRead:
    """Return operational batch summary, contributor list, duplicate warnings, and documents."""
    try:
        return get_batch_detail(db, batch_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{batch_id}/documents", response_model=BatchDetailRead)
def add_bon_to_batch(
    batch_id: UUID,
    payload: BatchAddDocumentRequest,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> BatchDetailRead:
    """Add a verified Bon de sortie into an open batch."""
    try:
        return add_document_to_batch(
            db,
            batch_id=batch_id,
            document_id=payload.document_id,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{batch_id}/submit", response_model=BatchDetailRead)
def submit_batch(
    batch_id: UUID,
    request: Request,
    caller: User = Depends(require_roles(RoleName.WORKER, RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> BatchDetailRead:
    """Submit an open batch for manager review (`awaiting_manager`)."""
    try:
        return submit_batch_for_review(
            db,
            batch_id=batch_id,
            actor=caller,
            ip_address=get_client_ip(request),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{batch_id}/approve", response_model=BatchDetailRead)
def approve_batch(
    batch_id: UUID,
    payload: BatchApproveRequest,
    request: Request,
    manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> BatchDetailRead:
    """Manager approves a batch for Sage X3 preparation."""
    try:
        return approve_batch_for_sage(
            db,
            batch_id=batch_id,
            comment=payload.comment,
            manager=manager,
            ip_address=get_client_ip(request),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
