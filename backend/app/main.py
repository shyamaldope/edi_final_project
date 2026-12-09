"""FastAPI application factory. Run with: uvicorn app.main:app"""

from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api import (
    admin,
    admin_jobs,
    applications,
    areas,
    assistant,
    auth,
    digilocker,
    documents,
    health,
    ingest,
    institute,
    intake,
    monitoring,
    notifications,
    operator,
    privacy,
    results,
    review,
    schemes,
)
from app.core.config import get_settings
from app.core.pii import install_logging
from app.core.rate_limit import limiter
from app.digilocker import mock_server


def create_app() -> FastAPI:
    settings = get_settings()
    install_logging(settings.log_level)  # Aadhaar masking on every log line

    app = FastAPI(title="Scheme Eligibility Assistant API", version="0.1.0")

    app.state.limiter = limiter
    # slowapi's handler is typed for its own exception class, which Starlette's
    # signature does not express; it is correct at runtime.
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,  # needed for the refresh-token cookie
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Response:
        """Basic hardening headers on every response (docs/SECURITY.md)."""
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")  # no MIME guessing
        response.headers.setdefault("X-Frame-Options", "DENY")  # no clickjacking via iframes
        # never send our URLs (they can hold an OAuth code) to other sites
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(areas.router)
    app.include_router(schemes.router)
    app.include_router(ingest.router)
    app.include_router(review.router)
    app.include_router(documents.router)
    app.include_router(results.router)
    app.include_router(assistant.router)
    app.include_router(institute.router)
    app.include_router(notifications.router)
    app.include_router(operator.router)
    app.include_router(digilocker.router)
    app.include_router(admin_jobs.router)
    app.include_router(monitoring.router)
    app.include_router(applications.router)
    app.include_router(intake.router)
    app.include_router(privacy.router)
    if settings.digilocker_mode == "mock":
        app.include_router(mock_server.router)  # MOCK DigiLocker, synthetic data only
    return app


app = create_app()
