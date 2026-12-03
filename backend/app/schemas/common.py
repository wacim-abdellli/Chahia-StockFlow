"""Pydantic schemas for authentication, users, health, and audit logs."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.state_machine import RoleName


class HealthResponse(BaseModel):
    """System health status response."""

    status: str
    environment: str
    database: str


class LoginRequest(BaseModel):
    """Username and password authentication payload."""

    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class TokenResponse(BaseModel):
    """Issued JWT access token response."""

    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int


class UserRead(BaseModel):
    """Public user representation (never includes password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str
    role_name: str
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class UserCreate(BaseModel):
    """Admin payload to create a worker, manager, or admin account."""

    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: RoleName


class UserUpdate(BaseModel):
    """Admin payload to update an account's name, role, active flag, or password."""

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role: RoleName | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    """Authenticated user password change payload."""

    current_password: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class AuditLogRead(BaseModel):
    """Audit log entry returned to managers and admins."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: UUID | None
    actor_type: str
    action: str
    entity_type: str
    entity_id: str
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime
