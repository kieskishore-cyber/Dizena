"""Phase 4: prompt analysis, clarifications, brief — mocked AI only."""
from __future__ import annotations

import json
import os

os.environ["SECRET_KEY"] = "test-secret-key-phase4-32chars!!"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["CORS_ORIGINS"] = "http://localhost:8000"
os.environ["AI_PROVIDER"] = ""
os.environ["AI_API_KEY"] = ""
os.environ["AI_MODEL"] = ""

import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.base import AIProvider, AIRequest, AIResponse, AIUsage
from app.ai.factory import set_provider_override
from app.core.config import get_settings
from app.main import create_app
from app.services.prompt_analysis import (
    brief_to_text,
    build_professional_brief,
    detect_conflicts,
    validate_and_merge_facets,
)

get_settings.cache_clear()


class AnalysisMock(AIProvider):
    name = "mock"

    def __init__(self, payload: dict):
        self.payload = payload
        self.calls = 0

    async def complete(self, request: AIRequest) -> AIResponse:
        self.calls += 1
        return AIResponse(
            content=json.dumps(self.payload),
            model="mock-model",
            provider="mock",
            usage=AIUsage(prompt_tokens=12, completion_tokens=40, total_tokens=52),
        )

    async def health(self):
        return {"ok": True}


@pytest.fixture
async def client():
    get_settings.cache_clear()
    set_provider_override(None)
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        async with app.router.lifespan_context(app):
            yield ac
    set_provider_override(None)


def test_evidence_must_be_exact_quote():
    prompt = "Build a minimal dark portfolio website for photographers to showcase work"
    ai = [
        {"k": "purpose", "st": "Confirmed", "ev": "portfolio website"},
        {"k": "style", "st": "Confirmed", "ev": "minimal dark"},
        {"k": "audience", "st": "Confirmed", "ev": "professional creatives"},  # fabricated
        {"k": "colour", "st": "Confirmed", "ev": "neon green"},  # fabricated
        {"k": "goal", "st": "Unclear", "ev": "showcase"},
    ]
    facets = validate_and_merge_facets(prompt, ai)
    by = {f["k"]: f for f in facets}
    assert by["purpose"]["st"] == "Confirmed"
    assert by["purpose"]["ev"] == "portfolio website"
    assert by["style"]["st"] == "Confirmed"
    assert "minimal dark" in by["style"]["ev"]
    # Fabricated evidence demoted
    assert by["audience"]["st"] != "Confirmed"
    assert by["colour"]["st"] != "Confirmed"


def test_conflict_detection():
    prompt = "I want a minimal dark site that is also bold colourful and light"
    cs = detect_conflicts(prompt, [])
    assert any("minimal" in c for c in cs)
    assert any("dark" in c for c in cs)


def test_brief_structure():
    prompt = "Landing page to sell online courses to students"
    facets = validate_and_merge_facets(
        prompt,
        [
            {"k": "purpose", "st": "Confirmed", "ev": "Landing page"},
            {"k": "audience", "st": "Confirmed", "ev": "students"},
            {"k": "goal", "st": "Confirmed", "ev": "sell online courses"},
        ],
    )
    brief = build_professional_brief(
        prompt=prompt,
        facets=facets,
        answers={},
        conflicts=[],
        assumptions=["CTA uses generic wording"],
        questions=[],
        project_name="Course lab",
    )
    text = brief_to_text(brief)
    assert "PROJECT BRIEF" in text
    assert "1. Project overview" in text
    assert "2. Confirmed requirements" in text
    assert "students" in text
    assert brief["purpose"]


