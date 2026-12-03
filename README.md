# Chahia StockFlow

Operational warehouse document-processing and Sage X3 preparation system for **Les Abattoirs Chahia**.

## Architecture

- `backend/` — FastAPI API, SQLAlchemy 2.0 + Alembic PostgreSQL schema, JWT/RBAC, audit logs, catalogue, OCR & batch services.
- `mobile/` — Flutter worker app (camera capture, offline queue, OCR verification). *(Planned Phase 3)*
- `dashboard/` — React + TypeScript Manager Web Dashboard. *(Planned Phase 7)*
- `sage_agent/` — Playwright Sage X3 discovery, page objects, and controlled draft-preparation orchestrator. *(Planned Phase 9–11)*
- `docs/` — Architecture Decision Records (ADRs) and Sage discovery documentation.

## Phase 1 Quickstart (Local Python 3.12)

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
```
