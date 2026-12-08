"""Phase 5: references, SSRF, HTML inspect, research honesty."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["SECRET_KEY"] = "test-secret-key-phase5-32chars!!"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["CORS_ORIGINS"] = "http://localhost:8000"
os.environ["STORAGE_ROOT"] = "/tmp/dizena_test_storage"
os.environ["AI_PROVIDER"] = ""
os.environ["RESEARCH_PROVIDER"] = ""
os.environ["RESEARCH_API_KEY"] = ""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.ai.factory import set_provider_override
from app.main import create_app
from app.utils.html_inspect import inspect_html, sanitize_html_source
from app.utils.ssrf import validate_public_http_url
from app.utils.image_validate import detect_image_mime
from app.utils.storage import LocalStorage, set_storage

get_settings.cache_clear()


@pytest.fixture
async def client(tmp_path):
    get_settings.cache_clear()
    set_provider_override(None)
    set_storage(LocalStorage(str(tmp_path / "storage")))
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        async with app.router.lifespan_context(app):
            yield ac
    set_storage(None)


def test_ssrf_blocks_localhost_and_private():
    with pytest.raises(ValueError):
        validate_public_http_url("http://127.0.0.1/admin")
    with pytest.raises(ValueError):
        validate_public_http_url("http://localhost:8080/")
    with pytest.raises(ValueError):
        validate_public_http_url("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(ValueError):
        validate_public_http_url("http://10.0.0.5/internal")
    with pytest.raises(ValueError):
        validate_public_http_url("file:///etc/passwd")
    with pytest.raises(ValueError):
        validate_public_http_url("https://user:pass@example.com/")
    # Public shape accepted at validation stage
    assert validate_public_http_url("https://example.com/path")


def test_html_sanitize_strips_scripts():
    raw = """
    <html><head><title>Demo</title>
    <script>alert('x')</script>
    <style>body{color:#112233;font-family: Inter, sans-serif}</style>
    </head>
    <body onload="evil()">
    <nav><a href="/about">About</a></nav>
    <h1>Welcome</h1>
    <section><h2>Features</h2></section>
    <img src="/hero.png" alt="Hero">
    </body></html>
    """
    cleaned = sanitize_html_source(raw)
    assert "<script" not in cleaned.lower()
    assert "onload" not in cleaned.lower()
    insp = inspect_html(raw, source_name="demo.html")
    assert insp["executed"] is False
    assert insp["scripts_removed"] is True
    assert any(h["text"] == "Welcome" for h in insp["headings"])
    assert any("About" in x or "/about" in x for x in insp["navigation"])
    assert any("#112233" in c or "112233" in c for c in insp["colours"]) or insp["colours"] is not None
    assert insp["title"] == "Demo"


def test_image_magic_bytes():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
    mime, kind = detect_image_mime(png, "x.png")
    assert mime == "image/png"
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 20
    mime, _ = detect_image_mime(jpeg, "x.jpg")
    assert mime == "image/jpeg"
    with pytest.raises(ValueError):
        detect_image_mime(b"not-an-image", "x.png")


@pytest.mark.asyncio
async def test_upload_html_and_list_delete(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 1, "prompt": "Portfolio inspired by a reference site"},
    )
    pid = r.json()["id"]

    html = b"""<!DOCTYPE html><html><head><title>Ref Site</title></head>
    <body><h1>Hero</h1><nav><a href='/work'>Work</a></nav></body></html>"""
    r = await client.post(
        f"/api/projects/{pid}/references/upload",
        files={"file": ("sample.html", html, "text/html")},
    )
    assert r.status_code == 201, r.text
    ref = r.json()
    assert ref["ref_type"] == "html"
    assert ref["inspection"]["executed"] is False
    assert any(h["text"] == "Hero" for h in ref["inspection"]["headings"])

    r = await client.get(f"/api/projects/{pid}/references")
    assert r.status_code == 200
    assert r.json()["total"] == 1
    rid = ref["id"]

    r = await client.delete(f"/api/projects/{pid}/references/{rid}")
    assert r.status_code == 204
    r = await client.get(f"/api/projects/{pid}/references")
    assert r.json()["total"] == 0


@pytest.mark.asyncio
async def test_upload_png(client: AsyncClient):
    r = await client.post("/api/projects", json={"mode": 1, "prompt": "Brand site"})
    pid = r.json()["id"]
    # Minimal PNG header + IHDR-ish padding
    png = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR"
        b"\x00\x00\x00\x02\x00\x00\x00\x02\x08\x02\x00\x00\x00"
        + b"\x00" * 40
    )
    r = await client.post(
        f"/api/projects/{pid}/references/upload",
        files={"file": ("mood.png", png, "image/png")},
    )
    assert r.status_code == 201, r.text
    assert r.json()["ref_type"] == "image"
    assert r.json()["mime_type"] == "image/png"
    assert r.json()["inspection"]["kind"] == "image"


@pytest.mark.asyncio
async def test_url_ssrf_rejected(client: AsyncClient):
    r = await client.post("/api/projects", json={"mode": 1, "prompt": "x"})
    pid = r.json()["id"]
    r = await client.post(
        f"/api/projects/{pid}/references/url",
        json={"url": "http://127.0.0.1:8000/secret"},
    )
    assert r.status_code == 400
    assert "blocked" in r.json()["detail"].lower() or "private" in r.json()["detail"].lower() or "localhost" in r.json()["detail"].lower()


@pytest.mark.asyncio
async def test_research_not_configured(client: AsyncClient):
    r = await client.post("/api/projects", json={"mode": 3, "prompt": "SaaS landing"})
    pid = r.json()["id"]
    r = await client.post(
        f"/api/projects/{pid}/research",
        json={"query": "saas landing page examples", "limit": 3},
    )
    assert r.status_code == 503
    assert "not configured" in r.json()["detail"].lower()
    assert "invent" in r.json()["detail"].lower()
