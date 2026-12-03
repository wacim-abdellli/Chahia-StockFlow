"""Validation guards before automating any Sage X3 form entry."""

from sage_agent.adapter import SageDocumentPayload


def validate_document_for_sage(payload: SageDocumentPayload) -> None:
    """Deterministically ensure a Bon has all verified fields before opening Sage."""
    if not payload.document_number.strip():
        raise ValueError("Missing StockFlow document_number")
    if not payload.idempotency_key.strip():
        raise ValueError("Missing idempotency_key")
    if not payload.lines:
        raise ValueError("Cannot prepare an empty Bon in Sage")
    seen_indices: set[int] = set()
    for line in payload.lines:
        if line.line_index in seen_indices:
            raise ValueError(f"Duplicate line_index {line.line_index} in Bon {payload.document_number}")
        seen_indices.add(line.line_index)
        if not line.article_code.strip():
            raise ValueError(f"Line {line.line_index} missing verified article_code")
        if line.quantity <= 0:
            raise ValueError(f"Line {line.line_index} must have positive quantity")
