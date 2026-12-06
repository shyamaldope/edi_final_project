"""Health endpoint and configuration safety checks."""

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.core.config import DEV_JWT_SECRET, Settings, get_settings
from app.jobs.celery_app import ping


def test_health_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] is True
    assert body["llm_provider"] == "mock"
    # True with Redis (Docker/CI), None in local mode without Redis.
    expected_redis = True if get_settings().redis_url else None
    assert body["redis"] is expected_redis


def test_health_reports_unreachable_redis(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")  # nothing listens on port 1
    get_settings.cache_clear()
    try:
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json()["redis"] is False
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


OTHER_KEY = Fernet.generate_key().decode()


def test_production_refuses_dev_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(app_env="production", jwt_secret=DEV_JWT_SECRET, cookie_secure=True)


def test_production_requires_secure_cookie() -> None:
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        Settings(
            app_env="production", jwt_secret="x" * 40, storage_key=OTHER_KEY, cookie_secure=False
        )


def test_production_refuses_dev_storage_key() -> None:
    """Uploaded documents must not be encrypted with the key published in the repo."""
    with pytest.raises(ValueError, match="STORAGE_KEY"):
        Settings(app_env="production", jwt_secret="x" * 40, cookie_secure=True)
    Settings(
        app_env="production",
        jwt_secret="x" * 40,
        storage_key=OTHER_KEY,
        cookie_secure=True,
        secure_qr_cert_path="/run/secrets/uidai_secure_qr.cer",
    )


def test_production_refuses_test_qr_key() -> None:
    """Our TEST QR key must never be trusted in production (SPEC F5)."""
    with pytest.raises(ValueError, match="SECURE_QR_CERT_PATH"):
        Settings(
            app_env="production", jwt_secret="x" * 40, storage_key=OTHER_KEY, cookie_secure=True
        )


def test_celery_ping_task_runs_locally() -> None:
    assert ping.apply().get() == "pong"
