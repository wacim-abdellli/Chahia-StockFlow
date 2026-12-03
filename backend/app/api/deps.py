"""FastAPI authentication and role-based access control dependencies."""

from collections.abc import Callable
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.security import decode_access_token, is_token_revoked
from app.db.session import get_db
from app.domain.state_machine import RoleName
from app.models.auth import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> str | None:
    """Extract client IP address safely (trusts X-Forwarded-For only from configured proxies)."""
    direct_ip = request.client.host if request.client else None
    settings = get_settings()
    if direct_ip and direct_ip in settings.trusted_proxy_host_set():
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            cand = forwarded.split(",")[0].strip()
            if cand:
                return cand[:64]
    return direct_ip[:64] if direct_ip else None


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate caller from Bearer JWT and return active User with Role loaded."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials",
        )
    try:
        payload = decode_access_token(credentials.credentials)
        if is_token_revoked(payload.get("jti")):
            raise ValueError("Token has been revoked")
        user_id = UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    user = db.scalar(
        select(User).options(joinedload(User.role)).where(User.id == user_id)
    )
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive",
        )
    return user


def require_roles(*allowed_roles: RoleName) -> Callable[[User], User]:
    """Return a dependency enforcing that the authenticated user holds one of `allowed_roles`."""
    allowed_values = {role.value for role in allowed_roles}

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.name not in allowed_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation",
            )
        return current_user

    return _checker
