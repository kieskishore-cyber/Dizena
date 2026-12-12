"""Resolve the configured AI provider. Never invents responses."""
from __future__ import annotations

from typing import Any, Dict, Optional

from app.ai.base import AIProvider
from app.ai.errors import AIConfigError
from app.ai.gemini import GeminiProvider
from app.ai.ollama import OllamaProvider
from app.ai.openai_compatible import OpenAICompatibleProvider
from app.core.config import get_settings

# Optional override for tests (mocked provider)
_override: Optional[AIProvider] = None


def set_provider_override(provider: Optional[AIProvider]) -> None:
    global _override
    _override = provider


def get_ai_provider() -> AIProvider:
    if _override is not None:
        return _override

    settings = get_settings()
    if not settings.ai_configured:
        raise AIConfigError(
            "No AI provider is configured. Set AI_PROVIDER (gemini|openai|ollama), "
            "AI_MODEL, and for gemini/openai also AI_API_KEY (and optional AI_BASE_URL). "
            "Credentials stay on the server only."
        )

    provider = settings.ai_provider.strip().lower()
    if provider == "gemini":
        return GeminiProvider(settings)
    if provider == "openai":
        return OpenAICompatibleProvider(settings, provider_label="openai")
    if provider == "ollama":
        return OllamaProvider(settings)
    raise AIConfigError(f"Unsupported AI_PROVIDER: {settings.ai_provider!r}")


def provider_status() -> Dict[str, Any]:
    settings = get_settings()
    if _override is not None:
        return {
            "configured": True,
            "provider": getattr(_override, "name", "override"),
            "model": "override",
            "base_url": None,
            "has_api_key": False,
            "override": True,
        }
    return {
        "configured": settings.ai_configured,
        "provider": (settings.ai_provider or "").strip().lower() or None,
        "model": (settings.ai_model or "").strip() or None,
        "base_url": settings.resolved_ai_base_url() or None,
        "has_api_key": bool((settings.ai_api_key or "").strip()),
        # Never return the key itself
    }
