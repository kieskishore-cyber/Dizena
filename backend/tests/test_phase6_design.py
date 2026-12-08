"""Phase 6: concepts, design documents, four workflows (mocked AI)."""
from __future__ import annotations

import json
import os

os.environ["SECRET_KEY"] = "test-secret-key-phase6-32chars!!"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["CORS_ORIGINS"] = "http://localhost:8000"
os.environ["AI_PROVIDER"] = ""
os.environ["RESEARCH_PROVIDER"] = ""

import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.base import AIProvider, AIRequest, AIResponse, AIUsage
from app.ai.factory import set_provider_override
from app.core.config import get_settings
from app.main import create_app
from app.schemas.design import DesignDocument
from app.services.website_generator import build_design_document

get_settings.cache_clear()


CONCEPT_JSON = {
    "concepts": [
        {
            "name": "Lumen Minimal",
            "role": "Closest match",
            "layout_key": "clean",
            "layout_desc": "Airy hero with three content cards",
            "type_desc": "Sans display with quiet body",
            "palette": ["#08090D", "#F0EEE8", "#5147FF", "#B76BFF"],
            "head": "Courses that ship skills",
            "secs": ["Programs", "Mentors", "Pricing"],
            "cta": "Browse courses",
            "rationale": "Prompt asks for a course landing page",
        },
        {
            "name": "Editorial Grid",
            "role": "Alternate",
            "layout_key": "editorial",
            "layout_desc": "Asymmetric title and image",
            "type_desc": "Serif display",
            "palette": ["#F0EEE8", "#08090D", "#FF694A", "#B5FF62"],
            "head": "Learn in public",
            "secs": ["Stories", "Curriculum", "Contact"],
            "cta": "Start learning",
            "rationale": "Editorial contrast for education brands",
        },
        {
            "name": "Night Console",
            "role": "Contrast study",
            "layout_key": "console",
            "layout_desc": "Dense panels",
            "type_desc": "Grotesk mono accents",
            "palette": ["#0B0F14", "#4CC9F0", "#B5FF62", "#1C2733"],
            "head": "Track every lesson",
            "secs": ["Metrics", "Cohorts", "Settings"],
            "cta": "Open dashboard",
            "rationale": "Contrast: dashboard energy for course ops",
        },
    ]
}

ANALYSIS_JSON = {
    "facets": [
        {"k": "purpose", "st": "Confirmed", "ev": "landing page"},
        {"k": "audience", "st": "Confirmed", "ev": "students"},
        {"k": "goal", "st": "Confirmed", "ev": "sell online courses"},
        {"k": "style", "st": "Missing", "ev": ""},
        {"k": "colour", "st": "Missing", "ev": ""},
        {"k": "scope", "st": "Confirmed", "ev": "landing page"},
        {"k": "features", "st": "Missing", "ev": ""},
        {"k": "typography", "st": "Missing", "ev": ""},
        {"k": "tech", "st": "Missing", "ev": ""},
        {"k": "constraints", "st": "Missing", "ev": ""},
    ],
    "conflicts": [],
    "assumptions": ["CTA uses standard commerce wording"],
}


class Phase6Mock(AIProvider):
    name = "mock"

    async def complete(self, request: AIRequest) -> AIResponse:
        sys = " ".join(m.content for m in request.messages if m.role == "system")
        if "design direction" in sys.lower() or "concepts" in sys.lower():
            content = json.dumps(CONCEPT_JSON)
        else:
            content = json.dumps(ANALYSIS_JSON)
        return AIResponse(
            content=content,
            model="mock-model",
            provider="mock",
            usage=AIUsage(prompt_tokens=20, completion_tokens=80, total_tokens=100),
        )

    async def health(self):
        return {"ok": True}


@pytest.fixture
async def client():
    get_settings.cache_clear()
    set_provider_override(Phase6Mock())
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        async with app.router.lifespan_context(app):
            yield ac
    set_provider_override(None)


def test_design_document_contract():
    concept = CONCEPT_JSON["concepts"][0]
    doc = build_design_document(concept, prompt="Landing page to sell online courses to students")
    assert isinstance(doc, DesignDocument)
    assert doc.v == 1
    assert len(doc.pal) >= 2
    roles = {k.r for g in doc.groups for k in g.kids}
    for required in ("hh", "hs", "hb", "hbg", "logo", "fbar"):
        assert required in roles
    assert any(g.name == "Navigation" for g in doc.groups)
    # Pydantic round-trip
    DesignDocument.model_validate(doc.model_dump())


