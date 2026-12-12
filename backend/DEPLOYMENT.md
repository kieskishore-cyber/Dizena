# DIZENA — Production Deployment

DIZENA is deployed as a static frontend on Vercel and a FastAPI backend on Render. The Vercel rewrite in `frontend/vercel.json` routes `/api/*` requests to the Render API.

## 1. Render backend

Set the Render service root directory to `backend`.

**Build command**
```bash
pip install -r requirements.txt
```

**Start command**
```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1
```

Apply Alembic migrations before the first production start:
```bash
alembic upgrade head
```

Create a PostgreSQL database and configure these Render environment variables:

| Variable | Value |
|---|---|
| `APP_ENV` | `production` |
| `DEBUG` | `false` |
| `SECRET_KEY` | A unique random secret, at least 32 characters |
| `DATABASE_URL` | Render PostgreSQL URL using the `postgresql+asyncpg://` driver |
| `CORS_ORIGINS` | Exact frontend origin, e.g. `https://dizena-frontend.vercel.app` |
| `AI_PROVIDER` | `gemini` |
| `AI_API_KEY` | Google AI API key stored as a secret |
| `AI_MODEL` | A model ID enabled for the key/project |
| `STORAGE_ROOT` | Path on a Render persistent disk |

Optional AI settings:
```text
AI_TIMEOUT_SECONDS=90
AI_MAX_RETRIES=2
AI_TEMPERATURE=0.4
AI_MAX_TOKENS=4096
```

The Gemini adapter uses the official `google-genai` SDK. The dependency is kept below major version 3 to avoid the SDK's documented API-default and HTTP-client changes. `AI_BASE_URL` is used by OpenAI-compatible providers; Gemini uses Google's SDK endpoint.

Never put `AI_API_KEY`, `SECRET_KEY`, or research credentials in frontend JavaScript or GitHub.

## 2. Vercel frontend

Set the Vercel project root directory to `frontend`.

- Framework preset: Other
- Build command: none
- Output directory: `.`
- Install command: none

Keep `vercel.json` in the frontend root. It currently rewrites:
```text
/api/:path*  →  https://dizena.onrender.com/api/:path*
```

The frontend API adapter uses same-origin `/api` calls, HTTP-only guest-session cookies, and no browser-side AI secrets.

## 3. Production verification

After deploying both services:

1. Open `https://dizena.onrender.com/api/health` and confirm the API responds.
2. Open the Vercel frontend and create a small test project.
3. Confirm AI analysis runs and a project is created.
4. Complete the creation flow and confirm a saved design version is returned.
5. Save a Studio edit, apply/discard an AI refinement, restore a prior version, and export both HTML and ZIP.
6. Check Render logs for provider, database, migration, and storage errors.

A healthy `/api/health` response only confirms API/database health. It does not prove that the AI provider key or model is valid; verify by completing a real prompt analysis.

## 4. Database, storage, and security

- Use PostgreSQL for production; SQLite is the local development default.
- Mount a persistent Render disk for uploaded references and Studio assets and set `STORAGE_ROOT` to that mount.
- Keep guest cookies HTTP-only and secure in production.
- Keep the CORS allow-list restricted to the exact frontend origin.
- Keep OpenAPI/docs disabled in production as configured by the application.
- Current rate limiting is in-process. Keep one Uvicorn worker unless rate limiting and other in-memory state are moved to shared storage.
- Uploaded images are currently analysed by metadata unless a vision-capable provider is configured.
- Unapplied refinement proposals are process-local and can be lost on process restart; applied design versions are persisted in the database.
- Browser undo/redo remains local to the Studio; explicit saves and generated versions are stored on the server.

## 5. Local development

Copy `.env.example` to `.env`. For Gemini:
```text
AI_PROVIDER=gemini
AI_API_KEY=your-google-ai-key
AI_MODEL=your-enabled-model-id
```

For PostgreSQL, use a `postgresql+asyncpg://` URL. For local development, the default SQLite database is created automatically.
