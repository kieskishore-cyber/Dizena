"""Environment-based configuration (Pydantic Settings v2)."""
from __future__ import annotations
from functools import lru_cache
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = "DIZENA"
    app_env: str = "development"
    debug: bool = True
    secret_key: str = Field(default="dev-only-secret-change-before-production-32c", min_length=16)
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000,http://localhost:5500,http://127.0.0.1:5500,null"
    session_cookie_name: str = "dizena_session"
    session_max_age_days: int = Field(default=30, ge=1, le=365)
    database_url: str = "sqlite+aiosqlite:///./dizena.db"
    # Text AI provider: gemini | openai | ollama
    ai_provider: str = ""
    ai_api_key: str = ""
    ai_model: str = "gemini-3.5-flash-lite"
    ai_base_url: str = ""
    ai_timeout_seconds: float = Field(default=90.0, ge=5.0, le=600.0)
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    ai_temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    ai_max_tokens: int = Field(default=4096, ge=256, le=128000)
    # Gemini image generation uses the same server-side AI_API_KEY.
    ai_image_generation_enabled: bool = True
    ai_image_model: str = "gemini-3.1-flash-image"
    ai_image_size: str = "1K"
    ai_image_timeout_seconds: float = Field(default=180.0, ge=15.0, le=600.0)
    storage_root: str = "storage"
    max_upload_bytes: int = Field(default=8 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    max_html_bytes: int = Field(default=2 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    url_fetch_timeout_seconds: float = Field(default=12.0, ge=2.0, le=60.0)
    url_fetch_max_redirects: int = Field(default=3, ge=0, le=5)
    research_provider: str = ""
    research_api_key: str = ""
    research_base_url: str = ""

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def session_max_age_seconds(self) -> int:
        return self.session_max_age_days * 86400

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def ai_configured(self) -> bool:
        provider = (self.ai_provider or "").strip().lower()
        if provider not in {"gemini", "openai", "ollama"}:
            return False
        if not (self.ai_model or "").strip():
            return False
        if provider in {"gemini", "openai"}:
            return bool((self.ai_api_key or "").strip())
        return True

    def resolved_ai_base_url(self) -> str:
        if (self.ai_base_url or "").strip():
            return self.ai_base_url.rstrip("/")
        provider = (self.ai_provider or "").strip().lower()
        if provider == "openai":
            return "https://api.openai.com/v1"
        if provider == "ollama":
            return "http://127.0.0.1:11434/v1"
        return ""

@lru_cache
def get_settings() -> Settings:
    return Settings()
