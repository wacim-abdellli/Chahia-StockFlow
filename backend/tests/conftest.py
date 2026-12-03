"""Shared pytest fixtures for Phase 1 backend tests."""

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.core.security import hash_password  # noqa: E402
from app.db.session import _configure_sqlite_pragmas, get_db  # noqa: E402
from app.domain.state_machine import RoleName  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base, Role, User  # noqa: E402
from app.scripts.seed import seed_roles  # noqa: E402


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Create a fresh SQLite database per test with foreign keys enabled."""
    db_file = tmp_path / "test_stockflow.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    _configure_sqlite_pragmas(engine)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def seeded_roles(db_session: Session) -> dict[str, Role]:
    """Seed canonical worker, manager, and admin roles."""
    roles = seed_roles(db_session)
    db_session.commit()
    return roles


@pytest.fixture()
def sample_users(db_session: Session, seeded_roles: dict[str, Role]) -> dict[str, User]:
    """Create worker, manager, and admin test accounts."""
    users = {
        "worker": User(
            username="worker1",
            full_name="Warehouse Worker 1",
            password_hash=hash_password("WorkerPass123!"),
            role_id=seeded_roles[RoleName.WORKER.value].id,
            is_active=True,
        ),
        "manager": User(
            username="chef1",
            full_name="Warehouse Chef",
            password_hash=hash_password("ManagerPass123!"),
            role_id=seeded_roles[RoleName.MANAGER.value].id,
            is_active=True,
        ),
        "admin": User(
            username="admin1",
            full_name="System Admin",
            password_hash=hash_password("AdminPass123!"),
            role_id=seeded_roles[RoleName.ADMIN.value].id,
            is_active=True,
        ),
        "inactive": User(
            username="disabled1",
            full_name="Disabled User",
            password_hash=hash_password("DisabledPass123!"),
            role_id=seeded_roles[RoleName.WORKER.value].id,
            is_active=False,
        ),
    }
    for user in users.values():
        db_session.add(user)
    db_session.commit()
    for user in users.values():
        db_session.refresh(user)
    return users


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by the isolated test DB session."""
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
