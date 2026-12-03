"""Tests for JWT authentication, RBAC enforcement, and audit logging."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.auth import User


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_login_success_and_audit_log(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
) -> None:
    token = _login(client, "worker1", "WorkerPass123!")

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "worker1"
    assert me.json()["role_name"] == "worker"

    logs = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "auth.login_succeeded")
    ).all()
    assert len(logs) == 1
    assert logs[0].actor_user_id == sample_users["worker"].id


def test_login_failures_and_inactive_user(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
) -> None:
    bad = client.post(
        "/api/v1/auth/login",
        json={"username": "worker1", "password": "WrongPassword!"},
    )
    assert bad.status_code == 401

    inactive = client.post(
        "/api/v1/auth/login",
        json={"username": "disabled1", "password": "DisabledPass123!"},
    )
    assert inactive.status_code == 403

    failed_logs = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "auth.login_failed")
    ).all()
    assert len(failed_logs) == 1


def test_rbac_user_management_and_audit_access(
    client: TestClient,
    sample_users: dict[str, User],
) -> None:
    worker_token = _login(client, "worker1", "WorkerPass123!")
    manager_token = _login(client, "chef1", "ManagerPass123!")
    admin_token = _login(client, "admin1", "AdminPass123!")

    # Worker cannot list or create users, nor read audit logs
    assert (
        client.get("/api/v1/users", headers={"Authorization": f"Bearer {worker_token}"}).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/audit-logs", headers={"Authorization": f"Bearer {worker_token}"}
        ).status_code
        == 403
    )

    # Manager can list users & audit logs, but cannot create users (admin-only)
    assert (
        client.get(
            "/api/v1/users", headers={"Authorization": f"Bearer {manager_token}"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/users",
            headers={"Authorization": f"Bearer {manager_token}"},
            json={
                "username": "worker2",
                "full_name": "Worker Two",
                "password": "StrongPassword123!",
                "role": "worker",
            },
        ).status_code
        == 403
    )

    # Admin creates worker2 and manager verifies audit trail
    created = client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "username": "worker2",
            "full_name": "Worker Two",
            "password": "StrongPassword123!",
            "role": "worker",
        },
    )
    assert created.status_code == 201
    assert created.json()["role_name"] == "worker"

    audit_resp = client.get(
        "/api/v1/audit-logs?action=user.created",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert audit_resp.status_code == 200
    entries = audit_resp.json()
    assert len(entries) == 1
    assert entries[0]["details"]["username"] == "worker2"


def test_missing_or_invalid_token_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )
