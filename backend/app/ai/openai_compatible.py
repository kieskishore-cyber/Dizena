"""OpenAI-compatible chat completions client (hosted or local gateways)."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

import httpx

from app.ai.base import AIProvider, AIRequest, AIResponse, AIUsage
from app.ai.errors import AIProviderError, AITimeoutError, AIValidationError
from app.core.config import Settings

logger = logging.getLogger("dizena.ai.openai")


class OpenAICompatibleProvider(AIProvider):
    """Talks to any OpenAI-compatible /v1/chat/completions endpoint."""

    name = "openai"

    def __init__(self, settings: Settings, *, provider_label: str = "openai"):
        self.settings = settings
        self.name = provider_label
        self.base_url = settings.resolved_ai_base_url()
        self.api_key = (settings.ai_api_key or "").strip()
        self.model = (settings.ai_model or "").strip()
        self.timeout = settings.ai_timeout_seconds
        self.max_retries = settings.ai_max_retries

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def complete(self, request: AIRequest) -> AIResponse:
        if not request.messages:
            raise AIValidationError("messages must not be empty")
        model = request.model or self.model
        if not model:
            raise AIValidationError("model is required")

        payload: Dict[str, Any] = {
            "model": model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature
            if request.temperature is not None
            else self.settings.ai_temperature,
            "max_tokens": request.max_tokens or self.settings.ai_max_tokens,
        }
        if request.response_format:
            payload["response_format"] = request.response_format

        url = f"{self.base_url}/chat/completions"
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.post(url, json=payload, headers=self._headers())
                if resp.status_code in (429, 500, 502, 503, 504):
                    last_error = AIProviderError(
                        f"Provider HTTP {resp.status_code}: {resp.text[:300]}",
                        status_code=resp.status_code,
                        retryable=True,
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    raise last_error
                if resp.status_code >= 400:
                    raise AIProviderError(
                        f"Provider HTTP {resp.status_code}: {resp.text[:500]}",
                        status_code=resp.status_code,
                        retryable=False,
                    )
                data = resp.json()
                return self._parse(data, model)
            except httpx.TimeoutException as exc:
                last_error = AITimeoutError(str(exc) or "AI provider request timed out")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise last_error from exc
            except (AIProviderError, AITimeoutError, AIValidationError):
                raise
            except Exception as exc:
                last_error = AIProviderError(f"Provider request failed: {exc}", retryable=True)
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise last_error from exc

        raise last_error or AIProviderError("Unknown provider failure")

    def _parse(self, data: Dict[str, Any], model: str) -> AIResponse:
        choices = data.get("choices") or []
        if not choices:
            raise AIProviderError("Provider returned no choices")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if content is None or (isinstance(content, str) and not content.strip()):
            raise AIProviderError("Provider returned empty content")
        if not isinstance(content, str):
            content = str(content)

        usage_raw = data.get("usage") or {}
        usage = None
        if usage_raw:
            usage = AIUsage(
                prompt_tokens=usage_raw.get("prompt_tokens"),
                completion_tokens=usage_raw.get("completion_tokens"),
                total_tokens=usage_raw.get("total_tokens"),
            )

        return AIResponse(
            content=content,
            model=data.get("model") or model,
            provider=self.name,
            usage=usage,
            finish_reason=choices[0].get("finish_reason"),
            raw={"id": data.get("id"), "usage": usage_raw},
        )

    async def health(self) -> Dict[str, Any]:
        url = f"{self.base_url}/models"
        try:
            async with httpx.AsyncClient(timeout=min(10.0, self.timeout)) as client:
                resp = await client.get(url, headers=self._headers())
            return {
                "ok": resp.status_code < 500,
                "status_code": resp.status_code,
                "provider": self.name,
                "base_url": self.base_url,
                "model": self.model,
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc),
                "provider": self.name,
                "base_url": self.base_url,
            }
