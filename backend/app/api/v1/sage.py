"""Sage X3 preparation, movement tracking, and manager registration endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_client_ip, require_roles
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import User
from app.models.sage import SageMovement
from app.schemas.documents import DocumentSummaryRead
from app.schemas.sage import (
    SageBatchPrepareResponse,
    SageBatchReportResponse,
    SageMarkRegisteredRequest,
    SageMovementRead,
)
from app.services.documents import to_document_summary
from app.services.sage import (
    build_batch_preparation_report,
    get_sage_connector,
    mark_document_registered,
    prepare_batch_in_sage,
    retry_document_in_sage,
)
from sage_agent.adapter import SageConnector, SageSessionStatus

router = APIRouter(prefix="/sage", tags=["sage"])


def get_sage_connector_dep() -> SageConnector:
    """FastAPI dependency returning active SageConnector (overridable in tests)."""
    return get_sage_connector()


@router.get("/session", response_model=SageSessionStatus)
async def read_sage_session_status(
    _manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    connector: SageConnector = Depends(get_sage_connector_dep),
) -> SageSessionStatus:
    """Inspect whether the authorized Sage browser session and UI map are ready."""
    return await run_in_threadpool(connector.get_session_status)


@router.post("/batches/{batch_id}/prepare", response_model=SageBatchPrepareResponse)
async def prepare_sage_batch(
    batch_id: UUID,
    request: Request,
    manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
    connector: SageConnector = Depends(get_sage_connector_dep),
) -> SageBatchPrepareResponse:
    """Sequentially prepare each approved Bon as an independent draft in Sage X3."""
    ip_addr = get_client_ip(request)
    try:
        return await run_in_threadpool(
            prepare_batch_in_sage,
            db,
            batch_id=batch_id,
            connector=connector,
            manager=manager,
            ip_address=ip_addr,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/documents/{document_id}/retry", response_model=SageMovementRead)
async def retry_sage_document(
    document_id: UUID,
    request: Request,
    manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
    connector: SageConnector = Depends(get_sage_connector_dep),
) -> SageMovementRead:
    """Safely retry a failed Bon after checking whether it already exists in Sage."""
    ip_addr = get_client_ip(request)
    try:
        return await run_in_threadpool(
            retry_document_in_sage,
            db,
            document_id=document_id,
            connector=connector,
            manager=manager,
            ip_address=ip_addr,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/documents/{document_id}/mark-registered", response_model=DocumentSummaryRead)
def mark_sage_registered(
    document_id: UUID,
    payload: SageMarkRegisteredRequest,
    request: Request,
    manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> DocumentSummaryRead:
    """Record manager-performed final registration (`Enregistrer`) in Sage X3."""
    try:
        doc = mark_document_registered(
            db,
            document_id=document_id,
            sage_doc_ref=payload.sage_doc_ref,
            comment=payload.comment,
            manager=manager,
            ip_address=get_client_ip(request),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return to_document_summary(doc)


@router.get("/movements", response_model=list[SageMovementRead])
def list_sage_movements(
    batch_id: UUID | None = Query(default=None),
    document_id: UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> list[SageMovementRead]:
    """List Sage preparation execution logs and document references."""
    stmt = select(SageMovement)
    if batch_id:
        stmt = stmt.where(SageMovement.batch_id == batch_id)
    if document_id:
        stmt = stmt.where(SageMovement.document_id == document_id)
    stmt = stmt.order_by(desc(SageMovement.created_at)).limit(limit)
    return [SageMovementRead.model_validate(m) for m in db.scalars(stmt).all()]


@router.get("/batches/{batch_id}/report", response_model=SageBatchReportResponse)
def get_sage_batch_report(
    batch_id: UUID,
    _manager: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> SageBatchReportResponse:
    """Return full preparation report and resume readiness for a batch."""
    try:
        return build_batch_preparation_report(db, batch_id=batch_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
