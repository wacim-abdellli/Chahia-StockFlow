"""User administration endpoints (admin-only)."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_client_ip, require_roles
from app.api.v1.auth import _to_user_read
from app.core.security import hash_password
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import Role, User
from app.schemas.common import UserCreate, UserRead
from app.services.audit import record_audit_log

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
def list_users(
    _admin: User = Depends(require_roles(RoleName.ADMIN, RoleName.MANAGER)),
    db: Session = Depends(get_db),
) -> list[UserRead]:
    """List all registered warehouse accounts."""
    users = db.scalars(select(User).options(joinedload(User.role)).order_by(User.username)).all()
    return [_to_user_read(u) for u in users]


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    request: Request,
    admin: User = Depends(require_roles(RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> UserRead:
    """Create a new worker, manager, or admin account."""
    existing = db.scalar(select(User).where(User.username == payload.username))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{payload.username}' already exists",
        )

    role = db.scalar(select(Role).where(Role.name == payload.role.value))
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Role '{payload.role.value}' is not initialized",
        )

    user = User(
        username=payload.username,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role_id=role.id,
        is_active=True,
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        actor_user_id=admin.id,
        actor_type=admin.role.name,
        action="user.created",
        entity_type="user",
        entity_id=str(user.id),
        details={"username": user.username, "role": role.name},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)
    user.role = role
    return _to_user_read(user)
