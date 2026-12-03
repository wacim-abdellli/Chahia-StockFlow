"""Explicit document and batch workflow state machines."""

from enum import StrEnum


class RoleName(StrEnum):
    """Authorized system roles."""

    WORKER = "worker"
    MANAGER = "manager"
    ADMIN = "admin"


class DocumentStatus(StrEnum):
    """Lifecycle states for a single Bon de sortie."""

    DRAFT = "draft"
    PROCESSING = "processing"
    NEEDS_CORRECTION = "needs_correction"
    VERIFIED = "verified"
    BATCHED = "batched"
    AWAITING_MANAGER = "awaiting_manager"
    PREPARING_IN_SAGE = "preparing_in_sage"
    PREPARED_IN_SAGE = "prepared_in_sage"
    REGISTERED_IN_SAGE = "registered_in_sage"
    REJECTED = "rejected"
    FAILED = "failed"


class BatchStatus(StrEnum):
    """Lifecycle states for a batch of Bons (typically 30-50 documents)."""

    OPEN = "open"
    IN_REVIEW = "in_review"
    APPROVED_FOR_SAGE = "approved_for_sage"
    PREPARING = "preparing"
    PREPARED = "prepared"
    COMPLETED = "completed"
    PARTIAL_FAILURE = "partial_failure"


ALLOWED_DOCUMENT_TRANSITIONS: dict[DocumentStatus, frozenset[DocumentStatus]] = {
    DocumentStatus.DRAFT: frozenset(
        {DocumentStatus.PROCESSING, DocumentStatus.VERIFIED, DocumentStatus.FAILED, DocumentStatus.NEEDS_CORRECTION}
    ),
    DocumentStatus.PROCESSING: frozenset(
        {DocumentStatus.NEEDS_CORRECTION, DocumentStatus.VERIFIED, DocumentStatus.FAILED}
    ),
    DocumentStatus.NEEDS_CORRECTION: frozenset(
        {DocumentStatus.PROCESSING, DocumentStatus.VERIFIED, DocumentStatus.REJECTED}
    ),
    DocumentStatus.VERIFIED: frozenset(
        {DocumentStatus.BATCHED, DocumentStatus.NEEDS_CORRECTION}
    ),
    DocumentStatus.BATCHED: frozenset(
        {DocumentStatus.AWAITING_MANAGER, DocumentStatus.VERIFIED}
    ),
    DocumentStatus.AWAITING_MANAGER: frozenset(
        {
            DocumentStatus.PREPARING_IN_SAGE,
            DocumentStatus.NEEDS_CORRECTION,
            DocumentStatus.REJECTED,
        }
    ),
    DocumentStatus.PREPARING_IN_SAGE: frozenset(
        {DocumentStatus.PREPARED_IN_SAGE, DocumentStatus.FAILED}
    ),
    DocumentStatus.PREPARED_IN_SAGE: frozenset(
        {DocumentStatus.REGISTERED_IN_SAGE, DocumentStatus.FAILED}
    ),
    DocumentStatus.FAILED: frozenset(
        {
            DocumentStatus.PROCESSING,
            DocumentStatus.NEEDS_CORRECTION,
            DocumentStatus.VERIFIED,
            DocumentStatus.PREPARING_IN_SAGE,
            DocumentStatus.REJECTED,
        }
    ),
    DocumentStatus.REJECTED: frozenset(),
    DocumentStatus.REGISTERED_IN_SAGE: frozenset(),
}

MANAGER_ONLY_TARGET_STATES: frozenset[DocumentStatus] = frozenset(
    {
        DocumentStatus.PREPARING_IN_SAGE,
        DocumentStatus.REGISTERED_IN_SAGE,
        DocumentStatus.REJECTED,
    }
)


class InvalidStateTransitionError(ValueError):
    """Raised when an operation attempts a disallowed workflow state transition."""


class UnauthorizedTransitionError(PermissionError):
    """Raised when a caller role lacks permission for a target workflow state."""


def validate_document_transition(
    current: DocumentStatus,
    target: DocumentStatus,
    *,
    actor_role: RoleName | None = None,
) -> None:
    """Validate that moving from `current` to `target` obeys workflow and role rules."""
    if actor_role is not None and target in MANAGER_ONLY_TARGET_STATES:
        if actor_role not in {RoleName.MANAGER, RoleName.ADMIN}:
            raise UnauthorizedTransitionError(
                f"Role '{actor_role}' is not authorized to transition document to '{target}'"
            )
    if current == target:
        return
    allowed = ALLOWED_DOCUMENT_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Cannot transition document from '{current}' to '{target}'"
        )
