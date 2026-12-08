"""Ollama-compatible adapter (OpenAI-compatible API surface on Ollama)."""
from __future__ import annotations

from app.ai.openai_compatible import OpenAICompatibleProvider
from app.core.config import Settings


class OllamaProvider(OpenAICompatibleProvider):
    """Uses Ollama's OpenAI-compatible endpoint (/v1/chat/completions).

    API key is optional. Default base URL is http://127.0.0.1:11434/v1.
    """

    name = "ollama"

    def __init__(self, settings: Settings):
        super().__init__(settings, provider_label="ollama")
