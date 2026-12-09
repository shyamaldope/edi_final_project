"""Make the blank "hand-filled correct form" sheets for the researched schemes (J4).

For each researched, published scheme this picks the first synthetic persona
(backend/data/real_scheme_cases.yaml) for whom the scheme is still possible, and
writes backend/tests/hand_filled/<scheme_id>.yaml with:
  * the persona's answers (the only facts you may use),
  * every field of the scheme's application form, with an empty expected value.

The owner fills in each expected value by hand from the facts and the official form
(not from the app), then sets filled_by and filled_on. The test
tests/test_application_draft.py compares the app's draft with the filled sheet; until
then it reports "NOT TESTED".

A sheet that has filled_by set is never overwritten.

Run (from the repo root, mock mode, no network):
    backend/.venv/Scripts/python.exe scripts/make_hand_fill_sheets.py
"""

import secrets
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import app.models  # noqa: E402,F401  (registers the tables)
from app.applications import service as app_service  # noqa: E402
from app.applications.form_maps import load_form_maps  # noqa: E402
from app.intake import service as intake  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.models.base import Base  # noqa: E402
from app.results.service import student_results  # noqa: E402
from app.schemes.real_catalogue import load_real_schemes  # noqa: E402

OUT = BACKEND / "tests" / "hand_filled"
CASES = yaml.safe_load((BACKEND / "data" / "real_scheme_cases.yaml").read_text(encoding="utf-8"))
STUDENT_NAME = "Synthetic Student"


def persona_values(persona: dict[str, Any]) -> dict[str, Any]:
    """Same as tests/test_conversation.py::_persona_values."""
    values = {**CASES["base"], **persona["profile"]}
    for name in persona.get("drop", []):
        values.pop(name, None)
    if "has_disability" not in values and "disability_percentage" in values:
        values["has_disability"] = bool(values["disability_percentage"])
    if "passed_hsc" not in values and "hsc_percentage" in values:
        values["passed_hsc"] = True
    return values


def researched() -> list[str]:
    return [m for m, body in load_form_maps().items() if body.base]


def main() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(engine)()
    load_real_schemes(db)
    OUT.mkdir(parents=True, exist_ok=True)
    todo = set(researched())
    for n, persona in enumerate(CASES["personas"]):
        if not todo:
            break
        values = persona_values(persona)
        user = User(
            email=f"handfill{n}@example.test",
            full_name=STUDENT_NAME,
            role=Role.STUDENT,
            password_hash=secrets.token_hex(16),  # never used to log in
        )
        db.add(user)
        db.flush()
        intake.confirm_answers(db, user.id, values)
        res = student_results(db, user.id, date.today())
        for r in res.results:
            if r.scheme_id not in todo or r.scheme_id in res.not_relevant:
                continue
            if r.status == "NOT_ELIGIBLE":
                continue
            todo.discard(r.scheme_id)
            path = OUT / f"{r.scheme_id}.yaml"
            if path.exists():
                old = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                if old.get("filled_by"):
                    print(f"kept (already filled): {path.name}")
                    continue
            ws = app_service.workspace(db, user.id, r.scheme_id)
            expected = {f.form_key: None for s in ws.sections for f in s.fields}
            sheet = {
                "scheme_id": r.scheme_id,
                "persona": persona["id"],
                "student_name": STUDENT_NAME,
                "student_email": user.email,
                "filled_by": None,
                "filled_on": None,
                "student_facts": values,
                "expected": expected,
                "never_has_a_value": [p.form_key for p in ws.portal_only],
            }
            header = (
                "# Hand-filled correct form (J4). Fill in by hand, NOT from the app.\n"
                "# Use only student_facts (what this synthetic student told us; no document"
                " is confirmed).\n"
                "# For each field under expected: the value the correct application form"
                " should have,\n"
                "# or the word missing if the facts do not give it. Yes/no as true/false.\n"
                "# Then set filled_by (your name) and filled_on (date). The test compares"
                " the app's draft.\n"
            )
            path.write_text(
                header + yaml.safe_dump(sheet, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )
            print(f"wrote {path.relative_to(ROOT)} (persona {persona['id']})")
    for sid in sorted(todo):
        print(f"no persona makes {sid} possible: no sheet")


if __name__ == "__main__":
    main()
