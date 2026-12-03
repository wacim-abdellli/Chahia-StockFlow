"""Tests for database uniqueness and duplicate-prevention invariants."""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.batches import Batch, BatchDocument
from app.models.documents import Document, DocumentLine


def test_duplicate_idempotency_key_rejected(
    db_session: Session, sample_users: dict[str, User]
) -> None:
    shared_key = uuid.uuid4()
    doc1 = Document(
        document_number="BON-2026-0001",
        client_idempotency_key=shared_key,
        image_sha256="a" * 64,
        submitted_by=sample_users["worker"].id,
    )
    doc2 = Document(
        document_number="BON-2026-0002",
        client_idempotency_key=shared_key,
        image_sha256="b" * 64,
        submitted_by=sample_users["worker"].id,
    )
    db_session.add(doc1)
    db_session.commit()

    db_session.add(doc2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_bon_cannot_belong_to_two_batches(
    db_session: Session, sample_users: dict[str, User]
) -> None:
    worker = sample_users["worker"]
    doc = Document(
        document_number="BON-2026-0003",
        client_idempotency_key=uuid.uuid4(),
        image_sha256="c" * 64,
        submitted_by=worker.id,
    )
    batch1 = Batch(batch_code="BATCH-001", title="Morning Batch", created_by=worker.id)
    batch2 = Batch(batch_code="BATCH-002", title="Afternoon Batch", created_by=worker.id)
    db_session.add_all([doc, batch1, batch2])
    db_session.flush()

    db_session.add(
        BatchDocument(batch_id=batch1.id, document_id=doc.id, sequence_no=1, added_by=worker.id)
    )
    db_session.commit()

    db_session.add(
        BatchDocument(batch_id=batch2.id, document_id=doc.id, sequence_no=1, added_by=worker.id)
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_multiple_null_sage_refs_allowed_but_duplicate_ref_rejected(
    db_session: Session, sample_users: dict[str, User]
) -> None:
    worker = sample_users["worker"]
    d1 = Document(
        document_number="BON-2026-0010",
        client_idempotency_key=uuid.uuid4(),
        image_sha256="d" * 64,
        submitted_by=worker.id,
        sage_doc_ref=None,
    )
    d2 = Document(
        document_number="BON-2026-0011",
        client_idempotency_key=uuid.uuid4(),
        image_sha256="e" * 64,
        submitted_by=worker.id,
        sage_doc_ref=None,
    )
    db_session.add_all([d1, d2])
    db_session.commit()

    d1.sage_doc_ref = "SDV-000123"
    db_session.commit()

    d2.sage_doc_ref = "SDV-000123"
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_document_lines_unique_line_index(
    db_session: Session, sample_users: dict[str, User]
) -> None:
    worker = sample_users["worker"]
    doc = Document(
        document_number="BON-2026-0012",
        client_idempotency_key=uuid.uuid4(),
        image_sha256="f" * 64,
        submitted_by=worker.id,
    )
    db_session.add(doc)
    db_session.flush()

    db_session.add(
        DocumentLine(
            document_id=doc.id,
            line_index=1,
            entered_article_code="ART-001",
            quantity=Decimal("10.000"),
            unit="KG",
        )
    )
    db_session.commit()

    db_session.add(
        DocumentLine(
            document_id=doc.id,
            line_index=1,
            entered_article_code="ART-002",
            quantity=Decimal("5.000"),
            unit="KG",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
