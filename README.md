# DIZENA — Infinite Atelier (Backend + Frontend)

This repository turns the existing **DIZENA_Infinite_Atelier.html** UI into a persistent, AI-capable product **without redesigning the frontend**.

## Contents

| Path | Role |
|------|------|
| `frontend/DIZENA_Infinite_Atelier.html` | Original UI (source of truth for UX) |
| `frontend/dizena-api.js` | Thin `fetch` adapter for `/api/*` |
| `backend/` | FastAPI app, models, generation worker, exports |

## Run (PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- UI: http://127.0.0.1:8000/
- Swagger: http://127.0.0.1:8000/docs

Default database is SQLite (`dizena.db`). Set `DATABASE_URL` for PostgreSQL.

Optional AI: set `AI_PROVIDER` to `openai` or `ollama` and related keys in `.env`. With `AI_PROVIDER=none`, analysis uses keyword rules and concepts use the catalogue — design documents are still real and Studio-compatible.

## Tests

```powershell
cd backend
pytest -q
```

## Integration notes

Wire `dizena-api.js` into the existing handlers (Analyse, Generate, Studio save, Export). Guest session cookies scope all data. Use `POST /api/projects/migrate` to import `dizena:project:v1` / `dizena:studio:v1` from localStorage once.

See `backend/README.md` for the full API map, four-mode journey stages, and security limits.
