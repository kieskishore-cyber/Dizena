"""Phase 3: AI provider infrastructure and generation jobs (mocked provider)."""
from __future__ import annotations

import asyncio
import os

os.environ["SECRET_KEY"] = "test-secret-key-phase3-32chars!!"
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["CORS_ORIGINS"] = "http://localhost:8000"
# Start unconfigured
os.environ["AI_PROVIDER"] = ""
os.environ["AI_API_KEY"] = ""
os.environ["AI_MODEL"] = ""
os.environ["AI_BASE_URL"] = ""

import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.base import AIProvider, AIRequest, AIResponse, AIUsage
from app.ai.errors import AIConfigError
from app.ai.factory import get_ai_provider, provider_status, set_provider_override
from app.core.config import get_settings
from app.main import create_app
from app.services import generation_service as gs

get_settings.cache_clear()


class MockProvider(AIProvider):
    name = "mock"

    def __init__(self, content: str = '{"status":"Confirmed","evidence":"prompt"}'):
        self.content = content
        self.calls = 0

    async def complete(self, request: AIRequest) -> AIResponse:
        self.calls += 1
        return AIResponse(
            content=self.content,
            model="mock-model",
            provider="mock",
            usage=AIUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            finish_reason="stop",
        )

    async def health(self):
        return {"ok": True, "provider": "mock"}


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


@pytest.mark.asyncio
async def test_provider_status_unconfigured():
    get_settings.cache_clear()
    status = provider_status()
    assert status["configured"] is False
    with pytest.raises(AIConfigError):
        get_ai_provider()


@pytest.mark.asyncio
async def test_generation_without_provider_fails_honestly(client: AsyncClient):
    set_provider_override(None)
    get_settings.cache_clear()

    r = await client.post(
        "/api/projects",
        json={"mode": 0, "prompt": "A minimal dark portfolio for a photographer"},
    )
    assert r.status_code == 201
    pid = r.json()["id"]

    r = await client.post(f"/api/projects/{pid}/generations")
    assert r.status_code == 202
    job_id = r.json()["job"]["id"]
    assert "not configured" in r.json()["message"].lower() or "AI" in r.json()["message"]

    # Run the job synchronously in test
    await gs.run_generation_job(job_id)

    r = await client.get(f"/api/jobs/{job_id}")
    assert r.status_code == 200
    job = r.json()
    assert job["status"] == "failed"
    assert job["error"] and "configured" in job["error"].lower()


@pytest.mark.asyncio
async def test_generation_with_mock_provider(client: AsyncClient):
    mock = MockProvider()
    set_provider_override(mock)

    r = await client.post(
        "/api/projects",
        json={"mode": 0, "prompt": "Landing page for a solar energy startup"},
    )
    pid = r.json()["id"]

    r = await client.post(f"/api/projects/{pid}/generations")
    assert r.status_code == 202
    job_id = r.json()["job"]["id"]
    assert len(r.json()["job"]["steps"]) >= 5

    await gs.run_generation_job(job_id)

    r = await client.get(f"/api/jobs/{job_id}")
    assert r.status_code == 200
    job = r.json()
    assert job["status"] == "completed"
    assert job["progress"] == 100
    assert mock.calls >= 1  # at least analyse/website stages called provider
    assert any(s["status"] == "done" for s in job["steps"])

    r = await client.get(f"/api/projects/{pid}/generations")
    assert r.status_code == 200
    assert r.json()["total"] >= 1


@pytest.mark.asyncio
async def test_job_cross_session_forbidden(client: AsyncClient):
    mock = MockProvider()
    set_provider_override(mock)

    r = await client.post(
        "/api/projects",
        json={"mode": 2, "prompt": "Analyse a civic information portal"},
    )
    pid = r.json()["id"]
    r = await client.post(f"/api/projects/{pid}/generations")
    job_id = r.json()["job"]["id"]

    # New session
    await client.post("/api/session")
    r = await client.get(f"/api/jobs/{job_id}")
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_openai_compatible_parser():
    from app.ai.openai_compatible import OpenAICompatibleProvider
    from app.core.config import Settings

    settings = Settings(
        ai_provider="openai",
        ai_api_key="sk-test",
        ai_model="gpt-test",
        ai_base_url="https://example.invalid/v1",
    )
    provider = OpenAICompatibleProvider(settings)
    parsed = provider._parse(
        {
            "id": "chatcmpl-1",
            "model": "gpt-test",
            "choices": [
                {
                    "message": {"role": "assistant", "content": '{"ok":true}'},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12},
        },
        "gpt-test",
    )
    assert parsed.content == '{"ok":true}'
    assert parsed.usage.total_tokens == 12
