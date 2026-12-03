"""Tests for Phase 4-5: OpenCV preprocessing, OCR parsing, duplicate alerts, and verification."""

import io
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.documents import get_ocr_engine_dep
from app.core.config import get_settings
from app.models.auth import User
from app.models.catalogue import Article, Section
from app.models.documents import CorrectionHistory, Document
from app.ocr.engine import OcrOutput, OcrToken


class FakeOcrEngine:
    """Deterministic OCR fixture simulating clean, fuzzy, and missing-field extractions."""

    def __init__(self, tokens: list[OcrToken]) -> None:
        self._tokens = tokens

    def extract(self, _image_bytes: bytes) -> OcrOutput:
        return OcrOutput(
            engine_name="fake-paddleocr",
            engine_version="test-1.0",
            tokens=self._tokens,
            raw_payload={"items": [{"text": t.text, "confidence": t.confidence} for t in self._tokens]},
        )


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _make_bon_png_bytes(angle_deg: float = 4.0) -> bytes:
    img = Image.new("RGB", (800, 600), color=(220, 220, 220))
    draw = ImageDraw.Draw(img)
    # Draw white paper rectangle with dark border for contour/perspective check
    draw.rectangle([70, 50, 730, 540], fill=(255, 255, 255), outline=(25, 25, 25), width=4)
    draw.text((110, 90), "BON DE SORTIE N: BS-2026-88", fill=(10, 10, 10))
    draw.text((110, 130), "Section: ABAT   Date: 03/12/2026", fill=(10, 10, 10))
    draw.text((110, 210), "ART-102   Gants nitrile   5 KG", fill=(10, 10, 10))
    if angle_deg:
        img = img.rotate(angle_deg, expand=False, fillcolor=(200, 200, 200))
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


def _seed_catalogue(db_session: Session) -> tuple[Section, Article, Article]:
    sec = Section(code="ABAT", name="Abattage Volaille", is_active=True)
    art1 = Article(
        code="ART-102",
        normalized_code="ART102",
        designation="Gants nitrile bleus",
        unit="BOITE",
        is_active=True,
    )
    art2 = Article(
        code="00451",
        normalized_code="00451",
        designation="Film etirable palette",
        unit="RL",
        is_active=True,
    )
    db_session.add_all([sec, art1, art2])
    db_session.commit()
    db_session.refresh(sec)
    db_session.refresh(art1)
    db_session.refresh(art2)
    return sec, art1, art2


