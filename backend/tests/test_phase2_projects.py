"""Phase 2: project CRUD, ownership isolation, localStorage migrate."""
from __future__ import annotations

import os

os.environ["SECRET_KEY"] = "test-secret-key-phase2-32chars!!"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["CORS_ORIGINS"] = "http://localhost:8000"

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.core.database import init_db
from app.main import create_app

get_settings.cache_clear()


@pytest.fixture
async def client():
    get_settings.cache_clear()
    # Re-import engine binding for memory DB — init via lifespan
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Trigger lifespan
        async with app.router.lifespan_context(app):
            yield ac


@pytest.mark.asyncio
async def test_health_reports_database(client: AsyncClient):
    r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["database"] in ("sqlite", "postgresql")
    assert r.json()["sessions"] == "guest_database"


@pytest.mark.asyncio
async def test_project_crud(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 0, "prompt": "A minimal portfolio for designers", "name": "Folio"},
    )
    assert r.status_code == 201, r.text
    project = r.json()
    pid = project["id"]
    assert project["name"] == "Folio"
    assert project["mode"] == 0
    assert project["status"] == "draft"
    assert project["prompt"].startswith("A minimal")

    r = await client.get(f"/api/projects/{pid}")
    assert r.status_code == 200
    assert r.json()["id"] == pid

    r = await client.patch(f"/api/projects/{pid}", json={"name": "Designer Folio", "status": "completed"})
    assert r.status_code == 200
    assert r.json()["name"] == "Designer Folio"
    assert r.json()["status"] == "completed"

    r = await client.get("/api/projects")
    assert r.status_code == 200
    assert r.json()["total"] >= 1

    r = await client.delete(f"/api/projects/{pid}")
    assert r.status_code == 204

    r = await client.get(f"/api/projects/{pid}")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_cross_session_forbidden(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 2, "prompt": "Analyse this dark dashboard for developers"},
    )
    assert r.status_code == 201
    pid = r.json()["id"]

    # New guest session
    r = await client.post("/api/session")
    assert r.status_code == 200
    assert r.json()["is_new"] is True

    r = await client.get(f"/api/projects/{pid}")
    assert r.status_code == 403
    assert "Not your project" in r.json()["detail"]

    r = await client.patch(f"/api/projects/{pid}", json={"name": "Hijack"})
    assert r.status_code == 403

    r = await client.delete(f"/api/projects/{pid}")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_migrate_localstorage(client: AsyncClient):
    local_project = {
        "prompt": "Landing page to sell online courses",
        "mode": 0,
        "status": "completed",
        "answers": {"goal": "Buy"},
        "analysis": [
            {"k": "purpose", "l": "Purpose", "st": "Confirmed", "ev": "Landing page", "q": "", "o": []}
        ],
        "questions": [],
        "versions": [
            {
                "label": "Generated · Lumen",
                "direction": {"name": "Lumen Minimal"},
                "doc": {
                    "v": 1,
                    "name": "Course studio",
                    "bg": "#08090D",
                    "pal": ["#08090D", "#F0EEE8", "#5147FF", "#B76BFF"],
                    "groups": [
                        {
                            "id": "g1",
                            "name": "Hero",
                            "kids": [
                                {
                                    "id": "e1",
                                    "r": "hh",
                                    "type": "text",
                                    "name": "Hero heading",
                                    "text": "Courses",
                                    "href": "",
                                    "src": "",
                                    "sz": {"desktop": 64, "tablet": 48, "mobile": 34},
                                    "st": {"f": "Syne", "w": 800, "c": "#F0EEE8"},
                                    "g": {
                                        "desktop": {"x": 48, "y": 160, "w": 620, "h": 200},
                                        "tablet": {"x": 32, "y": 130, "w": 704, "h": 150},
                                        "mobile": {"x": 20, "y": 110, "w": 350, "h": 130},
                                    },
                                }
                            ],
                        }
                    ],
                },
            }
        ],
        "vi": 0,
    }
    local_studio = {
        "D": {
            "v": 1,
            "name": "Studio edit",
            "bg": "#111",
            "pal": ["#111", "#eee", "#f00", "#0f0"],
            "groups": [],
        },
        "dv": "desktop",
    }

    r = await client.post(
        "/api/projects/migrate",
        json={"local_project": local_project, "local_studio": local_studio},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["versions_imported"] >= 1
    assert "Keep dizena:project:v1" in data["message"]
    project = data["project"]
    assert project["prompt"].startswith("Landing page")
    assert project["mode"] == 0
    assert project["answers"].get("goal") == "Buy"

    # Still listable by same session
    r = await client.get("/api/projects")
    assert any(p["id"] == project["id"] for p in r.json()["projects"])


@pytest.mark.asyncio
async def test_validation_mode_range(client: AsyncClient):
    r = await client.post("/api/projects", json={"mode": 9, "prompt": "x"})
    assert r.status_code == 422
