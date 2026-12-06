"""Application settings.

All configuration comes from environment variables (CLAUDE.md: "Config through
environment variables only"). `.env.example` lists every variable with a dev value.
"""

from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The dev secret shipped in .env.example. Production must override it.
DEV_JWT_SECRET = "dev-only-change-me-0123456789abcdef"  # noqa: S105 (known dev value)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # App
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # Storage. The defaults are "local mode" (no Docker): SQLite file + no Redis
    # (background jobs run in-process). Docker Compose sets PostgreSQL + Redis URLs.
    database_url: str = "sqlite:///./data/local.db"
    redis_url: str = ""
    # Where uploaded files and generated reports are kept (encrypted at rest, TTL).
    storage_dir: str = "./data/storage"

    # Auth
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = False
    login_rate_limit: str = "10/minute"

    # AI: "mock" (default, offline) or "claude" (needs the [claude] extra + credentials).
    llm_provider: str = "mock"
    llm_model: str = "mock-1"
    llm_max_retries: int = 2
    embedding_provider: str = "mock"
    embedding_dim: int = 1024

    # GR ingestion (SPEC F15). URL fetch is refused unless the host is listed here
    # (comma-separated). MahaDBT / myScheme / DigiLocker are always refused (rule 8).
    ingest_allowed_hosts: str = ""
    ingest_max_mb: int = 20
    # OCR for scanned PDF pages: "auto" (RapidOCR if installed), "rapidocr", "none".
    ocr_engine: str = "auto"

    # Email
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "no-reply@edi.local"

    @property
    def ingest_allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.ingest_allowed_hosts.split(",") if h.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def _refuse_dev_secret_in_production(self) -> "Settings":
        if self.app_env == "production" and self.jwt_secret == DEV_JWT_SECRET:
            raise ValueError("JWT_SECRET must be changed for production")
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true in production")
        return self


@lru_cache
def get_settings() -> Settings:
    """Settings are read once and cached. Tests call `get_settings.cache_clear()`."""
    return Settings()
