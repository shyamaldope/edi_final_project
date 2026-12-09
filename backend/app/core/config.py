"""Application settings.

All configuration comes from environment variables (CLAUDE.md: "Config through
environment variables only"). `.env.example` lists every variable with a dev value.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"

# The dev secret shipped in .env.example. Production must override it.
# Fernet key for encrypting uploaded documents at rest. Dev/test only; production must
# set its own (generate with: python -c "from cryptography.fernet import Fernet;
# print(Fernet.generate_key().decode())").
DEV_STORAGE_KEY = "ZGV2LW9ubHktc3RvcmFnZS1rZXktY2hhbmdlLW1lISE="
DEV_JWT_SECRET = "dev-only-change-me-0123456789abcdef"  # noqa: S105 (known dev value)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", str(_BACKEND_ENV)), extra="ignore")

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
    storage_key: str = DEV_STORAGE_KEY

    # Citizen documents (SPEC F1, §9): size limit and how long the encrypted original
    # image is kept (the extracted, masked fields stay until the user deletes them).
    doc_max_mb: int = 5
    doc_raw_ttl_hours: int = 24  # SPEC §9 default
    # Upload pack limits (F13). Check the portal's current limits before real use.
    pack_max_kb: int = 500
    pack_max_side: int = 1600
    # Aadhaar Secure QR (SPEC F5): public key/certificate that signs the QR. The
    # default is OUR TEST key (synthetic demo only); real cards need UIDAI's
    # certificate here. Production refuses a TEST key.
    secure_qr_cert_path: str = "./data/test_keys/secure_qr_TEST_public.pem"

    # Auth
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = False
    login_rate_limit: str = "10/minute"
    # Made-up demo/test schemes never reach students in real use. Tests and the old
    # synthetic demo turn this on explicitly (INCLUDE_SYNTHETIC_SCHEMES=true).
    include_synthetic_schemes: bool = False

    # AI: "mock" (default, offline) or "claude" (needs the [claude] extra + credentials).
    llm_provider: str = "mock"
    llm_model: str = "mock-1"
    llm_max_retries: int = 2
    # Gemini (Google AI). The key is read ONLY from the environment / git-ignored .env and
    # is never logged, returned by the API or sent to the frontend (SecretStr hides it).
    gemini_api_key: SecretStr = SecretStr("")
    # gemini-2.5-flash is closed to new API keys (HTTP 404, checked 2026-12-07). 3.5 Flash-Lite
    # read the synthetic Marathi certificate correctly in ~5 s; 3.5 Flash took 47-115 s.
    gemini_model: str = "gemini-3.5-flash-lite"
    # thinkingConfig.thinkingLevel sent to Gemini ("" = the model's default).
    gemini_thinking: str = "low"
    gemini_timeout_s: float = 60.0
    # Document reading: "local" (OCR + rules, offline, default) or "gemini". Gemini is used
    # only when the key is set AND the student gave the "ai_cloud" consent; otherwise, and on
    # any Gemini error, the local reader is used. Gemini never decides eligibility.
    doc_ai_provider: Literal["local", "gemini"] = "local"
    # Send the page image to Gemini (needed for Marathi/Devanagari scans, which the local OCR
    # cannot read). Aadhaar cards are never sent as images; Aadhaar numbers found by OCR on
    # other pages are blacked out before sending.
    doc_ai_vision: bool = True
    # Gemini data-use tier (journey v2 J1, app/llm/gemini_gate.py). "off" (default): no
    # student's data goes to Gemini. "free_demo": only synthetic demo accounts
    # (@demo.test / @example.test), because on Google's free tier inputs may be used to
    # improve products and read by human reviewers. "paid": real students, still only with
    # the "ai_cloud" consent and a confirmed age of 18 or over.
    gemini_tier: Literal["off", "free_demo", "paid"] = "off"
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
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    mail_from: str = "no-reply@edi.local"
    # console (default: log + in-memory outbox, no network) | smtp
    notifier: str = "console"

    # Institutions / CSC operator mode (SPEC F14)
    operator_session_minutes: int = 60  # walk-in data is deleted after this at the latest
    frontend_url: str = "http://localhost:5173"  # where browser redirects land

    # DigiLocker (SPEC F18): "mock" = the local MOCK server in this app (synthetic
    # documents), "real" = partner credentials from API Setu (never set in this repo),
    # "off". Real mode needs the base URL and credentials below.
    digilocker_mode: str = "mock"
    digilocker_base_url: str = ""  # empty in mock mode = this API's /api/mock-digilocker
    digilocker_client_id: str = ""
    digilocker_client_secret: str = ""
    api_internal_url: str = "http://localhost:8000"  # how the API reaches itself (mock)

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
        if self.app_env == "production" and self.storage_key == DEV_STORAGE_KEY:
            raise ValueError("STORAGE_KEY must be changed for production")
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true in production")
        if self.app_env == "production" and "TEST" in self.secure_qr_cert_path:
            raise ValueError("SECURE_QR_CERT_PATH must point to UIDAI's certificate in production")
        return self


@lru_cache
def get_settings() -> Settings:
    """Settings are read once and cached. Tests call `get_settings.cache_clear()`."""
    return Settings()
