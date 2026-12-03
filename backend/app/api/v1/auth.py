"""Authentication endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_client_ip, get_current_user
from app.core.config import get_settings
from app.core.security import create_access_token, verify_password
from app.db.session import get_db
from app.models.auth import User
from app.schemas.common import LoginRequest, TokenResponse, UserRead
from app.services.audit import record_audit_log

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_read(user: User) -> UserRead:
    return UserRead(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role_name=user.role.name,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Authenticate a warehouse worker, manager, or admin and issue a JWT."""
    settings = get_settings()
    ip_address = get_client_ip(request)
    user = db.scalar(
        select(User).options(joinedload(User.role)).where(User.username == payload.username)
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        record_audit_log(
            db,
            actor_user_id=user.id if user else None,
            actor_type="anonymous",
            action="auth.login_failed",
            entity_type="user",
            entity_id=payload.username,
            details={"reason": "invalid_credentials"},
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    user.last_login_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        actor_user_id=user.id,
        actor_type=user.role.name,
        action="auth.login_succeeded",
        entity_type="user",
        entity_id=str(user.id),
        details={"username": user.username},
        ip_address=ip_address,
    )
    db.commit()

    token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role.name,
    )
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.access_token_expire_minutes,
    )


@router.get("/me", response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserRead:
    """Return the authenticated caller's profile and role."""
    return _to_user_read(current_user)
