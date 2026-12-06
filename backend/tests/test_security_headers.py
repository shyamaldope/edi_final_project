"""Hardening headers added in Phase 9 (docs/SECURITY.md)."""

from fastapi.testclient import TestClient


def test_security_headers_on_every_response(client: TestClient) -> None:
    for path in ("/health", "/api/does-not-exist"):
        headers = client.get(path).headers
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Referrer-Policy"] == "no-referrer"