def test_upload_preprocess_ocr_correction_and_confirm_flow(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
    isolated_storage: Path,
) -> None:
    sec, _art1, _art2 = _seed_catalogue(db_session)
    worker_token = _login(client, "worker1", "WorkerPass123!")

    # Simulate mixed OCR: line 1 exact, line 2 poor handwritten code + unclear quantity
    fake_tokens = [
        OcrToken(text="BON N: BS-7741", confidence=0.95, bbox=[[10, 20], [200, 20], [200, 45], [10, 45]]),
        OcrToken(text="03/12/2026", confidence=0.94, bbox=[[220, 20], [320, 20], [320, 45], [220, 45]]),
        OcrToken(text="ABAT", confidence=0.92, bbox=[[10, 60], [90, 60], [90, 85], [10, 85]]),
        OcrToken(text="ART-102", confidence=0.96, bbox=[[10, 120], [100, 120], [100, 145], [10, 145]]),
        OcrToken(text="Gants nitrile", confidence=0.91, bbox=[[120, 120], [260, 120], [260, 145], [120, 145]]),
        OcrToken(text="3 BOITE", confidence=0.93, bbox=[[280, 120], [350, 120], [350, 145], [280, 145]]),
        OcrToken(text="0045I", confidence=0.61, bbox=[[10, 170], [90, 170], [90, 195], [10, 195]]),
        OcrToken(text="Film etirable", confidence=0.72, bbox=[[120, 170], [260, 170], [260, 195], [120, 195]]),
        OcrToken(text="??", confidence=0.40, bbox=[[280, 170], [320, 170], [320, 195], [280, 195]]),
    ]
    client.app.dependency_overrides[get_ocr_engine_dep] = lambda: FakeOcrEngine(fake_tokens)  # type: ignore[attr-defined]
    try:
        png_bytes = _make_bon_png_bytes()
        idem_key = str(uuid.uuid4())
        upload = client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {worker_token}", "Idempotency-Key": idem_key},
            files={"file": ("bon1.png", png_bytes, "image/png")},
        )
        assert upload.status_code == 201, upload.text
        payload = upload.json()
        assert payload["idempotent_replay"] is False
        doc = payload["document"]
        doc_id = doc["id"]
        assert doc["status"] == "needs_correction"
        assert doc["paper_bon_number"] == "BS-7741"
        assert doc["section_id"] == sec.id
        assert len(doc["lines"]) == 2
        assert doc["lines"][0]["entered_article_code"] == "ART-102"
        assert doc["lines"][0]["needs_review"] is False
        # Line 2 has uncertain handwritten code + missing quantity -> never fabricated!
        assert doc["lines"][1]["quantity"] is None
        assert doc["lines"][1]["needs_review"] is True

        # Both original and preprocessed images stored & retrievable
        assert len(doc["attachments"]) == 2
        img_resp = client.get(
            f"/api/v1/documents/{doc_id}/image/preprocessed",
            headers={"Authorization": f"Bearer {worker_token}"},
        )
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"

        # Worker cannot confirm while line 2 still lacks verified article & quantity
        bad_confirm = client.post(
            f"/api/v1/documents/{doc_id}/confirm",
            headers={"Authorization": f"Bearer {worker_token}"},
        )
        assert bad_confirm.status_code == 400

        # Worker cannot submit an unknown fabricated article code
        line2_id = doc["lines"][1]["id"]
        bad_code = client.patch(
            f"/api/v1/documents/{doc_id}/lines/{line2_id}",
            headers={"Authorization": f"Bearer {worker_token}"},
            json={"article_code": "FAKE-999", "quantity": 2},
        )
        assert bad_code.status_code == 400

        # Worker corrects line 2 to real catalogue code 00451 and quantity 4
        fixed = client.patch(
            f"/api/v1/documents/{doc_id}/lines/{line2_id}",
            headers={"Authorization": f"Bearer {worker_token}"},
            json={"article_code": "00451", "quantity": 4, "reason": "Confirmed handwritten 1"},
        )
        assert fixed.status_code == 200, fixed.text
        assert fixed.json()["lines"][1]["needs_review"] is False
        assert len(fixed.json()["corrections"]) >= 2

        # Confirm Bon -> status becomes verified
        confirmed = client.post(
            f"/api/v1/documents/{doc_id}/confirm",
            headers={"Authorization": f"Bearer {worker_token}"},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == "verified"

        # Idempotent mobile retry returns existing document without creating duplicate
        replay = client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {worker_token}", "Idempotency-Key": idem_key},
            files={"file": ("bon1.png", png_bytes, "image/png")},
        )
        assert replay.status_code == 201
        assert replay.json()["idempotent_replay"] is True
        assert replay.json()["document"]["id"] == doc_id

        # Different idempotency key with identical image triggers SHA-256 duplicate warning
        dup = client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {worker_token}", "Idempotency-Key": str(uuid.uuid4())},
            files={"file": ("bon1_again.png", png_bytes, "image/png")},
        )
        assert dup.status_code == 201
        assert len(dup.json()["duplicate_warnings"]) == 1
        assert dup.json()["duplicate_warnings"][0]["existing_document_id"] == doc_id

        # Correction history recorded in DB
        history = db_session.scalars(
            select(CorrectionHistory).where(CorrectionHistory.document_id == uuid.UUID(doc_id))
        ).all()
        assert len(history) >= 2
        assert db_session.query(Document).count() == 2
    finally:
        client.app.dependency_overrides.pop(get_ocr_engine_dep, None)  # type: ignore[attr-defined]


def test_rejects_non_image_upload(
    client: TestClient,
    sample_users: dict[str, User],
    isolated_storage: Path,
) -> None:
    worker_token = _login(client, "worker1", "WorkerPass123!")
    resp = client.post(
        "/api/v1/documents",
        headers={"Authorization": f"Bearer {worker_token}", "Idempotency-Key": str(uuid.uuid4())},
        files={"file": ("not_an_image.txt", b"hello world", "text/plain")},
    )
    assert resp.status_code == 400


