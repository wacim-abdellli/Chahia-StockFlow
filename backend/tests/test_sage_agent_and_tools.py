"""Tests for Phase 8-11: sage_agent safety, Playwright UI inspection/workflow, Sage API, and 14 tools."""

import io
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.agent import mcp_server, tools
from app.api.v1.documents import get_ocr_engine_dep
from app.api.v1.sage import get_sage_connector_dep
from app.core.config import get_settings
from app.models.auth import User
from app.models.catalogue import Article, Section
from app.ocr.engine import OcrOutput, OcrToken
from sage_agent.adapter import (
    SageConnector,
    SageDocumentPayload,
    SagePreparationResult,
    SageSessionStatus,
)
from sage_agent.browser.browser_manager import BrowserManager
from sage_agent.discovery.locator_registry import LocatorRegistry, UnverifiedLocatorError
from sage_agent.discovery.sage_ui_map import LocatorSpec, PageMap, SageUiMap
from sage_agent.discovery.ui_inspector import inspect_page_structure
from sage_agent.monitoring.execution_logs import sanitize_log_data
from sage_agent.orchestrator import PlaywrightSageConnector
from sage_agent.pages.sorties_diverses_page import (
    FinalRegistrationForbiddenError,
    SortiesDiversesPage,
)
from sage_agent.workflows.create_document import execute_prepare_bon_workflow


class _FakeOcr:
    def extract(self, _image_bytes: bytes) -> OcrOutput:
        return OcrOutput(
            engine_name="fake",
            engine_version="1.0",
            tokens=[
                OcrToken(text="ABAT", confidence=0.98, bbox=[[10, 10], [80, 10], [80, 30], [10, 30]]),
                OcrToken(text="ART-500", confidence=0.98, bbox=[[10, 50], [90, 50], [90, 70], [10, 70]]),
                OcrToken(text="12 KG", confidence=0.98, bbox=[[110, 50], [170, 50], [170, 70], [110, 70]]),
            ],
            raw_payload={},
        )


class _StubSageConnector(SageConnector):
    """Deterministic SageConnector simulating draft prep, timeout, and read-back duplicate check."""

    def __init__(self) -> None:
        self.created_refs: dict[str, str] = {}
        self.fail_first_for_doc: set[str] = set()
        self.timed_out_but_created: set[str] = set()

    def get_session_status(self) -> SageSessionStatus:
        return SageSessionStatus(
            environment="test",
            is_authenticated=True,
            ui_map_verified=True,
            current_url="https://sage.local.test/x3",
            message="Stub authorized session ready.",
        )

    def check_document_exists(self, payload: SageDocumentPayload) -> str | None:
        if payload.document_number in self.timed_out_but_created:
            ref = f"SDV-REC-{len(self.created_refs) + 1:04d}"
            self.created_refs[payload.document_number] = ref
            self.timed_out_but_created.discard(payload.document_number)
            return ref
        return self.created_refs.get(payload.document_number)

    def prepare_document(self, payload: SageDocumentPayload) -> SagePreparationResult:
        if payload.document_number in self.fail_first_for_doc:
            self.fail_first_for_doc.discard(payload.document_number)
            self.timed_out_but_created.add(payload.document_number)
            return SagePreparationResult(
                status="uncertain_needs_check",
                error_code="TIMEOUT",
                error_message="Simulated network timeout after clicking save draft",
                execution_log=[{"step": "save_draft", "status": "timeout"}],
            )
        ref = f"SDV-{len(self.created_refs) + 1:04d}"
        self.created_refs[payload.document_number] = ref
        return SagePreparationResult(
            status="prepared_draft",
            sage_doc_ref=ref,
            execution_log=[{"step": "save_draft", "status": "ok", "sage_doc_ref": ref}],
        )


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (200, 120), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path / "storage"))
    get_settings.cache_clear()
    yield tmp_path / "storage"
    get_settings.cache_clear()


def test_unverified_default_sage_ui_map_blocks_automation() -> None:
    connector = PlaywrightSageConnector(base_url="https://example.invalid", environment="test")
    status = connector.get_session_status()
    assert status.ui_map_verified is False
    assert status.is_authenticated is False

    bad_map = SageUiMap(
        verified=True,
        pages={
            "sorties_diverses": PageMap(
                locators={
                    "save_draft_button": LocatorSpec(
                        strategy="role", role="button", name="Brouillon", verified=False
                    )
                }
            )
        },
    )
    registry = LocatorRegistry(bad_map, require_verified=True)
    with pytest.raises(UnverifiedLocatorError):
        registry.get_spec("sorties_diverses", "save_draft_button")


def test_secret_sanitization_and_final_registration_hard_block() -> None:
    scrubbed = sanitize_log_data(
        {"username": "chef1", "password": "secret-value", "nested": {"cookie": "abc=123"}}
    )
    assert scrubbed["password"] == "[REDACTED]"
    assert scrubbed["nested"]["cookie"] == "[REDACTED]"

    sorties = SortiesDiversesPage(page=None, registry=LocatorRegistry(SageUiMap()), observer=None)  # type: ignore[arg-type]
    with pytest.raises(FinalRegistrationForbiddenError):
        sorties.trigger_final_registration()


