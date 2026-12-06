"""FastAPI application factory. Run with: uvicorn app.main:app"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api import (
    admin,
    areas,
    assistant,
    auth,
    documents,
    health,
    ingest,
    results,
    review,
    schemes,
)
from app.core.config import get_settings
from app.core.pii import install_logging
from app.core.rate_limit import limiter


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
    return app


app = create_app()
