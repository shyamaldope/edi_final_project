"""Student results API (SPEC F6-F9, F13). Students only: results are personal."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.consistency.service import user_report
from app.core.audit import record
from app.core.db import get_db
from app.core.deps import require_roles
from app.institutions.readiness import has_documents, save_snapshot, summarize
from app.models import ProfileAnswer, RoadmapStep, Role, User
from app.profile.onboarding import SECTIONS, stale_answers
from app.profile.validation import check_answers
from app.results.pack import build_pack
from app.results.report import build_report
from app.results.service import StudentResults, answers_of, complete_profile, student_results
from app.results.whatif import WhatIfError, WhatIfRequest, WhatIfResult, what_if
from app.rules.registry import load_registry
from app.schemes.versioning import published_schemes

router = APIRouter(prefix="/api", tags=["results"])
student = require_roles(Role.STUDENT)


@router.get("/results", response_model=StudentResults)
def get_results(
    as_of: date | None = None, user: User = Depends(student), db: Session = Depends(get_db)
) -> StudentResults:
    """Every published scheme checked by the rule engine, with the fix-it roadmap.
    Also stores the readiness snapshot an institute may see (if the student shares)."""
    res = student_results(db, user.id, as_of)
    save_snapshot(db, user.id, summarize(res.results, res.roadmap, has_documents(db, user.id)))
    db.commit()
    return res


@router.post("/results/what-if", response_model=WhatIfResult)
def run_what_if(
    body: WhatIfRequest,
    as_of: date | None = None,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> WhatIfResult:
    """Simulation only: nothing is saved (SPEC F8)."""
    today = as_of or date.today()
    profile = complete_profile(user_report(db, user.id, today), answers_of(db, user.id))
    try:
        return what_if(published_schemes(db), profile, body, today)
    except WhatIfError as exc:
        raise HTTPException(422, {"code": str(exc)}) from exc


@router.get("/results/report.pdf")
def report_pdf(
    request: Request,
    lang: str = "en",
    as_of: date | None = None,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> Response:
    results = student_results(db, user.id, as_of)
    pdf = build_report(results, user.full_name, lang if lang in ("en", "mr", "hi") else "en")
    record(db, "report.download", actor_user_id=user.id, request=request)
    db.commit()
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="readiness-report.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/results/upload-pack.zip")
def upload_pack(
    request: Request, user: User = Depends(student), db: Session = Depends(get_db)
) -> Response:
    data = build_pack(db, user.id, student_results(db, user.id))
    record(db, "upload_pack.download", actor_user_id=user.id, request=request)
    db.commit()
    return Response(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="upload-pack.zip"',
            "Cache-Control": "no-store",
        },
    )


# ------------------------------------------------------------------ typed answers


@router.put("/profile/answers", response_model=dict[str, Any])
def put_answers(
    body: dict[str, Any],
    section: str | None = None,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Values the student types for fields no document provides (LOW trust).
    null removes an answer. Only registry fields, checked against the registry."""
    registry = load_registry()
    for name, value in list(body.items()):
        spec = registry.get(name)
        if spec is None or spec.derived_from:
            raise HTTPException(422, {"code": "unknown_field", "field": name})
        checked = value
        if value is not None and spec.type == "date" and isinstance(value, str):
            try:
                checked = date.fromisoformat(value)
            except ValueError:
                checked = value
        if value is not None and not spec.accepts(checked):
            raise HTTPException(422, {"code": "bad_value", "field": name})
        if isinstance(value, str) and spec.type == "string":
            body[name] = value.strip()
    # The whole profile as it would be after this save (document values win, as always).
    today = date.today()
    current = complete_profile(user_report(db, user.id, today), answers_of(db, user.id))
    values = {n: pv.value for n, pv in current.values.items()}
    for name, value in body.items():
        if current.get(name) is None or current.values[name].source.method == "typed":
            values[name] = value
    values = {n: v for n, v in values.items() if v is not None}
    errors = check_answers(body, values, registry, today, SECTIONS.get(section or ""))
    if errors:
        raise HTTPException(
            422, {"code": "invalid_answers", "errors": [e.model_dump() for e in errors]}
        )
    for name, value in body.items():
        db.execute(
            delete(ProfileAnswer).where(
                ProfileAnswer.user_id == user.id, ProfileAnswer.field == name
            )
        )
        if value is not None:
            db.add(ProfileAnswer(user_id=user.id, field=name, value=value))
    # Typed answers that no longer fit (e.g. a stream after switching to school) are removed,
    # so a hidden question can never feed the rule engine.
    typed = [n for n in answers_of(db, user.id) if n not in body]
    stale = stale_answers(typed, values)
    if stale:
        db.execute(
            delete(ProfileAnswer).where(
                ProfileAnswer.user_id == user.id, ProfileAnswer.field.in_(stale)
            )
        )
    db.commit()
    return answers_of(db, user.id)


# ------------------------------------------------------------------ roadmap progress


class StepUpdate(BaseModel):
    key: str
    done: bool


@router.post("/roadmap/steps", response_model=list[str])
def mark_step(
    body: StepUpdate, user: User = Depends(student), db: Session = Depends(get_db)
) -> list[str]:
    """Mark a fix-it step done (or not). Results are recomputed on every request,
    so after the new document is uploaded the step disappears by itself."""
    db.execute(
        delete(RoadmapStep).where(RoadmapStep.user_id == user.id, RoadmapStep.key == body.key)
    )
    if body.done:
        db.add(RoadmapStep(user_id=user.id, key=body.key[:120]))
    db.commit()
    return list(db.scalars(select(RoadmapStep.key).where(RoadmapStep.user_id == user.id)).all())
