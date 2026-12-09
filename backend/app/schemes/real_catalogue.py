"""Publish the real, source-verified schemes from backend/data/real_schemes/.

Safe to run again and again:
  * a scheme whose live version already has the same rules is left alone;
  * a changed file becomes a NEW version (the old one is archived, never overwritten),
    so the history of every official change is kept;
  * a file that is not `verification.status == "verified"` is stored as a draft for
    review and never published (versioning.publish refuses it anyway).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.rules.dsl import SchemeDSL
from app.schemes.catalog import REAL_DIR, load_scheme_files
from app.schemes.versioning import create_version, latest_version, publish

# Keys that change on every publish and must not count as a change of the scheme itself.
_VOLATILE = {"status", "version", "reviewed_by", "reviewed_at"}


# Verification keys added later (J1 owner sign-off). While empty they are not a change, so
# adding the fields does not create a new version of every stored scheme.
_OPTIONAL_VERIFICATION = ("reviewed_by", "reviewed_on")


def comparable(dsl: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in dsl.items() if k not in _VOLATILE}
    verification = out.get("verification")
    if isinstance(verification, dict):
        out["verification"] = {
            k: v for k, v in verification.items() if not (k in _OPTIONAL_VERIFICATION and v is None)
        }
    return out


@dataclass
class LoadReport:
    published: list[str] = field(default_factory=list)  # new or changed, now live
    unchanged: list[str] = field(default_factory=list)
    drafts: list[str] = field(default_factory=list)  # not verified: kept for review


def load_real_schemes(db: Session, schemes: list[SchemeDSL] | None = None) -> LoadReport:
    report = LoadReport()
    for dsl in schemes if schemes is not None else load_scheme_files(REAL_DIR):
        current = latest_version(db, dsl.scheme_id)
        new = dsl.model_dump(mode="json", by_alias=True)
        if current is not None and comparable(current.dsl) == comparable(new):
            report.unchanged.append(dsl.scheme_id)
            continue
        if dsl.verification.status != "verified":
            create_version(db, dsl, status="needs_review", notes="real scheme: not yet verified")
            report.drafts.append(dsl.scheme_id)
            continue
        row = create_version(db, dsl, status="approved", notes="real scheme from official source")
        publish(db, row, reviewer_id=None, reviewer_name="official source import")
        report.published.append(dsl.scheme_id)
    db.flush()
    return report
