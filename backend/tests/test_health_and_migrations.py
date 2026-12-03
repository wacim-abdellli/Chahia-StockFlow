"""Tests for /health endpoint and Alembic initial migration round-trip."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

EXPECTED_TABLES = {
    "roles",
    "users",
    "sections",
    "articles",
    "batches",
    "documents",
    "document_lines",
    "batch_documents",
    "attachments",
    "ocr_results",
    "correction_history",
    "approvals",
    "sage_sessions",
    "sage_movements",
    "audit_logs",
}


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")
    body = response.json()
    assert body == {"status": "ok", "environment": "test", "database": "ok"}


def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_path = tmp_path / "alembic_verify.db"
    db_url = f"sqlite:///{db_path}"
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    tables_after_upgrade = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables_after_upgrade)
    engine.dispose()

    command.downgrade(cfg, "base")
    engine = create_engine(db_url)
    tables_after_downgrade = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES.isdisjoint(tables_after_downgrade)
    engine.dispose()
