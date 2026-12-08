# DIZENA Backend — Deployment (Phase 8)

## Production environment

Copy `.env.example` to `.env` and set:

```
APP_ENV=production
DEBUG=false
SECRET_KEY=<long random string, 32+ chars>
DATABASE_URL=postgresql+asyncpg://USER:PASS@HOST:5432/dizena
CORS_ORIGINS=https://your-frontend-origin.example

AI_PROVIDER=openai
AI_API_KEY=...
AI_MODEL=gpt-4o-mini
AI_BASE_URL=https://api.openai.com/v1

# Optional research
RESEARCH_PROVIDER=
RESEARCH_API_KEY=

STORAGE_ROOT=/var/lib/dizena/storage
```

Never put `AI_API_KEY`, `SECRET_KEY`, or research keys in frontend JavaScript.

## Database migrations

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:DATABASE_URL = "postgresql+asyncpg://..."
alembic upgrade head
```

On first boot the app also calls `init_db()` for development SQLite; prefer Alembic in production.

## Start backend

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
```

Health: `GET /api/health`

## Frontend API configuration

1. Keep `DIZENA_Infinite_Atelier.html` as the UI (do not redesign).
2. Serve `dizena-api.js` alongside it.
3. Optionally add before the main script:

```html
<script src="dizena-api.js"></script>
<script>
  window.__DIZENA_API = new DizenaAPI('https://api.your-domain.example');
</script>
```

CORS must list the exact frontend origin with credentials enabled (already configured via `CORS_ORIGINS`).

## Exports

- `GET /api/projects/{id}/export/html` — standalone HTML
- `GET /api/projects/{id}/export/zip` — multi-file project package

Uses the **active** Design Studio version. Contains no API keys or prompts.

## Security checklist

| Area | Status |
|------|--------|
| Guest HTTP-only cookies | Yes |
| Project ownership checks | Yes |
| CORS allow-list | Yes |
| SSRF blocks private hosts | Yes |
| HTML upload never executed | Yes |
| Upload MIME + magic bytes | Yes |
| Asset path scoped to project | Yes |
| AI evidence validation | Yes |
| Rate limits (in-process) | Available for AI/upload/export |
| Secrets only in env | Yes |
| Production hides OpenAPI | Yes when `APP_ENV=production` |
| Error responses redact internals | Yes |

## Known limitations

- In-process rate limits are per worker (use a gateway for multi-node).
- Research and AI require external provider keys; unconfigured → clear errors, not fake data.
- Vision analysis of uploaded images is metadata-only unless a vision model is configured.
- Refinement proposals are process-local until applied (restart clears unapplied proposals).
- Browser undo/redo remains client-side; server versions are explicit save points.
- Frontend localStorage (`dizena:project:v1`, `dizena:studio:v1`) is still valid; migrate via `POST /api/projects/migrate`.
