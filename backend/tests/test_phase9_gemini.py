"""Phase 9: Gemini provider adapter and factory wiring (no live API calls)."""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("SECRET_KEY", "test-secret-key-phase9-32chars!!")
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:8000")

from app.ai.base import AIMessage, AIRequest
from app.ai.factory import get_ai_provider, set_provider_override
from app.ai.gemini import GeminiProvider
from app.core.config import Settings


def test_factory_selects_gemini_without_exposing_key(monkeypatch):
    from app.ai import factory

    settings = Settings(
        ai_provider="gemini",
        ai_api_key="test-secret",
        ai_model="gemini-test-model",
    )
    set_provider_override(None)
    monkeypatch.setattr(factory, "get_settings", lambda: settings)

    provider = get_ai_provider()
    status = factory.provider_status()

    assert isinstance(provider, GeminiProvider)
    assert status["configured"] is True
    assert status["provider"] == "gemini"
    assert status["has_api_key"] is True
    assert "test-secret" not in str(status)


def test_gemini_message_mapping_and_json_config():
    provider = GeminiProvider(
        Settings(
            ai_provider="gemini",
            ai_api_key="test-secret",
            ai_model="gemini-test-model",
        )
    )
    request = AIRequest(
        messages=[
            AIMessage(role="system", content="Return JSON only."),
            AIMessage(role="user", content="Analyse this brief."),
            AIMessage(role="assistant", content="I need the scope."),
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
        max_tokens=512,
    )

    system, contents = provider._contents(request)
    config = provider._config(request, system)

    assert system == "Return JSON only."
    assert [c.role for c in contents] == ["user", "model"]
    assert config.response_mime_type == "application/json"
    assert config.max_output_tokens == 512
    assert config.temperature == 0.2


@pytest.mark.asyncio
async def test_gemini_complete_uses_async_sdk_and_maps_usage(monkeypatch):
    from app.ai import gemini as gemini_module

    class FakeModels:
        def __init__(self):
            self.kwargs = None

        async def generate_content(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(
                text='{"valid":true}',
                model_version="gemini-test-model",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=11,
                    candidates_token_count=7,
                    total_token_count=18,
                ),
                candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
            )

    class FakeAio:
        def __init__(self):
            self.models = FakeModels()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

    class FakeClient:
        latest = None

        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.aio = FakeAio()
            FakeClient.latest = self

    monkeypatch.setattr(gemini_module.genai, "Client", FakeClient)
    provider = GeminiProvider(
        Settings(
            ai_provider="gemini",
            ai_api_key="test-secret",
            ai_model="gemini-test-model",
            ai_max_retries=0,
        )
    )
    response = await provider.complete(
        AIRequest(
            messages=[
                AIMessage(role="system", content="You are DIZENA."),
                AIMessage(role="user", content="Return a JSON object."),
            ],
            response_format={"type": "json_object"},
        )
    )

    assert response.content == '{"valid":true}'
    assert response.provider == "gemini"
    assert response.model == "gemini-test-model"
    assert response.usage.total_tokens == 18
    assert response.finish_reason == "STOP"
    sent = FakeClient.latest.aio.models.kwargs
    assert sent["model"] == "gemini-test-model"
    assert sent["config"].system_instruction == "You are DIZENA."
