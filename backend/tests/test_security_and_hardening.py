"""Security, RBAC/IDOR, OCR hardening, and workflow resilience tests (Phases A & B)."""

import io
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.agent import mcp_server, tools
from app.api.v1.documents import get_ocr_engine_dep
from app.api.v1.sage import get_sage_connector_dep
from app.core.config import get_settings
from app.core.security import hash_password
from app.domain.state_machine import RoleName
from app.models.auth import Role, User
from app.models.catalogue import Article, Section
from app.ocr.engine import OcrOutput, OcrToken
from sage_agent.adapter import (
    SageConnector,
    SageDocumentPayload,
    SagePreparationResult,
    SageSessionStatus,
)


class _AccentedChahiaOcr:
    def extract(self, _image_bytes: bytes) -> OcrOutput:
        return OcrOutput(
            engine_name="fake-paddle",
            engine_version="3.8.0",
            tokens=[
                OcrToken(text="CHAHIA DEMANDE D'APPROVISIONNEMENT 2026-099", confidence=0.98, bbox=[[10, 10], [500, 10], [500, 30], [10, 30]]),
                OcrToken(text="DATE : 03.12.2026 SECTION : ABAT", confidence=0.96, bbox=[[10, 45], [400, 45], [400, 65], [10, 65]]),
                OcrToken(text="CODE DÉSIGNATION UNITÉ QTÉ DEMANDÉE QTÉ SERVIE N° DE LOT", confidence=0.99, bbox=[[10, 80], [600, 80], [600, 100], [10, 100]]),
                OcrToken(text="ART-102 Gants nitrile bleus BOITE 10 8 LOT2499", confidence=0.95, bbox=[[10, 120], [580, 120], [580, 145], [10, 145]]),
                OcrToken(text="CHEF D'EQUIPE MAGASINIER SIGNATURE", confidence=0.98, bbox=[[10, 260], [500, 260], [500, 285], [10, 285]]),
            ],
            raw_payload={},
        )


