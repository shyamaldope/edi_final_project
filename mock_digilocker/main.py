"""Mock DigiLocker server (SPEC F18).

Phase 0: only a health endpoint, so the service exists in Docker Compose.
Phase 8 adds the spec-compliant OAuth consent flow and synthetic issuer documents.
Everything served here is synthetic and labelled MOCK.
"""

from fastapi import FastAPI

app = FastAPI(title="MOCK DigiLocker (synthetic, not the real service)")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "mock-digilocker", "label": "MOCK"}
