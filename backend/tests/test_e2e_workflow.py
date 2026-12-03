"""End-to-end operational workflow test: 3 workers -> 35 multi-line Bons -> Batch -> Sage Prep -> Report."""

import io
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.api.v1.documents import get_ocr_engine_dep
from app.api.v1.sage import get_sage_connector_dep
from app.core.config import get_settings
from app.core.security import hash_password
from app.domain.state_machine import RoleName
from app.models.auth import Role, User
from app.models.catalogue import Section
from app.ocr.engine import OcrOutput, OcrToken
from sage_agent.adapter import (
    SageConnector,
    SageDocumentPayload,
    SagePreparationResult,
    SageSessionStatus,
)


class _MultiLineOcr:
    def __init__(self, idx: int) -> None:
        self.idx = idx

    def extract(self, _image_bytes: bytes) -> OcrOutput:
        return OcrOutput(
            engine_name="fake-paddle",
            engine_version="1.0",
            tokens=[
                OcrToken(text=f"BS-E2E-{self.idx:03d}", confidence=0.96, bbox=[[10, 10], [120, 10], [120, 30], [10, 30]]),
                OcrToken(text="PROD", confidence=0.95, bbox=[[10, 40], [70, 40], [70, 60], [10, 60]]),
                OcrToken(text="ART-01", confidence=0.95, bbox=[[10, 80], [80, 80], [80, 100], [10, 100]]),
                OcrToken(text="4 KG", confidence=0.95, bbox=[[110, 80], [160, 80], [160, 100], [110, 100]]),
                OcrToken(text="ART-02", confidence=0.95, bbox=[[10, 120], [80, 120], [80, 140], [10, 140]]),
                OcrToken(text="2 UN", confidence=0.95, bbox=[[110, 120], [160, 120], [160, 140], [110, 140]]),
            ],
            raw_payload={},
        )


