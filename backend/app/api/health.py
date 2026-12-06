"""Health check: is the API up, and can it reach its database and Redis?

Docker Compose uses this for the `api` container's healthcheck.
`redis` is null in local mode (REDIS_URL empty: jobs run in-process).
"""

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from redis import Redis
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: str
    database: bool
    redis: bool | None
    llm_provider: str


def _redis_ok() -> bool | None:
    url = get_settings().redis_url
    if not url:
        return None  # not configured (local mode)
    try:
        return bool(Redis.from_url(url, socket_connect_timeout=2).ping())
    except Exception:  # any connection problem means "not ok"
        return False


@router.get("/health", response_model=Health)
def health(response: Response, db: Session = Depends(get_db)) -> Health:
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    redis_ok = _redis_ok()
    ok = db_ok and redis_ok is not False
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Health(
        status="ok" if ok else "degraded",
        database=db_ok,
        redis=redis_ok,
        llm_provider=get_settings().llm_provider,
    )
