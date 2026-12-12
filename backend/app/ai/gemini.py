"""Google Gemini provider using the official google-genai async client."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types

from app.ai.base import AIProvider, AIRequest, AIResponse, AIUsage
from app.ai.errors import AIProviderError, AITimeoutError, AIValidationError
from app.core.config import Settings

logger = logging.getLogger("dizena.ai.gemini")


class GeminiProvider(AIProvider):
    """Async Gemini Developer API adapter. API keys remain server-side."""

    name = "gemini"

    def __init__(self, settings: Settings):
        self.settings = settings
        self.api_key = (settings.ai_api_key or "").strip()
        self.model = (settings.ai_model or "").strip()
        self.timeout = float(settings.ai_timeout_seconds)
        self.max_retries = int(settings.ai_max_retries)

    @staticmethod
    def _contents(request: AIRequest) -> tuple[str, List[types.Content]]:
        system_parts: List[str] = []
        contents: List[types.Content] = []
        for message in request.messages:
            text = message.content or ""
            if message.role == "system":
                if text.strip():
                    system_parts.append(text)
                continue
            if not text.strip():
                continue
            role = "model" if message.role == "assistant" else "user"
            contents.append(
                types.Content(parts=[types.Part.from_text(text=text)], role=role)
            )
        return "\n\n".join(system_parts), contents

    def _config(self, request: AIRequest, system_instruction: str):
        values: Dict[str, Any] = {
            "temperature": (
                request.temperature
                if request.temperature is not None
                else self.settings.ai_temperature
            ),
            "max_output_tokens": request.max_tokens or self.settings.ai_max_tokens,
        }
        if system_instruction:
            values["system_instruction"] = system_instruction
        if request.response_format and request.response_format.get("type") == "json_object":
            values["response_mime_type"] = "application/json"
        return types.GenerateContentConfig(**values)

    @staticmethod
    def _parse(response: Any, model: str) -> AIResponse:
        try:
            content = response.text or ""
        except Exception:
            content = ""
        if not content.strip():
            raise AIProviderError("Gemini returned an empty response")

        meta = getattr(response, "usage_metadata", None)
        usage = None
        if meta:
            usage = AIUsage(
                prompt_tokens=getattr(meta, "prompt_token_count", None),
                completion_tokens=getattr(meta, "candidates_token_count", None),
                total_tokens=getattr(meta, "total_token_count", None),
            )

        candidates = getattr(response, "candidates", None) or []
        finish = getattr(candidates[0], "finish_reason", None) if candidates else None
        finish_reason = getattr(finish, "name", None) or (str(finish) if finish else None)
        return AIResponse(
            content=content,
            model=getattr(response, "model_version", None) or model,
            provider="gemini",
            usage=usage,
            finish_reason=finish_reason,
            raw={
                "usage_metadata": {
                    "prompt_token_count": getattr(meta, "prompt_token_count", None),
                    "candidates_token_count": getattr(meta, "candidates_token_count", None),
                    "total_token_count": getattr(meta, "total_token_count", None),
                } if meta else {},
            },
        )

    async def complete(self, request: AIRequest) -> AIResponse:
        if not self.api_key:
            raise AIValidationError("AI_API_KEY is required for Gemini")
        if not request.messages:
            raise AIValidationError("messages must not be empty")

        model = (request.model or self.model).strip()
        if not model:
            raise AIValidationError("AI_MODEL is required for Gemini")

        system_instruction, contents = self._contents(request)
        if not contents:
            raise AIValidationError("At least one user or assistant message is required")

        config = self._config(request, system_instruction)
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            try:
                client = genai.Client(
                    api_key=self.api_key,
                    http_options=types.HttpOptions(timeout=int(self.timeout * 1000)),
                )
                async with client.aio as async_client:
                    response = await async_client.models.generate_content(
                        model=model,
                        contents=contents,
                        config=config,
                    )
                return self._parse(response, model)
            except (TimeoutError, asyncio.TimeoutError) as exc:
                last_error = AITimeoutError("Gemini request timed out")
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise last_error from exc
            except AIProviderError:
                raise
            except Exception as exc:
                code = getattr(exc, "code", None)
                retryable = code in (408, 429, 500, 502, 503, 504) or code is None
                detail = getattr(exc, "message", None) or type(exc).__name__
                detail = str(detail).replace(self.api_key, "[redacted]")[:400]
                last_error = AIProviderError(
                    f"Gemini request failed: {detail}",
                    status_code=code if isinstance(code, int) else None,
                    retryable=retryable,
                )
                if retryable and attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise last_error from exc

        raise last_error or AIProviderError("Gemini request failed")

    async def health(self) -> Dict[str, Any]:
        try:
            client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=int(min(10.0, self.timeout) * 1000)),
            )
            async with client.aio as async_client:
                await async_client.models.get(model=self.model)
            return {
                "ok": True,
                "provider": self.name,
                "model": self.model,
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": self.name,
                "model": self.model,
                "error": type(exc).__name__,
            }
