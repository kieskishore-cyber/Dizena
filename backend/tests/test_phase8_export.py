"""Phase 8: export HTML/ZIP and security of exported content."""
from __future__ import annotations

import io
import json
import os
import zipfile

os.environ["SECRET_KEY"] = "test-secret-key-phase8-32chars!!"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["CORS_ORIGINS"] = "http://localhost:8000"
os.environ["AI_PROVIDER"] = ""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.main import create_app
from app.services.export_service import build_site, build_zip_bytes
from app.services.website_generator import build_design_document
from app.ai.factory import set_provider_override

get_settings.cache_clear()


@pytest.fixture
async def client():
    get_settings.cache_clear()
    set_provider_override(None)
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        async with app.router.lifespan_context(app):
            yield ac


def test_build_site_structure():
    doc = build_design_document(
        {
            "name": "Lumen",
            "layout_key": "clean",
            "palette": ["#08090D", "#F0EEE8", "#5147FF", "#B76BFF"],
            "head": "Hello courses",
            "secs": ["A", "B", "C"],
            "cta": "Go",
        },
        prompt="Courses for students",
    ).model_dump()
    site = build_site(doc)
    paths = {f["path"] for f in site["files"]}
    assert "index.html" in paths
    assert "css/style.css" in paths
    assert "js/script.js" in paths
    assert "assets/icons/favicon.svg" in paths
    assert "<!doctype html>" in site["single_html"].lower()
    assert "Hello courses" in site["single_html"]
    # no secrets
    blob = json.dumps(site)
    assert "AI_API_KEY" not in blob
    assert "SECRET" not in blob


def test_zip_contains_readme_and_info():
    doc = build_design_document(
        {
            "name": "Demo Site",
            "layout_key": "clean",
            "palette": ["#000", "#fff", "#f00", "#0f0"],
            "head": "Demo",
            "secs": ["One", "Two", "Three"],
            "cta": "Click",
        }
    ).model_dump()

    class P:
        name = "Demo Site"
        mode = 0

    class V:
        version_number = 1
        label = "Initial"

    data, meta = build_zip_bytes(P(), V(), doc)
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    assert any(n.endswith("index.html") for n in names)
    assert any(n.endswith("README.md") for n in names)
    assert any(n.endswith("project-info.json") for n in names)
    assert any(n.endswith("css/style.css") for n in names)
    info = json.loads(zf.read([n for n in names if n.endswith("project-info.json")][0]))
    assert "prompt" not in info
    assert "api_key" not in json.dumps(info).lower()


@pytest.mark.asyncio
async def test_export_endpoints(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 0, "prompt": "Portfolio site", "name": "Folio"},
    )
    pid = r.json()["id"]
    doc = build_design_document(
        {
            "name": "Folio studio",
            "layout_key": "editorial",
            "palette": ["#F0EEE8", "#08090D", "#FF694A", "#B5FF62"],
            "head": "Portfolio",
            "secs": ["Work", "About", "Contact"],
            "cta": "Hire me",
        }
    ).model_dump()
    r = await client.post(
        f"/api/projects/{pid}/versions",
        json={"design_document": doc, "label": "v1", "set_active": True},
    )
    assert r.status_code == 201

    r = await client.get(f"/api/projects/{pid}/export/html")
    assert r.status_code == 200
    assert b"<!doctype html>" in r.content.lower()
    assert b"Portfolio" in r.content
    assert b"sk-" not in r.content

    r = await client.get(f"/api/projects/{pid}/export/zip")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/zip")
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert any(n.endswith("index.html") for n in zf.namelist())


@pytest.mark.asyncio
async def test_export_requires_version(client: AsyncClient):
    r = await client.post("/api/projects", json={"mode": 0, "prompt": "x"})
    pid = r.json()["id"]
    r = await client.get(f"/api/projects/{pid}/export/html")
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_security_headers(client: AsyncClient):
    r = await client.get("/api/health")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
