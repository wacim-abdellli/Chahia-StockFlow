# Chahia StockFlow

Operational warehouse document-processing and Sage X3 preparation system for **Les Abattoirs Chahia**.

## Architecture

- `backend/` — FastAPI API, SQLAlchemy 2.0 + Alembic PostgreSQL schema, JWT/RBAC, audit logs, RapidFuzz article catalogue, OpenCV + PaddleOCR pipeline, 3-worker batch management, 14 typed agent tools & MCP server.
- `mobile/` — Flutter + Dart worker mobile app (camera/gallery capture, persistent offline queue with idempotency keys, RapidFuzz candidate verification, batch submission).
- `dashboard/` — React + TypeScript Manager Web Dashboard (KPIs, batch approvals, side-by-side Bon image review, Sage X3 preparation console, CSV batch report export, catalogue import).
- `sage_agent/` — Playwright Sage X3 discovery inspector, versioned semantic locator registry, Page Objects, safe retry recovery, and draft-only orchestrator (hard-blocked from final `Enregistrer`).
- `docs/` — ADRs, [Sage Discovery Checklist](docs/sage-discovery-checklist.md), and [Work-PC Runbook](docs/work-pc-runbook.md).

## Quick Verification

- **Backend & `sage_agent`**: `cd backend && .\.venv\Scripts\pytest.exe -v`
- **Manager Dashboard**: `cd dashboard && npm run build`
- **Flutter Mobile**: `cd mobile && flutter analyze && flutter test`

See [docs/work-pc-runbook.md](docs/work-pc-runbook.md) for running Docker Compose and Phase 9a live Sage X3 discovery on the authorized work PC.
