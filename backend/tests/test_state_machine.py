"""Tests for document workflow state machine and role authorization guards."""

import pytest

from app.domain.state_machine import (
    DocumentStatus,
    InvalidStateTransitionError,
    RoleName,
    UnauthorizedTransitionError,
    validate_document_transition,
)


def test_happy_path_document_lifecycle() -> None:
    validate_document_transition(DocumentStatus.DRAFT, DocumentStatus.PROCESSING)
    validate_document_transition(DocumentStatus.PROCESSING, DocumentStatus.NEEDS_CORRECTION)
    validate_document_transition(DocumentStatus.NEEDS_CORRECTION, DocumentStatus.VERIFIED)
    validate_document_transition(DocumentStatus.VERIFIED, DocumentStatus.BATCHED)
    validate_document_transition(DocumentStatus.BATCHED, DocumentStatus.AWAITING_MANAGER)
    validate_document_transition(
        DocumentStatus.AWAITING_MANAGER,
        DocumentStatus.PREPARING_IN_SAGE,
        actor_role=RoleName.MANAGER,
    )
    validate_document_transition(
        DocumentStatus.PREPARING_IN_SAGE, DocumentStatus.PREPARED_IN_SAGE
    )
    validate_document_transition(
        DocumentStatus.PREPARED_IN_SAGE,
        DocumentStatus.REGISTERED_IN_SAGE,
        actor_role=RoleName.MANAGER,
    )


def test_invalid_transitions_raise() -> None:
    with pytest.raises(InvalidStateTransitionError):
        validate_document_transition(DocumentStatus.DRAFT, DocumentStatus.REGISTERED_IN_SAGE)

    with pytest.raises(InvalidStateTransitionError):
        validate_document_transition(DocumentStatus.VERIFIED, DocumentStatus.PREPARED_IN_SAGE)

    with pytest.raises(InvalidStateTransitionError):
        validate_document_transition(DocumentStatus.REGISTERED_IN_SAGE, DocumentStatus.DRAFT)


def test_worker_cannot_trigger_manager_only_transitions() -> None:
    with pytest.raises(UnauthorizedTransitionError):
        validate_document_transition(
            DocumentStatus.AWAITING_MANAGER,
            DocumentStatus.PREPARING_IN_SAGE,
            actor_role=RoleName.WORKER,
        )

    with pytest.raises(UnauthorizedTransitionError):
        validate_document_transition(
            DocumentStatus.PREPARED_IN_SAGE,
            DocumentStatus.REGISTERED_IN_SAGE,
            actor_role=RoleName.WORKER,
        )
