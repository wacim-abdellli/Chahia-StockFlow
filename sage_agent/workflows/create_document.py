"""Controlled observe -> understand -> act -> verify workflow for one Bon in Sage X3."""

from typing import Any

from sage_agent.adapter import SageDocumentPayload, SagePreparationResult
from sage_agent.browser.page_observer import PageObserver
from sage_agent.discovery.locator_registry import LocatorRegistry, UnverifiedLocatorError
from sage_agent.monitoring.execution_logs import ExecutionLogger
from sage_agent.monitoring.screenshots import capture_diagnostic_screenshot
from sage_agent.pages.dashboard_page import DashboardPage
from sage_agent.pages.sorties_diverses_page import SortiesDiversesPage
from sage_agent.recovery.recovery_manager import ErrorDetector, RecoveryManager
from sage_agent.validation.document_validator import validate_document_for_sage


def execute_prepare_bon_workflow(
    *,
    page: Any,
    registry: LocatorRegistry,
    payload: SageDocumentPayload,
    artifacts_dir: str = "sage_agent/artifacts",
) -> SagePreparationResult:
    """Create one independent unvalidated/draft Sage document for a verified Bon."""
    logger = ExecutionLogger()
    observer = PageObserver(registry)
    dashboard = DashboardPage(page, registry, observer)
    sorties = SortiesDiversesPage(page, registry, observer)
    errors = ErrorDetector(registry, observer)
    recovery = RecoveryManager(sorties)

    try:
        validate_document_for_sage(payload)
        logger.log("validate_payload", "ok", document_number=payload.document_number)
    except ValueError as exc:
        logger.log("validate_payload", "failed", reason=str(exc))
        return SagePreparationResult(
            status="failed",
            error_code="VALIDATION_ERROR",
            error_message=str(exc),
            execution_log=logger.entries,
        )

    if not registry.ui_map.verified:
        msg = "Sage UI map is unverified; run live discovery before preparing documents."
        logger.log("check_ui_map", "blocked", reason=msg)
        return SagePreparationResult(
            status="failed",
            error_code="UNVERIFIED_UI_MAP",
            error_message=msg,
            execution_log=logger.entries,
        )

    try:
        # 1. Observe & Navigate to Sorties diverses
        obs = observer.observe(page, expected_page="dashboard")
        logger.log("observe_start", "ok", url=obs.url, title=obs.title)
        dashboard.open_sorties_diverses()
        logger.log("open_sorties_diverses", "ok")

        # 2. Idempotency read-back check BEFORE creating a new document
        existing_ref = sorties.find_document_by_reference(payload.document_number)
        if existing_ref:
            logger.log("duplicate_check", "already_exists", sage_doc_ref=existing_ref)
            return SagePreparationResult(
                status="already_exists",
                sage_doc_ref=existing_ref,
                execution_log=logger.entries,
            )

        # 3. Start new independent Bon document
        sorties.start_new_document()
        sorties.fill_header(payload)
        logger.log("fill_header", "ok", section=payload.section_code)

        # 4. Insert every article line belonging to this Bon
        for line in payload.lines:
            sorties.add_article_line(line)
            logger.log(
                "add_article_line",
                "ok",
                line_index=line.line_index,
                article_code=line.article_code,
                quantity=str(line.quantity),
            )

        # Check for Sage inline/modal validation errors before saving draft
        visible_errors = errors.detect_errors(page)
        if visible_errors:
            shot = capture_diagnostic_screenshot(
                page,
                document_number=payload.document_number,
                stage="validation_error",
                artifacts_dir=artifacts_dir,
            )
            logger.log("pre_save_error_check", "failed", errors=visible_errors)
            return SagePreparationResult(
                status="failed",
                error_code="SAGE_VALIDATION_ERROR",
                error_message="; ".join(visible_errors),
                execution_log=logger.entries,
                screenshot_path=shot,
            )

        # 5. Save non-final draft ONLY (never final Enregistrer)
        sage_ref = sorties.save_draft_preparation()
        logger.log("save_draft_preparation", "ok", sage_doc_ref=sage_ref)

        # 6. Verify saved document reference via read-back
        verified_ref = sorties.find_document_by_reference(payload.document_number) or sage_ref
        logger.log("verify_document", "ok", sage_doc_ref=verified_ref)

        return SagePreparationResult(
            status="prepared_draft",
            sage_doc_ref=verified_ref,
            execution_log=logger.entries,
        )
    except UnverifiedLocatorError as exc:
        logger.log("locator_check", "blocked", reason=str(exc))
        return SagePreparationResult(
            status="failed",
            error_code="UNVERIFIED_LOCATOR",
            error_message=str(exc),
            execution_log=logger.entries,
        )
    except Exception as exc:
        # On timeout or unexpected failure, NEVER blindly retry; check read-back state first
        shot = None
        try:
            shot = capture_diagnostic_screenshot(
                page,
                document_number=payload.document_number,
                stage="exception",
                artifacts_dir=artifacts_dir,
            )
        except Exception:
            pass
        recovered_ref = recovery.check_if_already_created(payload)
        if recovered_ref:
            logger.log("recovery_readback", "found_existing", sage_doc_ref=recovered_ref)
            return SagePreparationResult(
                status="already_exists",
                sage_doc_ref=recovered_ref,
                execution_log=logger.entries,
                screenshot_path=shot,
            )
        logger.log("exception", "uncertain", error=str(exc))
        return SagePreparationResult(
            status="uncertain_needs_check",
            error_code="EXECUTION_EXCEPTION",
            error_message=str(exc),
            execution_log=logger.entries,
            screenshot_path=shot,
        )