def test_real_chahia_demande_approvisionnement_qte_servit_parsing(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
    isolated_storage: Path,
) -> None:
    _seed_catalogue(db_session)
    worker_token = _login(client, "worker1", "WorkerPass123!")

    # Simulate real PaddleOCR full-row spans matching Chahia's form:
    # CODE | DESIGNATION | UN | QTE DEMANDE | QTE SERVIT | N° DE LOT
    fake_tokens = [
        OcrToken(text="DEMANDE D'APPROVISIONNEMENT 2026-001", confidence=0.98, bbox=[[10, 10], [500, 10], [500, 35], [10, 35]]),
        OcrToken(text="DATE : 03/12/2026 SECTION : ABAT", confidence=0.96, bbox=[[10, 45], [400, 45], [400, 70], [10, 70]]),
        OcrToken(text="CODE DESIGNATION UN QTE DEMANDE QTE SERVIT N° DE LOT", confidence=0.99, bbox=[[10, 80], [600, 80], [600, 100], [10, 100]]),
        OcrToken(text="ART-102 Gants nitrile bleus BOITE 10 8", confidence=0.94, bbox=[[10, 120], [580, 120], [580, 145], [10, 145]]),
        OcrToken(text="00451 Film etirable palette RL 4 4", confidence=0.95, bbox=[[10, 160], [580, 160], [580, 185], [10, 185]]),
        OcrToken(text="CHEF D'EQUIPE MAGASINIER SIGNATURE", confidence=0.98, bbox=[[10, 300], [500, 300], [500, 325], [10, 325]]),
    ]
    client.app.dependency_overrides[get_ocr_engine_dep] = lambda: FakeOcrEngine(fake_tokens)  # type: ignore[attr-defined]
    try:
        up = client.post(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {worker_token}", "Idempotency-Key": str(uuid.uuid4())},
            files={"file": ("chahia_bon.png", _make_bon_png_bytes(0), "image/png")},
        )
        assert up.status_code == 201, up.text
        lines = up.json()["document"]["lines"]
        assert len(lines) == 2
        # Line 1: QTE DEMANDE=10, QTE SERVIT=8 -> extracts 8 and flags review because they differ
        assert lines[0]["entered_article_code"] == "ART-102"
        assert lines[0]["quantity"] == "8.000"
        assert lines[0]["unit"] == "BOITE"
        assert lines[0]["needs_review"] is True
        # Line 2: QTE DEMANDE=4, QTE SERVIT=4 -> extracts 4 cleanly
        assert lines[1]["entered_article_code"] == "00451"
        assert lines[1]["quantity"] == "4.000"
        assert lines[1]["unit"] == "RL"
        assert lines[1]["needs_review"] is False
    finally:
        client.app.dependency_overrides.pop(get_ocr_engine_dep, None)  # type: ignore[attr-defined]


def test_upload_without_ocr_and_rotate_90_reprocess(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
    isolated_storage: Path,
) -> None:
    import io as _io
    from PIL import Image as _Image

    _seed_catalogue(db_session)
    worker_token = _login(client, "worker1", "WorkerPass123!")

    buf = _io.BytesIO()
    _Image.new("RGB", (120, 60), color=(255, 255, 255)).save(buf, format="PNG")

    up = client.post(
        "/api/v1/documents?run_ocr=false&rotate_deg=90",
        headers={"Authorization": f"Bearer {worker_token}", "Idempotency-Key": str(uuid.uuid4())},
        files={"file": ("rot.png", buf.getvalue(), "image/png")},
    )
    assert up.status_code == 201, up.text
    doc = up.json()["document"]
    assert doc["status"] == "draft"

    orig_resp = client.get(
        f"/api/v1/documents/{doc['id']}/image/original",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert orig_resp.status_code == 200
    with _Image.open(_io.BytesIO(orig_resp.content)) as im:
        assert im.size == (60, 120)

    client.app.dependency_overrides[get_ocr_engine_dep] = lambda: FakeOcrEngine([])  # type: ignore[attr-defined]
    try:
        rep = client.post(
            f"/api/v1/documents/{doc['id']}/reprocess?rotate_deg=90",
            headers={"Authorization": f"Bearer {worker_token}"},
        )
        assert rep.status_code == 200, rep.text
        orig_after = client.get(
            f"/api/v1/documents/{doc['id']}/image/original",
            headers={"Authorization": f"Bearer {worker_token}"},
        )
        with _Image.open(_io.BytesIO(orig_after.content)) as im2:
            assert im2.size == (120, 60)
    finally:
        client.app.dependency_overrides.pop(get_ocr_engine_dep, None)  # type: ignore[attr-defined]