@pytest.mark.asyncio
async def test_analyse_endpoint_with_mock(client: AsyncClient):
    prompt = (
        "Create a futuristic dashboard for developers to track API latency, "
        "with dark mode and blue accents"
    )
    set_provider_override(
        AnalysisMock(
            {
                "facets": [
                    {"k": "purpose", "st": "Confirmed", "ev": "dashboard"},
                    {"k": "audience", "st": "Confirmed", "ev": "developers"},
                    {"k": "style", "st": "Confirmed", "ev": "futuristic"},
                    {"k": "colour", "st": "Confirmed", "ev": "dark mode and blue accents"},
                    {"k": "goal", "st": "Confirmed", "ev": "track API latency"},
                    {"k": "scope", "st": "Missing", "ev": ""},
                    {"k": "tech", "st": "Missing", "ev": ""},
                ],
                "conflicts": [],
                "assumptions": ["Charts use a generic layout"],
            }
        )
    )

    r = await client.post("/api/projects", json={"mode": 2, "prompt": prompt, "name": "API Dash"})
    assert r.status_code == 201
    pid = r.json()["id"]

    r = await client.post(f"/api/projects/{pid}/analyse")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] in ("completed", "needs-clarification")
    assert len(data["facets"]) >= 7
    purpose = next(f for f in data["facets"] if f["k"] == "purpose")
    assert purpose["st"] == "Confirmed"
    assert purpose["ev"] in prompt

    # Persist + GET
    r = await client.get(f"/api/projects/{pid}/analysis")
    assert r.status_code == 200
    assert r.json()["facets"]


@pytest.mark.asyncio
async def test_analyse_fails_without_provider(client: AsyncClient):
    set_provider_override(None)
    r = await client.post(
        "/api/projects",
        json={"mode": 0, "prompt": "A simple bakery website with online ordering"},
    )
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/analyse")
    assert r.status_code == 503
    assert "configured" in r.json()["detail"].lower()


@pytest.mark.asyncio
async def test_clarifications_and_brief(client: AsyncClient):
    prompt = "Website for a local bakery"
    set_provider_override(
        AnalysisMock(
            {
                "facets": [
                    {"k": "purpose", "st": "Confirmed", "ev": "Website"},
                    {"k": "audience", "st": "Missing", "ev": ""},
                    {"k": "goal", "st": "Missing", "ev": ""},
                    {"k": "style", "st": "Missing", "ev": ""},
                ],
                "conflicts": [],
                "assumptions": [],
            }
        )
    )
    r = await client.post("/api/projects", json={"mode": 0, "prompt": prompt})
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/analyse")
    assert r.status_code == 200
    assert r.json()["status"] == "needs-clarification"

    r = await client.put(
        f"/api/projects/{pid}/clarifications",
        json={"answers": {"audience": "Local families", "goal": "Visit the shop"}, "merge": True},
    )
    assert r.status_code == 200
    assert r.json()["answers"]["audience"] == "Local families"
    assert r.json()["open_count"] >= 0

    r = await client.post(f"/api/projects/{pid}/brief")
    assert r.status_code == 200, r.text
    body = r.json()
    assert "PROJECT BRIEF" in body["brief_text"]
    assert body["brief"]["confirmed"]

    r = await client.get(f"/api/projects/{pid}/brief")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_fabricated_evidence_not_confirmed(client: AsyncClient):
    prompt = "Portfolio site for a ceramic artist"
    set_provider_override(
        AnalysisMock(
            {
                "facets": [
                    {"k": "purpose", "st": "Confirmed", "ev": "Portfolio site"},
                    {"k": "colour", "st": "Confirmed", "ev": "terracotta and sage green"},  # not in prompt
                    {"k": "audience", "st": "Confirmed", "ev": "art collectors worldwide"},  # not in prompt
                ],
                "conflicts": [],
                "assumptions": [],
            }
        )
    )
    r = await client.post("/api/projects", json={"mode": 0, "prompt": prompt})
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/analyse")
    assert r.status_code == 200
    by = {f["k"]: f for f in r.json()["facets"]}
    assert by["purpose"]["st"] == "Confirmed"
    assert by["colour"]["st"] != "Confirmed"
    assert by["audience"]["st"] != "Confirmed"
