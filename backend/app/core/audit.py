"""Small helper to write audit log rows (SPEC §9)."""

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.pii import mask_aadhaar
from app.models import AuditLog


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def record(
    db: Session,
    action: str,
    *,
    actor_user_id: int | None = None,
    target: str | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    """Add an audit row to the current session. The caller commits.

    `target` is masked as a safety net in case anyone passes text containing an Aadhaar.
    """
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            target=mask_aadhaar(target) if target else None,
            details=details or {},
            ip_address=client_ip(request) if request else None,
        )
    )
