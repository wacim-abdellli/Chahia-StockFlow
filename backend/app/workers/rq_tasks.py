"""Redis + RQ background worker helpers for asynchronous OCR and Sage preparation."""

from uuid import UUID

from redis import Redis
from rq import Queue

from app.core.config import get_settings

_redis_conn: Redis | None = None


def get_redis_connection() -> Redis:
    """Return shared pooled Redis connection."""
    global _redis_conn
    if _redis_conn is None:
        settings = get_settings()
        _redis_conn = Redis.from_url(settings.redis_url)
    return _redis_conn


def get_rq_queue(name: str = "stockflow") -> Queue:
    """Return an RQ Queue connected to the configured Redis instance."""
    return Queue(name=name, connection=get_redis_connection())


def enqueue_ocr_reprocess(document_id: UUID) -> str:
    """Enqueue asynchronous OCR reprocessing for a stored document."""
    queue = get_rq_queue("ocr")
    job = queue.enqueue("app.workers.rq_tasks.run_ocr_job", str(document_id), job_timeout=300)
    return job.id


def run_ocr_job(document_id: str) -> str:
    """RQ worker entrypoint to execute preprocessing + OCR for a stored document."""
    from app.db.session import SessionLocal  # noqa: PLC0415
    from app.domain.state_machine import DocumentStatus, validate_document_transition  # noqa: PLC0415
    from app.ocr.engine import get_ocr_engine  # noqa: PLC0415
    from app.services.documents import (  # noqa: PLC0415
        _run_preprocessing_and_ocr,
        get_document_with_relations,
    )
    from app.services.storage import read_attachment_bytes  # noqa: PLC0415

    doc_uuid = UUID(document_id)
    with SessionLocal() as db:
        doc = get_document_with_relations(db, doc_uuid)
        if doc is None:
            raise LookupError(f"Document {document_id} not found")
        orig = next((att for att in doc.attachments if att.kind == "original"), None)
        if orig is None:
            raise FileNotFoundError(f"Original attachment missing for {document_id}")

        for line in list(doc.lines):
            db.delete(line)
        db.flush()

        if doc.status != DocumentStatus.PROCESSING.value:
            validate_document_transition(DocumentStatus(doc.status), DocumentStatus.PROCESSING)
            doc.status = DocumentStatus.PROCESSING.value

        raw_bytes = read_attachment_bytes(orig.storage_path)
        _run_preprocessing_and_ocr(
            db,
            doc=doc,
            raw_bytes=raw_bytes,
            ocr_engine=get_ocr_engine(),
        )
        doc.version += 1
        db.commit()
        return doc.status
