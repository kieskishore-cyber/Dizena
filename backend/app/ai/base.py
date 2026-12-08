"""AI provider interface and shared request/response models."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class AIMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class AIRequest(BaseModel):
    messages: List[AIMessage]
    model: Optional[str] = None
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    response_format: Optional[Dict[str, Any]] = None  # e.g. {"type": "json_object"}
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AIUsage(BaseModel):
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


class AIResponse(BaseModel):
    content: str
    model: str
    provider: str
    usage: Optional[AIUsage] = None
    finish_reason: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None


class AIProvider(ABC):
    """Provider-independent interface. Implementations must not invent content."""

    name: str = "base"

    @abstractmethod
    async def complete(self, request: AIRequest) -> AIResponse:
        """Call the upstream model and return validated content."""

    @abstractmethod
    async def health(self) -> Dict[str, Any]:
        """Lightweight check that the provider endpoint is reachable."""
