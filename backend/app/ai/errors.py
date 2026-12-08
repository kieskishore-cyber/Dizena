"""Centralised AI error types."""
from __future__ import annotations


class AIError(Exception):
    """Base AI infrastructure error."""

    def __init__(self, message: str, *, code: str = "ai_error", retryable: bool = False):
        super().__init__(message)
        self.message = message
        self.code = code
        self.retryable = retryable


class AIConfigError(AIError):
    """Provider not configured or misconfigured. Not retryable."""

    def __init__(self, message: str):
        super().__init__(message, code="ai_not_configured", retryable=False)


class AIProviderError(AIError):
    """Upstream provider returned an error."""

    def __init__(self, message: str, *, status_code: int | None = None, retryable: bool = False):
        super().__init__(message, code="ai_provider_error", retryable=retryable)
        self.status_code = status_code


class AITimeoutError(AIError):
    def __init__(self, message: str = "AI provider request timed out"):
        super().__init__(message, code="ai_timeout", retryable=True)


class AIValidationError(AIError):
    def __init__(self, message: str):
        super().__init__(message, code="ai_validation", retryable=False)