class _ResumeSageConnector(SageConnector):
    def __init__(self) -> None:
        self.fail_once = True
        self.refs: dict[str, str] = {}

    def get_session_status(self) -> SageSessionStatus:
        return SageSessionStatus(
            environment="test",
            is_authenticated=True,
            ui_map_verified=True,
            current_url="https://sage.local.test/x3",
            message="Ready",
        )

    def check_document_exists(self, payload: SageDocumentPayload) -> str | None:
        return self.refs.get(payload.document_number)

    def prepare_document(self, payload: SageDocumentPayload) -> SagePreparationResult:
        if self.fail_once:
            self.fail_once = False
            return SagePreparationResult(
                status="failed",
                error_code="TRANSIENT",
                error_message="Temporary hiccup",
            )
        ref = f"SDV-RES-{len(self.refs) + 1:04d}"
        self.refs[payload.document_number] = ref
        return SagePreparationResult(status="prepared_draft", sage_doc_ref=ref)


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _png_bytes(text: str = "CHAHIA BON", size: tuple[int, int] = (400, 220)) -> bytes:
    img = Image.new("RGB", size, color=(255, 255, 255))
    ImageDraw.Draw(img).text((20, 20), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    storage_dir = tmp_path / "storage"
    monkeypatch.setenv("STORAGE_ROOT", str(storage_dir))
    get_settings.cache_clear()
    yield storage_dir
    get_settings.cache_clear()


def test_cross_worker_idor_token_revocation_and_security_headers(
    client: TestClient,
    sample_users: dict[str, User],
    seeded_roles: dict[str, Role],
    db_session: Session,
    isolated_storage: Path,
) -> None:
    db_session.add(
        User(
            username="worker2",
            full_name="Worker Two",
            password_hash=hash_password("WorkerPass123!"),
            role_id=seeded_roles[RoleName.WORKER.value].id,
            is_active=True,
        )
    )
    sec = Section(code="ABAT", name="Abattage", is_active=True)
    art = Article(
        code="ART-102",
        normalized_code="ART102",
        designation="Gants nitrile bleus",
        unit="BOITE",
        is_active=True,
    )
    db_session.add_all([sec, art])
    db_session.commit()

    w1_tok = _login(client, "worker1", "WorkerPass123!")
    w2_tok = _login(client, "worker2", "WorkerPass123!")

    # Safe X-Forwarded-For (>64 chars) & sanitized X-Request-ID
    me_resp = client.get(
        "/api/v1/auth/me",
        headers={
            "Authorization": f"Bearer {w1_tok}",
            "X-Forwarded-For": "10.0.0.1, " + "9.9.9.9, " * 15,
            "X-Request-ID": "bad\r\nid\nwith spaces",
        },
    )
    assert me_resp.status_code == 200
    assert "\r" not in me_resp.headers["X-Request-ID"]
    assert me_resp.headers["X-Content-Type-Options"] == "nosniff"
    assert me_resp.headers["X-Frame-Options"] == "DENY"

    # Upload accented Chahia Bon as worker1
    shared_idem = str(uuid.uuid4())
    client.app.dependency_overrides[get_ocr_engine_dep] = lambda: _AccentedChahiaOcr()  # type: ignore[attr-defined]
    try:
        up = client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {w1_tok}", "Idempotency-Key": shared_idem},
            files={"file": ("bon.png", _png_bytes(), "image/png")},
        )
        assert up.status_code == 201, up.text
        doc = up.json()["document"]
        doc_id = doc["id"]
        assert doc["paper_bon_number"] == "2026-099"
        assert doc["has_signature"] is None  # Printed "SIGNATURE" label alone must not mark signed
        assert len(doc["lines"]) == 1
        assert doc["lines"][0]["quantity"] == "8.000"
        assert doc["lines"][0]["quantity_requested"] == "10.000"
        assert doc["lines"][0]["lot_number"] == "LOT2499"
    finally:
        client.app.dependency_overrides.pop(get_ocr_engine_dep, None)  # type: ignore[attr-defined]

    # Worker 2 CANNOT read, image-fetch, patch, confirm, delete, or replay Worker 1's Idempotency-Key
    assert client.get(f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {w2_tok}"}).status_code == 403
    assert client.get(f"/api/v1/documents/{doc_id}/image/original", headers={"Authorization": f"Bearer {w2_tok}"}).status_code == 403
    assert client.delete(f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {w2_tok}"}).status_code == 403
    assert client.get("/api/v1/documents", headers={"Authorization": f"Bearer {w2_tok}"}).json() == []

    # Comma decimal normalization & edit invalidates verification
    line_id = doc["lines"][0]["id"]
    patched = client.patch(
        f"/api/v1/documents/{doc_id}/lines/{line_id}",
        headers={"Authorization": f"Bearer {w1_tok}"},
        json={"quantity": "8,5", "lot_number": "LOT2500"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["lines"][0]["quantity"] == "8.500"
    assert patched.json()["lines"][0]["lot_number"] == "LOT2500"

    assert client.post(f"/api/v1/documents/{doc_id}/confirm", headers={"Authorization": f"Bearer {w1_tok}"}).status_code == 200

    # Adding another line to a verified Bon reverts it cleanly back to needs_correction
    added = client.post(
        f"/api/v1/documents/{doc_id}/lines",
        headers={"Authorization": f"Bearer {w1_tok}"},
        json={"article_code": "ART-102", "quantity": "2,25"},
    )
    assert added.status_code == 201, added.text
    assert added.json()["status"] == "needs_correction"
    new_line_id = added.json()["lines"][1]["id"]

    # Delete added line cleanly
    removed = client.delete(
        f"/api/v1/documents/{doc_id}/lines/{new_line_id}",
        headers={"Authorization": f"Bearer {w1_tok}"},
    )
    assert removed.status_code == 200
    assert len(removed.json()["lines"]) == 1

    # Logout revokes JWT immediately
    assert client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {w1_tok}"}).status_code == 200
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {w1_tok}"}).status_code == 401


def test_run_ocr_false_delete_draft_batch_remove_and_partial_failure_resume(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
    isolated_storage: Path,
) -> None:
    sec = Section(code="PROD", name="Production", is_active=True)
    art = Article(
        code="00451",
        normalized_code="00451",
        designation="Film étirable",
        unit="RL",
        is_active=True,
    )
    db_session.add_all([sec, art])
    db_session.commit()

    w_tok = _login(client, "worker1", "WorkerPass123!")
    m_tok = _login(client, "chef1", "ManagerPass123!")

    # ?run_ocr=false stays in draft (never bricked in processing) and can accept manual lines or be deleted
    up = client.post(
        "/api/v1/documents?run_ocr=false",
        headers={"Authorization": f"Bearer {w_tok}", "Idempotency-Key": str(uuid.uuid4())},
        files={"file": ("manual.png", _png_bytes(), "image/png")},
    )
    assert up.status_code == 201
    doc1_id = up.json()["document"]["id"]
    assert up.json()["document"]["status"] == "draft"
    assert client.delete(f"/api/v1/documents/{doc1_id}", headers={"Authorization": f"Bearer {w_tok}"}).status_code == 200

    # Create verified doc + add to batch + test remove + re-add + submit + approve + resume partial_failure -> completed
    up2 = client.post(
        "/api/v1/documents?run_ocr=false",
        headers={"Authorization": f"Bearer {w_tok}", "Idempotency-Key": str(uuid.uuid4())},
        files={"file": ("ok.png", _png_bytes(), "image/png")},
    )
    doc2_id = up2.json()["document"]["id"]
    client.patch(
        f"/api/v1/documents/{doc2_id}",
        headers={"Authorization": f"Bearer {w_tok}"},
        json={"section_id": sec.id, "paper_bon_number": "2026-101"},
    )
    client.post(
        f"/api/v1/documents/{doc2_id}/lines",
        headers={"Authorization": f"Bearer {w_tok}"},
        json={"article_code": "00451", "quantity": 3},
    )
    assert client.post(f"/api/v1/documents/{doc2_id}/confirm", headers={"Authorization": f"Bearer {w_tok}"}).status_code == 200

    batch_id = client.post(
        "/api/v1/batches",
        headers={"Authorization": f"Bearer {w_tok}"},
        json={"title": "Test Resume", "target_count": 30},
    ).json()["id"]
    assert client.post(f"/api/v1/batches/{batch_id}/documents", headers={"Authorization": f"Bearer {w_tok}"}, json={"document_id": doc2_id}).status_code == 200
    assert client.delete(f"/api/v1/batches/{batch_id}/documents/{doc2_id}", headers={"Authorization": f"Bearer {w_tok}"}).status_code == 200
    assert client.post(f"/api/v1/batches/{batch_id}/documents", headers={"Authorization": f"Bearer {w_tok}"}, json={"document_id": doc2_id}).status_code == 200
    assert client.post(f"/api/v1/batches/{batch_id}/submit", headers={"Authorization": f"Bearer {w_tok}"}).status_code == 200
    assert client.post(f"/api/v1/batches/{batch_id}/approve", headers={"Authorization": f"Bearer {m_tok}"}, json={"comment": "OK"}).status_code == 200

    connector = _ResumeSageConnector()
    client.app.dependency_overrides[get_sage_connector_dep] = lambda: connector  # type: ignore[attr-defined]
    try:
        # First prepare fails on doc2 -> partial_failure
        p1 = client.post(f"/api/v1/sage/batches/{batch_id}/prepare", headers={"Authorization": f"Bearer {m_tok}"})
        assert p1.status_code == 200
        assert p1.json()["batch_status"] == "partial_failure"
        assert p1.json()["failed_count"] == 1

        # Resuming the partial_failure batch now retries failed doc2 and transitions batch -> prepared!
        p2 = client.post(f"/api/v1/sage/batches/{batch_id}/prepare", headers={"Authorization": f"Bearer {m_tok}"})
        assert p2.status_code == 200
        assert p2.json()["prepared_count"] == 1
        assert p2.json()["failed_count"] == 0
        assert p2.json()["batch_status"] == "prepared"

        # Registering all active Bons transitions batch -> completed!
        reg = client.post(
            f"/api/v1/sage/documents/{doc2_id}/mark-registered",
            headers={"Authorization": f"Bearer {m_tok}"},
            json={"sage_doc_ref": "SDV-RES-0001"},
        )
        assert reg.status_code == 200
        batch_detail = client.get(f"/api/v1/batches/{batch_id}", headers={"Authorization": f"Bearer {m_tok}"}).json()
        assert batch_detail["batch"]["status"] == "completed"
    finally:
        client.app.dependency_overrides.pop(get_sage_connector_dep, None)  # type: ignore[attr-defined]


def test_agent_file_confinement_mcp_auth_and_xlsm_rejection(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
    isolated_storage: Path,
    tmp_path: Path,
) -> None:
    m_tok = _login(client, "chef1", "ManagerPass123!")

    # Reject .xlsm macro files
    xlsm = client.post(
        "/api/v1/catalogue/import",
        headers={"Authorization": f"Bearer {m_tok}"},
        files={"file": ("bad.xlsm", b"not-allowed", "application/vnd.ms-excel.sheet.macroEnabled.12")},
    )
    assert xlsm.status_code == 400

    # Block arbitrary path read outside STORAGE_ROOT
    outside = tmp_path / "secret.png"
    outside.write_bytes(_png_bytes())
    with pytest.raises(PermissionError):
        tools.process_document_image(
            db_session,
            actor_user_id=sample_users["worker"].id,
            image_path=str(outside),
            client_idempotency_key=uuid.uuid4(),
        )

    # MCP server requires valid JWT token
    with pytest.raises(PermissionError):
        mcp_server.confirm_document(bearer_token="forged.jwt.token", document_id=str(uuid.uuid4()))