def test_playwright_sandbox_discovery_and_draft_workflow(tmp_path: Path) -> None:
    html = """
    <!doctype html>
    <html lang="fr">
      <head><title>Sage X3 Sandbox</title></head>
      <body>
        <button id="nav-sd" type="button" onclick="document.getElementById('sd-view').style.display='block'">
          Sorties diverses
        </button>
        <div id="sd-view" style="display:none">
          <button id="btn-new" type="button" onclick="document.getElementById('form-area').style.display='block'">
            Nouveau Bon
          </button>
          <input aria-label="Rechercher référence" id="search-ref" />
          <div id="search-result"></div>
          <div id="form-area" style="display:none">
            <label for="ref-in">Référence Bon</label>
            <input id="ref-in" />
            <label for="sec-in">Section</label>
            <input id="sec-in" />
            <button type="button" onclick="addLineRow()">Ajouter ligne</button>
            <div id="lines"></div>
            <button type="button" onclick="saveDraft()">Enregistrer brouillon</button>
            <span data-testid="sage-doc-ref" id="doc-ref"></span>
          </div>
        </div>
        <script>
          window.__created = {};
          function addLineRow() {
            const d = document.createElement('div');
            d.innerHTML = '<input aria-label="Code article" /><input aria-label="Quantité" />';
            document.getElementById('lines').appendChild(d);
          }
          function saveDraft() {
            const ref = document.getElementById('ref-in').value;
            const sageRef = 'SDV-SANDBOX-001';
            window.__created[ref] = sageRef;
            document.getElementById('doc-ref').innerText = sageRef;
          }
          document.getElementById('search-ref').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
              const q = e.target.value;
              document.getElementById('search-result').innerText = window.__created[q] || '';
            }
          });
        </script>
      </body>
    </html>
    """
    html_file = tmp_path / "sage_sandbox.html"
    html_file.write_text(html, encoding="utf-8")

    ui_map = SageUiMap(
        verified=True,
        pending_live_discovery=False,
        pages={
            "dashboard": PageMap(
                locators={
                    "nav_sorties_diverses": LocatorSpec(
                        strategy="role", role="button", name="Sorties diverses", verified=True
                    )
                }
            ),
            "sorties_diverses": PageMap(
                locators={
                    "new_document_button": LocatorSpec(
                        strategy="role", role="button", name="Nouveau Bon", verified=True
                    ),
                    "reference_input": LocatorSpec(
                        strategy="label", value="Référence Bon", verified=True
                    ),
                    "section_input": LocatorSpec(
                        strategy="label", value="Section", verified=True
                    ),
                    "add_line_button": LocatorSpec(
                        strategy="role", role="button", name="Ajouter ligne", verified=True
                    ),
                    "line_article_input": LocatorSpec(
                        strategy="label", value="Code article", verified=True
                    ),
                    "line_quantity_input": LocatorSpec(
                        strategy="label", value="Quantité", verified=True
                    ),
                    "save_draft_button": LocatorSpec(
                        strategy="role", role="button", name="Enregistrer brouillon", verified=True
                    ),
                    "doc_ref_display": LocatorSpec(
                        strategy="test_id", value="sage-doc-ref", verified=True
                    ),
                    "search_reference_input": LocatorSpec(
                        strategy="label", value="Rechercher référence", verified=True
                    ),
                    "search_result_ref": LocatorSpec(
                        strategy="css", value="#search-result", verified=True
                    ),
                }
            ),
        },
    )
    registry = LocatorRegistry(ui_map, require_verified=True)
    browser = BrowserManager(headless=True)
    try:
        page = browser.start()
        page.goto(html_file.as_uri(), wait_until="domcontentloaded")
        report = inspect_page_structure(page)
        assert report.frame_count >= 1
        assert any(el.accessible_name == "Sorties diverses" for el in report.elements)

        payload = SageDocumentPayload(
            document_id=uuid.uuid4(),
            document_number="BON-2026-0099",
            idempotency_key="idem-99",
            section_code="ABAT",
            lines=[
                {
                    "line_index": 1,
                    "article_code": "ART-500",
                    "quantity": Decimal("12"),
                    "unit": "KG",
                }
            ],
        )
        res = execute_prepare_bon_workflow(
            page=page,
            registry=registry,
            payload=payload,
            artifacts_dir=str(tmp_path / "artifacts"),
        )
        assert res.status == "prepared_draft"
        assert res.sage_doc_ref == "SDV-SANDBOX-001"
    finally:
        browser.close()


