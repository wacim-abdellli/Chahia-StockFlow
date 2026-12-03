"""Audit log query endpoints (manager and admin only)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.audit import AuditLog
from app.models.auth import User
from app.schemas.common import AuditLogRead

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=list[AuditLogRead])
def list_audit_logs(
    entity_type: str | None = Query(default=None),
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _caller: User = Depends(require_roles(RoleName.MANAGER, RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> list[AuditLogRead]:
    """Return recent immutable audit trail records."""
    stmt = select(AuditLog)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    stmt = stmt.order_by(desc(AuditLog.id)).limit(limit)
    return list(db.scalars(stmt).all())
