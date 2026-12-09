"""Conversational Voice/Text-to-Application Intake API (students only)."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.applications.service import WorkflowError
from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.intake.service import (
    IntakePlan,
    IntakeValidationError,
    ParseResponse,
    confirm_answers,
    intake_plan,
    parse_utterance,
)
from app.intake.summary import PlainSummary, plain_summary
from app.models import Role, User

router = APIRouter(prefix="/api/intake", tags=["intake"])
student = require_roles(Role.STUDENT)


def _skipped(skip: str | None) -> list[str]:
    return [f for f in (skip or "").split(",") if f][:100]


@router.get("/next", response_model=IntakePlan)
def get_intake_plan(
    scheme_id: str | None = None,
    skip: str | None = Query(default=None, max_length=2000),
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> IntakePlan:
    """`skip` = comma-separated fields the student answered "I don't know / later"."""
    try:
        return intake_plan(db, user.id, scheme_id, skipped=_skipped(skip))
    except WorkflowError as exc:
        code = 404 if exc.code == "scheme_not_found" else 409
        raise HTTPException(code, {"code": exc.code}) from exc


class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    language: str = Field(default="en", pattern="^(en|mr|hi)$")
    target_field: str | None = None
    scheme_id: str | None = None


@router.post("/parse", response_model=ParseResponse)
def parse_intake(
    body: ParseIn,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> ParseResponse:
    return parse_utterance(
        db,
        user.id,
        body.text,
        language=body.language,
        target_field=body.target_field,
        scheme_id=body.scheme_id,
    )


class ConfirmIn(BaseModel):
    answers: dict[str, Any]
    scheme_id: str | None = None
    stated_age: int | None = Field(default=None, ge=0, le=120)
    skipped: list[str] = Field(default=[], max_length=100)


@router.post("/confirm")
def confirm_intake(
    body: ConfirmIn,
    request: Request,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        result = confirm_answers(
            db,
            user.id,
            body.answers,
            scheme_id=body.scheme_id,
            stated_age=body.stated_age,
            skipped=body.skipped,
        )
    except IntakeValidationError as exc:
        db.rollback()
        raise HTTPException(
            422, {"code": "invalid_answers", "errors": [e.model_dump() for e in exc.errors]}
        ) from exc
    except WorkflowError as exc:
        db.rollback()
        raise HTTPException(422, {"code": exc.code}) from exc

    record(
        db,
        "intake.confirm",
        actor_user_id=user.id,
        target=body.scheme_id or "profile",
        details={"fields": result["saved_fields"]},
        request=request,
    )
    db.commit()
    return result


@router.get("/summary", response_model=PlainSummary)
def get_summary(user: User = Depends(student), db: Session = Depends(get_db)) -> PlainSummary:
    """Eligible / Not eligible / Need information, in plain words (regroups the engine's
    results; decides nothing itself)."""
    return plain_summary(db, user.id)
