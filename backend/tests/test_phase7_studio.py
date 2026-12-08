"""Phase 7: version persistence, restore, refinement apply/discard."""
from __future__ import annotations

import copy
import json
import os

os.environ["SECRET_KEY"] = "test-secret-key-phase7-32chars!!"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["CORS_ORIGINS"] = "http://localhost:8000"
os.environ["AI_PROVIDER"] = ""

import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.base import AIProvider, AIRequest, AIResponse, AIUsage
from app.ai.factory import set_provider_override
from app.core.config import get_settings
from app.main import create_app
from app.services.refinement_service import clear_proposals
from app.services.website_generator import build_design_document
from app.utils.storage import LocalStorage, set_storage

get_settings.cache_clear()

BASE_CONCEPT = {
    "name": "Lumen",
    "layout_key": "clean",
    "palette": ["#08090D", "#F0EEE8", "#5147FF", "#B76BFF"],
    "head": "Courses that ship",
    "secs": ["Programs", "Mentors", "Pricing"],
    "cta": "Browse",
}


class RefineMock(AIProvider):
    name = "mock"

    async def complete(self, request: AIRequest) -> AIResponse:
        # Extract current document from user message and tweak palette
        user = next(m.content for m in request.messages if m.role == "user")
        idx = user.find("{")
        doc = json.loads(user[idx:]) if idx >= 0 else build_design_document(BASE_CONCEPT).model_dump()
        # crude: find last JSON object
        if "Current design document:" in user:
            raw = user.split("Current design document:", 1)[1].strip()
            doc = json.loads(raw)
        proposed = copy.deepcopy(doc)
        proposed["pal"] = ["#111111", "#EEEEEE", "#00AA88", "#FFCC00"]
        proposed["bg"] = "#111111"
        # tweak hero heading if present
        for g in proposed.get("groups") or []:
            for k in g.get("kids") or []:
                if k.get("r") == "hh":
                    k["text"] = "Refined hero headline"
        return AIResponse(
            content=json.dumps(
                {
                    "summary": "Updated palette and hero typography",
                    "design_document": proposed,
                    "notes": ["Palette shifted", "Hero text updated"],
                }
            ),
            model="mock",
            provider="mock",
            usage=AIUsage(total_tokens=50),
        )

    async def health(self):
        return {"ok": True}


@pytest.fixture
async def client(tmp_path):
    get_settings.cache_clear()
    clear_proposals()
    set_provider_override(RefineMock())
    set_storage(LocalStorage(str(tmp_path / "storage")))
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        async with app.router.lifespan_context(app):
            yield ac
    set_provider_override(None)
    clear_proposals()
    set_storage(None)


async def _seed_project_with_version(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 0, "prompt": "Landing page for online courses", "name": "Course"},
    )
    pid = r.json()["id"]
    doc = build_design_document(BASE_CONCEPT, prompt="Landing page for online courses").model_dump()
    r = await client.post(
        f"/api/projects/{pid}/versions",
        json={"design_document": doc, "label": "Initial", "set_active": True},
    )
    assert r.status_code == 201, r.text
    return pid, r.json()


@pytest.mark.asyncio
async def test_version_list_get_update_restore(client: AsyncClient):
    pid, v1 = await _seed_project_with_version(client)
    vid = v1["id"]

    r = await client.get(f"/api/projects/{pid}/versions")
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    assert r.json()["active_version_id"] == vid

    r = await client.get(f"/api/projects/{pid}/versions/{vid}")
    assert r.status_code == 200
    assert r.json()["design_document"]["v"] == 1

    # Edit in place
    doc = r.json()["design_document"]
    doc["name"] = "Edited studio"
    r = await client.put(
        f"/api/projects/{pid}/versions/{vid}/design",
        json={"design_document": doc, "create_new_version": False},
    )
    assert r.status_code == 200
    assert r.json()["design_document"]["name"] == "Edited studio"

    # Save as new version
    doc["name"] = "Snapshot B"
    r = await client.put(
        f"/api/projects/{pid}/versions/{vid}/design",
        json={"design_document": doc, "create_new_version": True, "label": "Manual edit"},
    )
    assert r.status_code == 200
    v2_id = r.json()["id"]
    assert v2_id != vid
    assert r.json()["is_current"] is True

    # Restore original
    r = await client.post(f"/api/projects/{pid}/versions/{vid}/restore")
    assert r.status_code == 200
    restored = r.json()
    assert restored["id"] != vid
    assert restored["is_current"] is True
    assert "Restored from" in restored["label"]

    r = await client.get(f"/api/projects/{pid}/versions/current")
    assert r.status_code == 200
    assert r.json()["id"] == restored["id"]


@pytest.mark.asyncio
async def test_refinement_propose_apply_discard(client: AsyncClient):
    pid, v1 = await _seed_project_with_version(client)

    r = await client.post(
        f"/api/projects/{pid}/refinements",
        json={"instruction": "Make the design more minimal and improve hero typography"},
    )
    assert r.status_code == 200, r.text
    proposal = r.json()
    assert proposal["status"] == "proposed"
    assert proposal["design_document"]["pal"][0] == "#111111"

    # Discard path
    r = await client.post(
        f"/api/projects/{pid}/refinements",
        json={"instruction": "Change the colour palette to warmer tones"},
    )
    prop2 = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/refinements/{prop2}/discard")
    assert r.status_code == 200
    assert r.json()["status"] == "discarded"

    # Apply first proposal
    r = await client.post(f"/api/projects/{pid}/refinements/{proposal['id']}/apply")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "applied"
    new_ver = r.json()["version"]
    assert new_ver["is_current"] is True
    assert new_ver["design_document"]["bg"] == "#111111"

    r = await client.get(f"/api/projects/{pid}/versions")
    assert r.json()["total"] >= 2


@pytest.mark.asyncio
async def test_refinement_requires_provider(client: AsyncClient):
    set_provider_override(None)
    pid, _ = await _seed_project_with_version(client)
    r = await client.post(
        f"/api/projects/{pid}/refinements",
        json={"instruction": "Add a new section"},
    )
    assert r.status_code == 503
    set_provider_override(RefineMock())


@pytest.mark.asyncio
async def test_asset_upload(client: AsyncClient):
    pid, _ = await _seed_project_with_version(client)
    png = (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR"
        b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"
        + b"\x00" * 40
    )
    r = await client.post(
        f"/api/projects/{pid}/assets",
        files={"file": ("hero.png", png, "image/png")},
    )
    assert r.status_code == 201, r.text
    assert r.json()["mime_type"] == "image/png"
    assert "url" in r.json()