def test_sage_api_retry_duplicate_prevention_and_14_agent_tools(
    client: TestClient,
    sample_users: dict[str, User],
    db_session: Session,
    isolated_storage: Path,
) -> None:
    sec = Section(code="ABAT", name="Abattage", sage_section_code="S-ABAT", is_active=True)
    art = Article(
        code="ART-500",
        normalized_code="ART500",
        designation="Barquette 500g",
        unit="KG",
        is_active=True,
    )
    db_session.add_all([sec, art])
    db_session.commit()

    worker = sample_users["worker"]
    manager = sample_users["manager"]
    worker_token = _login(client, "worker1", "WorkerPass123!")
    manager_token = _login(client, "chef1", "ManagerPass123!")

    stub = _StubSageConnector()
    client.app.dependency_overrides[get_ocr_engine_dep] = lambda: _FakeOcr()  # type: ignore[attr-defined]
    client.app.dependency_overrides[get_sage_connector_dep] = lambda: stub  # type: ignore[attr-defined]
    try:
        # Use Agent Tools 1-8 for catalogue, ingestion, validation, confirmation, and batching
        assert len(tools.get_article_catalogue(db_session)) == 1
        assert len(tools.search_article(db_session, query="Barquette")) == 1

        img_path = isolated_storage / "tmp_bon.png"
        img_path.parent.mkdir(parents=True, exist_ok=True)
        img_path.write_bytes(_png_bytes())

        doc_detail = tools.process_document_image(
            db_session,
            actor_user_id=worker.id,
            image_path=str(img_path),
            client_idempotency_key=uuid.uuid4(),
            ocr_engine=_FakeOcr(),
        )
        assert tools.check_duplicates(db_session, document_id=doc_detail.id) == []
        val_report = tools.validate_document(db_session, document_id=doc_detail.id)
        assert val_report.is_valid is True

        # Correction tool & confirm tool
        line_id = doc_detail.lines[0].id
        corrected = tools.correct_document_line(
            db_session,
            actor_user_id=worker.id,
            document_id=doc_detail.id,
            line_id=line_id,
            quantity=Decimal("15"),
            reason="Verified weight",
        )
        assert corrected.lines[0].quantity == Decimal("15.000")

        confirmed = tools.confirm_document(
            db_session, actor_user_id=worker.id, document_id=doc_detail.id
        )
        assert confirmed.status == "verified"

        batch = tools.create_batch(
            db_session, actor_user_id=worker.id, title="Sage Prep Test", target_count=30
        )
        batch_detail = tools.add_document_to_batch(
            db_session, actor_user_id=worker.id, batch_id=batch.id, document_id=doc_detail.id
        )
        assert batch_detail.counts.total == 1
        assert tools.get_batch_summary(db_session, batch_id=batch.id).counts.batched == 1

        # Submit & approve via API
        assert (
            client.post(
                f"/api/v1/batches/{batch.id}/submit",
                headers={"Authorization": f"Bearer {worker_token}"},
            ).status_code
            == 200
        )
        req_app = tools.request_manager_approval(
            db_session, actor_user_id=worker.id, batch_id=batch.id, note="Ready"
        )
        assert req_app["awaiting_manager"] == 1

        # Worker cannot prepare Sage document via tool
        with pytest.raises(PermissionError):
            tools.prepare_sage_document(
                db_session,
                actor_user_id=worker.id,
                document_id=doc_detail.id,
                connector=stub,
            )

        assert (
            client.post(
                f"/api/v1/batches/{batch.id}/approve",
                headers={"Authorization": f"Bearer {manager_token}"},
                json={"comment": "Approved"},
            ).status_code
            == 200
        )

        # Simulate timeout on first prepare -> document becomes failed
        stub.fail_first_for_doc.add(doc_detail.document_number)
        prep_resp = client.post(
            f"/api/v1/sage/batches/{batch.id}/prepare",
            headers={"Authorization": f"Bearer {manager_token}"},
        )
        assert prep_resp.status_code == 200, prep_resp.text
        assert prep_resp.json()["failed_count"] == 1
        assert prep_resp.json()["batch_status"] == "partial_failure"

        # Safe retry checks read-back FIRST -> finds document already created, avoids duplicate!
        retry_resp = client.post(
            f"/api/v1/sage/documents/{doc_detail.id}/retry",
            headers={"Authorization": f"Bearer {manager_token}"},
        )
        assert retry_resp.status_code == 200, retry_resp.text
        assert retry_resp.json()["status"] == "already_exists"
        assert retry_resp.json()["sage_doc_ref"] == "SDV-REC-0001"

        # Manager performs final Enregistrer manually and reconciles
        reg_resp = client.post(
            f"/api/v1/sage/documents/{doc_detail.id}/mark-registered",
            headers={"Authorization": f"Bearer {manager_token}"},
            json={"comment": "Finalized in Sage X3"},
        )
        assert reg_resp.status_code == 200, reg_resp.text
        assert reg_resp.json()["status"] == "registered_in_sage"

        reconcile = tools.reconcile_sage_movements(db_session, batch_id=batch.id)
        assert reconcile.registered_in_sage == 1
        assert reconcile.missing_sage_ref_doc_numbers == []
        assert tools.get_sage_session_status(connector=stub).is_authenticated is True

        # Verify MCP server exposes registered tools
        assert mcp_server.mcp.name == "chahia-stockflow"
    finally:
        client.app.dependency_overrides.pop(get_ocr_engine_dep, None)  # type: ignore[attr-defined]
        client.app.dependency_overrides.pop(get_sage_connector_dep, None)  # type: ignore[attr-defined]
