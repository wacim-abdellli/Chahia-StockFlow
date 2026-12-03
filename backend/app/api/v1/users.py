"""User administration endpoints (list for manager/admin; create/update for admin)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_client_ip, require_roles
from app.api.v1.auth import _to_user_read
from app.core.security import hash_password
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import Role, User
from app.schemas.common import UserCreate, UserRead, UserUpdate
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
        full_name=payload.full_name.strip(),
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


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: UUID,
    payload: UserUpdate,
    request: Request,
    admin: User = Depends(require_roles(RoleName.ADMIN)),
    db: Session = Depends(get_db),
) -> UserRead:
    """Update a user's full name, role, active state, or reset password (admin only)."""
    user = db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.id == admin.id and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admin cannot deactivate their own active account",
        )

    changes: dict[str, object] = {}
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changes["full_name"] = user.full_name
    if payload.role is not None and payload.role.value != user.role.name:
        role = db.scalar(select(Role).where(Role.name == payload.role.value))
        if role is None:
            raise HTTPException(status_code=400, detail=f"Role '{payload.role.value}' not found")
        user.role_id = role.id
        user.role = role
        changes["role"] = role.name
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
        changes["password_reset"] = True

    record_audit_log(
        db,
        actor_user_id=admin.id,
        actor_type=admin.role.name,
        action="user.updated",
        entity_type="user",
        entity_id=str(user.id),
        details={"username": user.username, **changes},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return _to_user_read(user)
