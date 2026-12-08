# DIZENA Backend — Phase 2

PostgreSQL-ready models, guest sessions in the database, project CRUD, and safe import of browser `localStorage` projects. The DIZENA HTML UI is **not** modified.

## Stack

- FastAPI + Uvicorn
- SQLAlchemy 2 (async)
- Alembic migrations
- Pydantic v2
- PostgreSQL (`JSONB`) or SQLite for local/dev
- Pytest

## Models

| Table | Purpose |
|-------|---------|
| `guest_sessions` | Anonymous owners (`user_id` nullable for future accounts) |
| `projects` | UUID, session owner, mode, prompt, status, active version, timestamps |
| `prompt_analyses` | Facets / questions JSON |
| `references` | URL / HTML / image / sample metadata |
| `design_concepts` | Direction catalogue rows |
| `design_versions` | Studio design documents (JSON/JSONB) |
| `generation_jobs` | Async generation job state |
| `journey_steps` | Processing journey stages |

## Endpoints

| Method | Path | Notes |
|--------|------|-------|
| GET | `/api/health` | DB backend name |
| GET/POST | `/api/session` | Guest cookie |
| POST | `/api/projects` | Create |
| GET | `/api/projects` | List **owned** only |
| GET/PATCH/DELETE | `/api/projects/{id}` | Ownership enforced |
| POST | `/api/projects/migrate` | Import `dizena:project:v1` (+ optional studio) |

## localStorage migration

Frontend keys (unchanged):

- `dizena:project:v1` — creation project `P`
- `dizena:studio:v1` — `{ D, dv }` Studio document

`POST /api/projects/migrate` body:

```json
{
  "local_project": { "...P from localStorage..." },
  "local_studio": { "D": { "...design document..." }, "dv": "desktop" }
}
```

Server **never** deletes browser data. Response message instructs the client to keep keys until it confirms success.

## Windows PowerShell

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env

# Optional PostgreSQL:
# $env:DATABASE_URL = "postgresql+asyncpg://dizena:dizena@localhost:5432/dizena"

# Create tables (dev) — app also calls init_db on startup
# Alembic:
alembic upgrade head

uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
pytest -q
```

Swagger: http://127.0.0.1:8000/docs

## Ownership

Every project is scoped to `guest_sessions.id` from the HTTP-only cookie. Another session receives **403 Not your project**.

## Phase boundary

Phase 2 does **not** run AI generation, reference fetch, Studio live edit APIs, or export packaging. Those follow in later phases.


## Phase 3 — AI provider infrastructure

Environment (server only):

```
AI_PROVIDER=openai   # or ollama
AI_API_KEY=...
AI_MODEL=...
AI_BASE_URL=...      # optional
```

Endpoints:

- `POST /api/projects/{id}/generations` — start job (202)
- `GET /api/jobs/{job_id}` — poll job + journey steps
- `GET /api/projects/{id}/generations` — list jobs

When unconfigured, jobs **fail with a clear configuration error** — no invented AI content.


## Phase 8 — Export & production

- `GET /api/projects/{id}/export/html`
- `GET /api/projects/{id}/export/zip`
- See `DEPLOYMENT.md` for production setup.
- Frontend helper: `frontend/dizena-api.js`