@pytest.mark.asyncio
async def test_mode0_workflow(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={
            "mode": 0,
            "prompt": "Landing page to sell online courses to students",
            "name": "Course lab",
        },
    )
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/workflow")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "completed"
    assert data["design_document"]
    assert data["version_id"]
    assert len(data["concepts"]) == 3
    # distinct layout keys
    keys = {c["layout_key"] for c in data["concepts"]}
    assert len(keys) >= 2

    r = await client.get(f"/api/projects/{pid}/versions/current")
    assert r.status_code == 200
    doc = DesignDocument.model_validate(r.json()["design_document"])
    assert doc.groups


@pytest.mark.asyncio
async def test_mode1_without_refs_records_limit(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 1, "prompt": "Portfolio for a ceramic artist with gallery"},
    )
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/workflow")
    assert r.status_code == 200
    assert r.json()["status"] == "completed"
    assert any("reference" in x.lower() for x in r.json()["limits"])


@pytest.mark.asyncio
async def test_mode2_needs_clarification_then_completes(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 2, "prompt": "Website for a local bakery"},
    )
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/workflow")
    assert r.status_code == 200
    body = r.json()
    # Answer every open question returned by analysis
    for _ in range(3):
        if body["status"] != "needs-clarification":
            break
        qs = (body.get("analysis") or {}).get("questions") or []
        answers = {q["k"]: (q.get("o") or ["Yes"])[0] for q in qs if q.get("k")}
        if not answers:
            answers = {
                "purpose": "Website",
                "audience": "Locals",
                "goal": "Visit",
                "style": "Warm",
                "colour": "Cream",
                "scope": "Landing",
                "features": "Menu",
            }
        await client.put(
            f"/api/projects/{pid}/clarifications",
            json={"answers": answers},
        )
        r = await client.post(f"/api/projects/{pid}/workflow")
        assert r.status_code == 200
        body = r.json()
    assert body["status"] == "completed", body
    assert body.get("brief_text") or body.get("design_document")


@pytest.mark.asyncio
async def test_mode3_workflow_research_limit(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={
            "mode": 3,
            "prompt": "SaaS analytics dashboard for developers with dark mode",
        },
    )
    pid = r.json()["id"]
    # Pre-fill answers so clarification does not block
    await client.put(
        f"/api/projects/{pid}/clarifications",
        json={
            "answers": {
                "purpose": "Dashboard",
                "audience": "Developers",
                "goal": "Track metrics",
                "style": "Futuristic",
                "colour": "Dark blue",
                "scope": "Dashboard only",
                "features": "Charts",
            }
        },
    )
    r = await client.post(f"/api/projects/{pid}/workflow")
    assert r.status_code == 200, r.text
    data = r.json()
    # either completed or needs-clarification if analysis still requires
    if data["status"] == "needs-clarification":
        # answer remaining
        await client.put(
            f"/api/projects/{pid}/clarifications",
            json={"answers": {"typography": "Sans", "tech": "React", "constraints": "None"}},
        )
        r = await client.post(f"/api/projects/{pid}/workflow")
        data = r.json()
    assert data["status"] == "completed"
    assert any("Research" in x or "research" in x for x in data["limits"]) or data["design_document"]


@pytest.mark.asyncio
async def test_concepts_and_website_endpoints(client: AsyncClient):
    r = await client.post(
        "/api/projects",
        json={"mode": 0, "prompt": "Bold marketing site for a solar energy startup"},
    )
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/concepts")
    assert r.status_code == 200
    assert len(r.json()["concepts"]) == 3
    r = await client.post(f"/api/projects/{pid}/website", json={"concept_index": 1})
    assert r.status_code == 200
    assert r.json()["design_document"]["v"] == 1


@pytest.mark.asyncio
async def test_workflow_fails_without_provider():
    set_provider_override(None)
    get_settings.cache_clear()
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        async with app.router.lifespan_context(app):
            r = await ac.post(
                "/api/projects",
                json={"mode": 0, "prompt": "A simple site"},
            )
            pid = r.json()["id"]
            r = await ac.post(f"/api/projects/{pid}/workflow")
            assert r.status_code == 200
            assert r.json()["status"] == "failed"
            assert "configured" in r.json()["message"].lower()
    set_provider_override(None)
