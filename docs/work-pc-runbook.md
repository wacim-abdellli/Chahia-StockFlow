# Chahia StockFlow — Work PC Runbook (Sage X3 Discovery & Operations)

Use this guide when sitting at the **work PC** that has authorized network access to Sage X3.

---

## 1. Start the Local Stack (Docker Compose)

1. Copy `.env.example` to `.env` and set strong random values for `JWT_SECRET_KEY` and `POSTGRES_PASSWORD`.
2. Start Docker Desktop, then run from the repository root:

```powershell
docker compose up -d --build
```

3. Run database migrations and seed roles + initial admin user:

```powershell
docker compose exec api alembic upgrade head
$env:SEED_ADMIN_PASSWORD = "ChooseAStrongPasswordHere!"
docker compose exec -e SEED_ADMIN_PASSWORD api python -m app.scripts.seed
```

4. Access:
   - **Manager Web Dashboard**: `http://localhost:5173`
   - **FastAPI OpenAPI Docs**: `http://localhost:8000/docs`

---

## 2. Live Sage X3 `Sorties diverses` Discovery (Phase 9a — Read-Only)

Run from the repository root using the Python 3.12 virtualenv (`backend\.venv`):

```powershell
$env:PYTHONPATH = "."
.\backend\.venv\Scripts\python.exe -m sage_agent.discovery.cli --url "https://YOUR-SAGE-X3-URL"
```

What happens:
1. A Chromium browser window opens cleanly.
2. Sign in with your authorized Sage account and navigate to **Sorties diverses** (do **not** validate or post any real stock movement).
3. Press `ENTER` in the terminal.
4. Inspect the generated sanitized outputs in `sage_agent/artifacts/` (gitignored):
   - `discovery_report.json` — all visible ARIA roles, labels, placeholders, and iframes.
   - `sage_ui_map.candidate.json` — unverified candidate locators.
5. Complete the checklist in `docs/sage-discovery-checklist.md`, verify exactly which button creates an **unregistered draft** vs final **`Enregistrer`**, and copy only tested locators into `sage_agent/knowledge/sage_ui_map.json` with `"verified": true`.

---

## 3. Enable Live Handwritten/Printed OCR (PaddleOCR)

On the server/workstation running the API & RQ worker:

```powershell
cd backend
.\.venv\Scripts\pip.exe install -r requirements-ocr.txt
```

---

## 4. Mobile App Configuration (3 Warehouse Workers)

Build or run the Flutter app pointing at your warehouse server LAN IP:

```powershell
cd mobile
flutter run --dart-define=STOCKFLOW_API_URL=http://YOUR_SERVER_IP:8000
```
