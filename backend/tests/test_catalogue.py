"""Tests for Phase 2 article catalogue import, search, matching, and sections."""

import io

from fastapi.testclient import TestClient
from openpyxl import Workbook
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


def _build_sample_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["Code Article", "Désignation", "Unité", "Famille", "Actif"])
    ws.append(["00451", "Film étirable palette", "RL", "EMBALLAGE", "Oui"])
    ws.append(["ART-102", "Gants nitrile bleus", "BOITE", "HYGIENE", "1"])
    ws.append(["ART-205", "Couteau désossage 15cm", "UN", "OUTILLAGE", "Oui"])
    ws.append(["", "Ligne invalide sans code", "UN", "DIVERS", "Oui"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_xlsx_and_upsert_permissions(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
) -> None:
    worker_token = _login(client, "worker1", "WorkerPass123!")
    manager_token = _login(client, "chef1", "ManagerPass123!")

    xlsx_bytes = _build_sample_xlsx()

    # Worker cannot import catalogue
    forbidden = client.post(
        "/api/v1/catalogue/import",
        headers={"Authorization": f"Bearer {worker_token}"},
        files={
            "file": (
                "catalogue.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert forbidden.status_code == 403

    # Manager imports catalogue
    resp = client.post(
        "/api/v1/catalogue/import?source_version=v2026-12",
        headers={"Authorization": f"Bearer {manager_token}"},
        files={
            "file": (
                "catalogue.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp.status_code == 200, resp.text
    summary = resp.json()
    assert summary["total_rows"] == 4
    assert summary["created_count"] == 3
    assert summary["updated_count"] == 0
    assert summary["skipped_count"] == 1
    assert summary["errors"][0]["row_number"] == 5

    # Leading zeros preserved on search
    search_resp = client.get(
        "/api/v1/catalogue/articles?q=00451",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert search_resp.status_code == 200
    assert search_resp.json()[0]["code"] == "00451"

    # Re-importing updates existing rows idempotently
    reimport = client.post(
        "/api/v1/catalogue/import?source_version=v2026-12-r2",
        headers={"Authorization": f"Bearer {manager_token}"},
        files={
            "file": (
                "catalogue.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert reimport.status_code == 200
    assert reimport.json()["created_count"] == 0
    assert reimport.json()["updated_count"] == 3

    logs = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "catalogue.imported")
    ).all()
    assert len(logs) == 2


def test_exact_normalized_fuzzy_and_unmatched_article_matching(
    client: TestClient,
    sample_users: dict[str, User],
) -> None:
    manager_token = _login(client, "chef1", "ManagerPass123!")
    worker_token = _login(client, "worker1", "WorkerPass123!")

    xlsx_bytes = _build_sample_xlsx()
    imp = client.post(
        "/api/v1/catalogue/import",
        headers={"Authorization": f"Bearer {manager_token}"},
        files={
            "file": (
                "catalogue.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert imp.status_code == 200

    # Exact code match -> needs_review is False
    exact = client.get(
        "/api/v1/catalogue/match?code=ART-102",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert exact.status_code == 200
    assert exact.json()["best_match_type"] == "exact"
    assert exact.json()["needs_review"] is False
    assert exact.json()["candidates"][0]["score"] == 100.0

    # Normalized code match (missing hyphen / space) -> needs_review is True
    normalized = client.get(
        "/api/v1/catalogue/match?code=art%20102",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert normalized.status_code == 200
    assert normalized.json()["best_match_type"] == "normalized"
    assert normalized.json()["needs_review"] is True
    assert normalized.json()["candidates"][0]["article"]["code"] == "ART-102"

    # Fuzzy designation / OCR typo match -> needs_review is True
    fuzzy = client.get(
        "/api/v1/catalogue/match?code=ART-20S&designation=Couteau%20desosage",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert fuzzy.status_code == 200
    assert fuzzy.json()["best_match_type"] == "fuzzy"
    assert fuzzy.json()["needs_review"] is True
    assert fuzzy.json()["candidates"][0]["article"]["code"] == "ART-205"

    # Unmatched code
    unmatched = client.get(
        "/api/v1/catalogue/match?code=ZZZ-999999",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert unmatched.status_code == 200
    assert unmatched.json()["best_match_type"] == "unmatched"
    assert unmatched.json()["needs_review"] is True
    assert unmatched.json()["candidates"] == []


def test_manual_article_and_section_crud(
    client: TestClient,
    sample_users: dict[str, User],
) -> None:
    manager_token = _login(client, "chef1", "ManagerPass123!")
    worker_token = _login(client, "worker1", "WorkerPass123!")

    created_art = client.post(
        "/api/v1/catalogue/articles",
        headers={"Authorization": f"Bearer {manager_token}"},
        json={
            "code": "SAC-010",
            "designation": "Sac sous vide 20x30",
            "unit": "CARTON",
            "movement_family": "SORTIE_PROD",
        },
    )
    assert created_art.status_code == 201
    art_id = created_art.json()["id"]

    updated_art = client.patch(
        f"/api/v1/catalogue/articles/{art_id}",
        headers={"Authorization": f"Bearer {manager_token}"},
        json={"unit": "PAQUET"},
    )
    assert updated_art.status_code == 200
    assert updated_art.json()["unit"] == "PAQUET"

    sec = client.post(
        "/api/v1/catalogue/sections",
        headers={"Authorization": f"Bearer {manager_token}"},
        json={"code": "ABAT", "name": "Abattage Volaille"},
    )
    assert sec.status_code == 201

    sec_list = client.get(
        "/api/v1/catalogue/sections",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert sec_list.status_code == 200
    assert len(sec_list.json()) == 1
    assert sec_list.json()[0]["code"] == "ABAT"
