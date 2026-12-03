# ADR 001: Initial System Architecture (Phase 1)

- **Status**: Accepted (Phase 0 Blueprint)
- **Date**: 2026-12-03

## Context
Les Abattoirs Chahia processes 30–50 paper *Bons de sortie* per batch across three warehouse workers and one warehouse manager (Chef), who currently enters each Bon manually into Sage X3 (`Sorties diverses`).

## Decisions
1. **Python 3.12 Backend Runtime**: Host default Python is `3.14.3`, which lacks prebuilt wheels for several vision/OCR packages. All backend virtualenvs and Dockerfiles pin Python `3.12`.
2. **Database & State Integrity**: Normalized 15-table PostgreSQL schema with SQLAlchemy 2.0 + Alembic migrations. Document lifecycle uses an explicit guarded state machine (`app/domain/state_machine.py`) with optimistic locking (`version`) and append-only `audit_logs` + `correction_history`.
3. **1 Bon = 1 Independent Sage Document**: Enforced via `documents` (with unique `client_idempotency_key` and unique non-null `sage_doc_ref`), `document_lines`, and unique active `batch_documents(document_id)` constraint.
4. **Sage Isolation**: All Sage interactions are routed through a `SageConnector` adapter interface (`sage_agent`). The automation layer strictly stops prior to final stock registration (`Enregistrer`), leaving final approval to the manager.
5. **Local-First OCR**: OpenCV + PaddleOCR + RapidFuzz run locally to protect confidential company data and avoid external LLM guesswork.
