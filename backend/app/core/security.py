"""Password hashing (Argon2), JWT token helpers, revocation, and rate limiting."""

import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

password_hasher = PasswordHash.recommended()
DUMMY_PASSWORD_HASH: str = password_hasher.hash("ChahiaStockFlow-ConstantTime-Dummy-2026!")

JWT_ISSUER = "chahia-stockflow"
JWT_AUDIENCE = "stockflow-api"

_MEM_LOCK = threading.Lock()
_REVOKED_JTIS: dict[str, float] = {}
_LOGIN_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


def _get_redis_client():
    """Best-effort short-timeout Redis client; returns None when Redis is unavailable."""
    settings = get_settings()
    if settings.app_env == "test":
        return None
    try:
        from redis import Redis  # noqa: PLC0415

        client = Redis.from_url(settings.redis_url, socket_connect_timeout=0.3, socket_timeout=0.3)
        return client
    except Exception:
        return None


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against its stored Argon2 hash."""
    return password_hasher.verify(plain_password, hashed_password)


def verify_dummy_password(plain_password: str) -> None:
    """Perform constant-time Argon2 verification against a dummy hash for unknown users."""
    try:
        password_hasher.verify(plain_password, DUMMY_PASSWORD_HASH)
    except Exception:
        pass


def create_access_token(
    *,
    user_id: UUID,
    username: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    """Sign a JWT access token with unique jti, issuer, and audience claims."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload: dict[str, Any] = {
        "jti": str(uuid.uuid4()),
        "sub": str(user_id),
        "username": username,
        "role": role,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        audience=JWT_AUDIENCE,
        issuer=JWT_ISSUER,
        options={"require": ["sub", "role", "exp", "jti"]},
    )


def revoke_token(jti: str, exp_timestamp: int | float) -> None:
    """Revoke a JWT token until its natural expiration."""
    ttl = max(1, int(exp_timestamp - time.time()))
    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            redis_client.setex(f"stockflow:revoked:{jti}", ttl, "1")
        except Exception:
            pass
    with _MEM_LOCK:
        now = time.time()
        for k, exp in list(_REVOKED_JTIS.items()):
            if exp <= now:
                _REVOKED_JTIS.pop(k, None)
        _REVOKED_JTIS[jti] = float(exp_timestamp)


def is_token_revoked(jti: str | None) -> bool:
    """Check whether a token identifier has been explicitly revoked."""
    if not jti:
        return True
    with _MEM_LOCK:
        exp = _REVOKED_JTIS.get(jti)
        if exp is not None:
            if exp > time.time():
                return True
            _REVOKED_JTIS.pop(jti, None)
    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            return bool(redis_client.exists(f"stockflow:revoked:{jti}"))
        except Exception:
            return False
    return False


def is_login_rate_limited(key: str) -> bool:
    """Return True if login failures for `key` exceeded configured window limit."""
    settings = get_settings()
    max_attempts = max(1, settings.login_rate_limit_max_attempts)
    window = max(10, settings.login_rate_limit_window_seconds)

    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            val = redis_client.get(f"stockflow:rl:{key}")
            if val is not None and int(val) >= max_attempts:
                return True
        except Exception:
            pass

    now = time.time()
    cutoff = now - window
    with _MEM_LOCK:
        dq = _LOGIN_ATTEMPTS[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        return len(dq) >= max_attempts


def record_failed_login(key: str) -> None:
    """Record a failed login attempt for sliding-window rate limiting."""
    settings = get_settings()
    window = max(10, settings.login_rate_limit_window_seconds)
    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            rkey = f"stockflow:rl:{key}"
            count = redis_client.incr(rkey)
            if count == 1:
                redis_client.expire(rkey, window)
        except Exception:
            pass
    now = time.time()
    cutoff = now - window
    with _MEM_LOCK:
        dq = _LOGIN_ATTEMPTS[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        dq.append(now)


def clear_login_failures(key: str) -> None:
    """Reset failed login counter upon successful login."""
    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            redis_client.delete(f"stockflow:rl:{key}")
        except Exception:
            pass
    with _MEM_LOCK:
        _LOGIN_ATTEMPTS.pop(key, None)