class _InterruptibleSageConnector(SageConnector):
    """Simulates interruption on document #5, then safe resume without duplicates."""

    def __init__(self) -> None:
        self.created_docs: dict[str, tuple[str, int]] = {}
        self.interrupt_doc_number: str | None = None

    def get_session_status(self) -> SageSessionStatus:
        return SageSessionStatus(
            environment="test",
            is_authenticated=True,
            ui_map_verified=True,
            current_url="https://sage.local.test/x3",
            message="Ready",
        )

    def check_document_exists(self, payload: SageDocumentPayload) -> str | None:
        hit = self.created_docs.get(payload.document_number)
        return hit[0] if hit else None

    def prepare_document(self, payload: SageDocumentPayload) -> SagePreparationResult:
        if payload.document_number == self.interrupt_doc_number:
            self.interrupt_doc_number = None
            return SagePreparationResult(
                status="failed",
                error_code="SESSION_INTERRUPTED",
                error_message="Simulated Sage timeout during batch",
            )
        ref = f"SDV-E2E-{len(self.created_docs) + 1:04d}"
        self.created_docs[payload.document_number] = (ref, len(payload.lines))
        return SagePreparationResult(status="prepared_draft", sage_doc_ref=ref)


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _bon_png(seed: int) -> bytes:
    img = Image.new("RGB", (300, 180), color=(255, 255, 255))
    ImageDraw.Draw(img).text((10, 10), f"BON E2E {seed}", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _catalogue_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["Code", "Designation", "Unite"])
    ws.append(["ART-01", "Barquette Poulet", "KG"])
    ws.append(["ART-02", "Couteau Desossage", "UN"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path / "storage"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_full_end_to_end_35_bons_interrupt_resume_and_report(
    client: TestClient,
    sample_users: dict[str, User],
    seeded_roles: dict[str, Role],
    db_session: Session,
    isolated_storage,
) -> None:
    for idx in (2, 3):
        db_session.add(
            User(
                username=f"worker{idx}",
                full_name=f"Worker {idx}",
                password_hash=hash_password("WorkerPass123!"),
                role_id=seeded_roles[RoleName.WORKER.value].id,
                is_active=True,
            )
        )
    db_session.add(Section(code="PROD", name="Production", is_active=True))
    db_session.commit()

    worker_tokens = [
        _login(client, "worker1", "WorkerPass123!"),
        _login(client, "worker2", "WorkerPass123!"),
        _login(client, "worker3", "WorkerPass123!"),
    ]
    manager_token = _login(client, "chef1", "ManagerPass123!")

    # Import catalogue
    imp = client.post(
        "/api/v1/catalogue/import",
        headers={"Authorization": f"Bearer {manager_token}"},
        files={"file": ("cat.xlsx", _catalogue_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imp.status_code == 200

    # Create shared batch
    batch_id = client.post(
        "/api/v1/batches",
        headers={"Authorization": f"Bearer {worker_tokens[0]}"},
        json={"title": "E2E Shift Batch", "target_count": 35},
    ).json()["id"]

    sage_stub = _InterruptibleSageConnector()
    client.app.dependency_overrides[get_sage_connector_dep] = lambda: sage_stub  # type: ignore[attr-defined]

    doc_ids: list[str] = []
    doc_numbers: list[str] = []
    try:
        for i in range(35):
            w_tok = worker_tokens[i % 3]
            client.app.dependency_overrides[get_ocr_engine_dep] = (  # type: ignore[attr-defined]
                lambda idx=i: _MultiLineOcr(idx)
            )
            up = client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {w_tok}", "Idempotency-Key": str(uuid.uuid4())},
                files={"file": (f"bon_{i}.png", _bon_png(i), "image/png")},
            )
            assert up.status_code == 201
            doc = up.json()["document"]
            doc_ids.append(doc["id"])
            doc_numbers.append(doc["document_number"])

            if i == 0:
                # Test OCR reprocess on doc 0 before confirmation
                reproc = client.post(
                    f"/api/v1/documents/{doc['id']}/reprocess",
                    headers={"Authorization": f"Bearer {w_tok}"},
                )
                assert reproc.status_code == 200
                assert len(reproc.json()["lines"]) == 2

            assert (
                client.post(
                    f"/api/v1/documents/{doc['id']}/confirm",
                    headers={"Authorization": f"Bearer {w_tok}"},
                ).status_code
                == 200
            )
            assert (
                client.post(
                    f"/api/v1/batches/{batch_id}/documents",
                    headers={"Authorization": f"Bearer {w_tok}"},
                    json={"document_id": doc["id"]},
                ).status_code
                == 200
            )
    finally:
        client.app.dependency_overrides.pop(get_ocr_engine_dep, None)  # type: ignore[attr-defined]

    try:
        assert (
            client.post(
                f"/api/v1/batches/{batch_id}/submit",
                headers={"Authorization": f"Bearer {worker_tokens[0]}"},
            ).status_code
            == 200
        )

        # Manager rejects doc 0; remaining 34 are approved
        assert (
            client.post(
                f"/api/v1/documents/{doc_ids[0]}/reject",
                headers={"Authorization": f"Bearer {manager_token}"},
                json={"return_for_correction": False, "comment": "Unreadable stamp"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/batches/{batch_id}/approve",
                headers={"Authorization": f"Bearer {manager_token}"},
                json={"comment": "Approved 34 Bons"},
            ).status_code
            == 200
        )

        # Interrupt on doc #5 -> 33 prepared, 1 failed, 1 rejected
        sage_stub.interrupt_doc_number = doc_numbers[5]
        prep = client.post(
            f"/api/v1/sage/batches/{batch_id}/prepare",
            headers={"Authorization": f"Bearer {manager_token}"},
        )
        assert prep.status_code == 200, prep.text
        assert prep.json()["prepared_count"] == 33
        assert prep.json()["failed_count"] == 1
        assert prep.json()["batch_status"] == "partial_failure"

        # Check batch preparation report shows can_resume=True
        report1 = client.get(
            f"/api/v1/sage/batches/{batch_id}/report",
            headers={"Authorization": f"Bearer {manager_token}"},
        ).json()
        assert report1["can_resume"] is True
        assert report1["failed"] == 1
        assert report1["prepared_in_sage"] == 33

        # Safe retry on failed doc #5 recovers cleanly -> 34 unique Sage documents, each with 2 lines
        assert (
            client.post(
                f"/api/v1/sage/documents/{doc_ids[5]}/retry",
                headers={"Authorization": f"Bearer {manager_token}"},
            ).status_code
            == 200
        )
        assert len(sage_stub.created_docs) == 34
        assert all(line_cnt == 2 for _ref, line_cnt in sage_stub.created_docs.values())

        # Manager registers all 34 prepared docs
        for did in doc_ids[1:]:
            reg = client.post(
                f"/api/v1/sage/documents/{did}/mark-registered",
                headers={"Authorization": f"Bearer {manager_token}"},
                json={"comment": "Finalized"},
            )
            assert reg.status_code == 200

        report2 = client.get(
            f"/api/v1/sage/batches/{batch_id}/report",
            headers={"Authorization": f"Bearer {manager_token}"},
        ).json()
        assert report2["can_resume"] is False
        assert report2["registered_in_sage"] == 34
        assert report2["rejected"] == 1
        assert report2["failed"] == 0
    finally:
        client.app.dependency_overrides.pop(get_sage_connector_dep, None)  # type: ignore[attr-defined]
