"""Tests for Phase 6: 3-worker shared batches, 40-Bon scale, and manager approvals."""

import io
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.api.v1.documents import get_ocr_engine_dep
from app.core.config import get_settings
from app.core.security import hash_password
from app.domain.state_machine import RoleName
from app.models.auth import Role, User
from app.models.catalogue import Article, Section
from app.ocr.engine import OcrOutput, OcrToken


class _BatchFakeOcr:
    def __init__(self, idx: int) -> None:
        self.idx = idx

    def extract(self, _image_bytes: bytes) -> OcrOutput:
        return OcrOutput(
            engine_name="fake",
            engine_version="1.0",
            tokens=[
                OcrToken(text=f"BS-{self.idx:03d}", confidence=0.98, bbox=[[10, 10], [100, 10], [100, 30], [10, 30]]),
                OcrToken(text="ABAT", confidence=0.98, bbox=[[10, 40], [80, 40], [80, 60], [10, 60]]),
                OcrToken(text="ART-100", confidence=0.98, bbox=[[10, 80], [90, 80], [90, 100], [10, 100]]),
                OcrToken(text="2 UN", confidence=0.98, bbox=[[120, 80], [180, 80], [180, 100], [120, 100]]),
            ],
            raw_payload={},
        )


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _unique_bon_png(seed: int) -> bytes:
    img = Image.new("RGB", (320, 200), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), f"BON {seed}", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def isolated_storage(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path / "storage"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_three_workers_40_bons_batch_and_manager_controls(
    client: TestClient,
    sample_users: dict[str, User],
    seeded_roles: dict[str, Role],
    db_session: Session,
    isolated_storage,
) -> None:
    # Add two more warehouse workers (total 3 workers + 1 manager)
    for idx in (2, 3):
        db_session.add(
            User(
                username=f"worker{idx}",
                full_name=f"Warehouse Worker {idx}",
                password_hash=hash_password("WorkerPass123!"),
                role_id=seeded_roles[RoleName.WORKER.value].id,
                is_active=True,
            )
        )
    sec = Section(code="ABAT", name="Abattage", is_active=True)
    art = Article(
        code="ART-100",
        normalized_code="ART100",
        designation="Couteau pro",
        unit="UN",
        is_active=True,
    )
    db_session.add_all([sec, art])
    db_session.commit()

    worker_tokens = [
        _login(client, "worker1", "WorkerPass123!"),
        _login(client, "worker2", "WorkerPass123!"),
        _login(client, "worker3", "WorkerPass123!"),
    ]
    manager_token = _login(client, "chef1", "ManagerPass123!")

    # Worker 1 creates shared batch targeting 40 Bons
    batch_resp = client.post(
        "/api/v1/batches",
        headers={"Authorization": f"Bearer {worker_tokens[0]}"},
        json={"title": "Morning Shift Batch", "target_count": 40},
    )
    assert batch_resp.status_code == 201
    batch_id = batch_resp.json()["id"]

    doc_ids: list[str] = []
    try:
        for i in range(40):
            w_token = worker_tokens[i % 3]
            client.app.dependency_overrides[get_ocr_engine_dep] = (  # type: ignore[attr-defined]
                lambda idx=i: _BatchFakeOcr(idx)
            )
            up = client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {w_token}", "Idempotency-Key": str(uuid.uuid4())},
                files={"file": (f"bon_{i}.png", _unique_bon_png(i), "image/png")},
            )
            assert up.status_code == 201, up.text
            doc_id = up.json()["document"]["id"]
            doc_ids.append(doc_id)

            conf = client.post(
                f"/api/v1/documents/{doc_id}/confirm",
                headers={"Authorization": f"Bearer {w_token}"},
            )
            assert conf.status_code == 200, conf.text

            added = client.post(
                f"/api/v1/batches/{batch_id}/documents",
                headers={"Authorization": f"Bearer {w_token}"},
                json={"document_id": doc_id},
            )
            assert added.status_code == 200, added.text
    finally:
        client.app.dependency_overrides.pop(get_ocr_engine_dep, None)  # type: ignore[attr-defined]

    # Duplicate assignment to another batch must be rejected (409 Conflict)
    other_batch = client.post(
        "/api/v1/batches",
        headers={"Authorization": f"Bearer {worker_tokens[1]}"},
        json={"title": "Other Batch", "target_count": 30},
    ).json()
    dup_add = client.post(
        f"/api/v1/batches/{other_batch['id']}/documents",
        headers={"Authorization": f"Bearer {worker_tokens[1]}"},
        json={"document_id": doc_ids[0]},
    )
    assert dup_add.status_code == 409

    # Submit batch for manager review
    submitted = client.post(
        f"/api/v1/batches/{batch_id}/submit",
        headers={"Authorization": f"Bearer {worker_tokens[0]}"},
    )
    assert submitted.status_code == 200
    detail = submitted.json()
    assert detail["batch"]["status"] == "in_review"
    assert detail["counts"]["total"] == 40
    assert detail["counts"]["awaiting_manager"] == 40
    assert detail["contributor_usernames"] == ["worker1", "worker2", "worker3"]

    # Manager rejects 1 Bon cleanly without blocking the remaining 39
    rejected = client.post(
        f"/api/v1/documents/{doc_ids[0]}/reject",
        headers={"Authorization": f"Bearer {manager_token}"},
        json={"return_for_correction": False, "comment": "Missing supervisor signature"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["decision"] == "rejected"

    # Worker cannot approve batch (403)
    worker_approve = client.post(
        f"/api/v1/batches/{batch_id}/approve",
        headers={"Authorization": f"Bearer {worker_tokens[0]}"},
        json={"comment": "Trying to self-approve"},
    )
    assert worker_approve.status_code == 403

    # Manager approves batch for Sage preparation
    approved = client.post(
        f"/api/v1/batches/{batch_id}/approve",
        headers={"Authorization": f"Bearer {manager_token}"},
        json={"comment": "Approved 39 valid Bons for Sage draft prep"},
    )
    assert approved.status_code == 200
    approved_detail = approved.json()
    assert approved_detail["batch"]["status"] == "approved_for_sage"
    assert approved_detail["counts"]["awaiting_manager"] == 39
    assert approved_detail["counts"]["rejected"] == 1
