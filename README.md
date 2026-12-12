# DIZENA — Infinite Atelier

DIZENA turns a written brief into an analysed project, an AI-selected design direction, a responsive editable website document, and exportable HTML/ZIP files. The original editorial interface is preserved.

## Repository layout

| Path | Responsibility |
|---|---|
| `frontend/index.html` | Vercel entry point and DIZENA interface |
| `frontend/DIZENA_Infinite_Atelier.html` | Standalone copy of the same interface |
| `frontend/dizena-api.js` | Browser-to-backend API adapter |
| `frontend/vercel.json` | Vercel rewrite for the Render API |
| `backend/` | FastAPI API, AI providers, project persistence, references, versions, refinement, and exports |

## Four creation modes

1. **Prompt to Design** — analyse a prompt and generate a responsive design.
2. **Prompt + Design Sample** — include sample, URL, HTML, and image references.
3. **Prompt Analysis** — analyse the brief, answer clarification questions, and create a professional brief before design generation.
4. **Complete AI Creation** — combine analysis, clarification, available research, references, concepts, generation, and validation.

The backend uses Gemini, OpenAI-compatible providers, or Ollama. Gemini is wired through the official `google-genai` SDK. The API key stays on the backend; it must never be placed in frontend JavaScript.

## Run locally (PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Set `AI_PROVIDER=gemini`, `AI_API_KEY`, and a model available to your Google AI project in `backend/.env`. Then run:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open the UI at http://127.0.0.1:8000/ . SQLite is the local development default; use PostgreSQL for production.

## Tests

```powershell
cd backend
python -m pytest -q
```

GitHub Actions runs the backend test suite and checks inline frontend JavaScript syntax on pushes and pull requests.

## Deployment

- Vercel project root: `frontend`; the project uses `frontend/vercel.json` to forward `/api/*` to the Render backend.
- Render service root: `backend`; configure the environment variables in `backend/DEPLOYMENT.md`.
- Production needs a persistent PostgreSQL database and persistent asset storage.
- Add Gemini credentials as Render environment secrets only. Do not commit `.env` files or keys.

See [backend/DEPLOYMENT.md](backend/DEPLOYMENT.md) for deployment settings and production checks.
