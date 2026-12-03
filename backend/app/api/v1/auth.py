"""Authentication, logout, and password management endpoints."""

from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import bearer_scheme, get_client_ip, get_current_user
from app.core.config import get_settings
from app.core.security import (
    clear_login_failures,
    create_access_token,
    decode_access_token,
    hash_password,
    is_login_rate_limited,
    record_failed_login,
    revoke_token,
    verify_dummy_password,
    verify_password,
)
from app.db.session import get_db
from app.models.auth import User
from app.schemas.common import ChangePasswordRequest, LoginRequest, TokenResponse, UserRead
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
    username = payload.username.strip()
    rl_key = f"{ip_address or 'local'}:{username.lower()}"

    if is_login_rate_limited(rl_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait a few minutes.",
        )

    user = db.scalar(
        select(User).options(joinedload(User.role)).where(User.username == username)
    )
    if user is None:
        verify_dummy_password(payload.password)
        valid_pw = False
    else:
        valid_pw = verify_password(payload.password, user.password_hash)

    if user is None or not valid_pw:
        record_failed_login(rl_key)
        record_audit_log(
            db,
            actor_user_id=user.id if user else None,
            actor_type="anonymous",
            action="auth.login_failed",
            entity_type="user",
            entity_id=username[:64],
            details={"reason": "invalid_credentials"},
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    if not user.is_active:
        record_failed_login(rl_key)
        record_audit_log(
            db,
            actor_user_id=user.id,
            actor_type=user.role.name,
            action="auth.login_blocked_inactive",
            entity_type="user",
            entity_id=str(user.id),
            details={"username": user.username},
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    clear_login_failures(rl_key)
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


@router.post("/logout")
def logout(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Revoke the caller's current JWT access token."""
    if credentials is not None:
        try:
            claims = decode_access_token(credentials.credentials)
            jti = claims.get("jti")
            exp = claims.get("exp")
            if jti and exp:
                revoke_token(str(jti), int(exp))
        except jwt.PyJWTError:
            pass
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        actor_type=current_user.role.name,
        action="auth.logout",
        entity_type="user",
        entity_id=str(current_user.id),
        details={"username": current_user.username},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"status": "logged_out"}


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Allow an authenticated user to change their own password."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )
    current_user.password_hash = hash_password(payload.new_password)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        actor_type=current_user.role.name,
        action="auth.password_changed",
        entity_type="user",
        entity_id=str(current_user.id),
        details={"username": current_user.username},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"status": "password_updated"}


@router.get("/me", response_model=UserRead)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserRead:
    """Return the authenticated caller's profile and role."""
    return _to_user_read(current_user)
