"""J6, section 9 rows 3 and 4: does it ask less, and is the decision the engine's?

Every reference persona (backend/data/real_scheme_cases.yaml: 143 personas, 196
expectations, covering every published real scheme) talks to the app: one opening
sentence, then one question at a time, answered from the persona ("I don't know" when the
persona has no value). This is the same walk as tests/test_conversation.py, but it
RECORDS instead of stopping at the first problem, and it counts.

Per persona:
  questions   questions the conversation asked (+1 for the opening sentence)
  form        questions the profile form shows the same student (profile_form, with the
              full profile saved): the old way, every relevant field on one page
  repeated    a field asked twice (must be 0)
  irrelevant  a field asked that no scheme still relevant to the student uses (must be 0;
              academic details for the application form are asked on purpose, not counted)
  same        for every scheme shown, the result equals the engine on the full profile
"""

from datetime import date
from statistics import mean, median
from typing import Any

import yaml

from app.evaluation import EvalResult, md_table, pct
from app.evaluation.journey_db import new_student, scratch_db
from app.intake import service as intake
from app.profile.onboarding import ACADEMIC_DETAILS, GATES, _needed_by, profile_form
from app.profile.relevance import relevant_schemes
from app.results.service import student_results
from app.rules.engine import evaluate_scheme
from app.rules.profile import Profile
from app.schemes.catalog import DATA_DIR, REAL_DIR, load_scheme_files

CASES_FILE = DATA_DIR / "real_scheme_cases.yaml"
LEVEL_WORDS = {
    "hsc": "junior college",
    "iti": "ITI",
    "diploma": "diploma",
    "ug": "undergraduate",
    "pg": "postgraduate",
    "phd": "PhD",
    "ssc": "SSC",
    "pre_matric": "pre matric",
}


def persona_values(cases: dict[str, Any], persona: dict[str, Any]) -> dict[str, Any]:
    values = {**cases["base"], **persona["profile"]}
    for name in persona.get("drop", []):
        values.pop(name, None)
    if "has_disability" not in values and "disability_percentage" in values:
        values["has_disability"] = bool(values["disability_percentage"])
    if "passed_hsc" not in values and "hsc_percentage" in values:
        values["passed_hsc"] = True
    return values


def opening(values: dict[str, Any]) -> str:
    """A first sentence a student might say, built from the persona."""
    parts = []
    if values.get("gender") in ("female", "male"):
        parts.append("I am a " + ("girl" if values["gender"] == "female" else "boy"))
    if values.get("course_level") in LEVEL_WORDS:
        parts.append("studying " + LEVEL_WORDS[values["course_level"]])
    if values.get("category"):
        parts.append(f"{values['category']} category")
    income = values.get("annual_family_income")
    if isinstance(income, int) and income >= 1000:
        parts.append(f"family income {income} rupees")
    return ", ".join(parts)


def say(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).replace("_", " ")


def converse(db: Any, user_id: int, values: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Returns (fields asked in order, problems seen)."""
    problems: list[str] = []
    first = intake.parse_utterance(db, user_id, opening(values))
    if first.clarifications:
        problems.append(f"opening asked {[c.code for c in first.clarifications]}")
    chips = {c.field: c.value for c in first.candidates if c.valid}
    for field, value in chips.items():
        if values.get(field) != value:
            problems.append(f"opening chip {field}={value!r}")
    if chips:
        intake.confirm_answers(db, user_id, chips)
    asked: list[str] = []
    skipped: list[str] = []
    plan = intake.intake_plan(db, user_id)
    for _ in range(80):
        if not plan.next_questions:
            break
        field = plan.next_questions[0].field
        asked.append(field)
        if field not in values:
            skipped.append(field)  # "I don't know": nothing saved
            plan.next_questions = plan.next_questions[1:]
            continue
        parsed = intake.parse_utterance(db, user_id, say(values[field]), target_field=field)
        got = {c.field: c.value for c in parsed.candidates if c.valid}
        if got.get(field) != values[field]:
            problems.append(f"answer to {field} understood as {got.get(field)!r}")
            break
        saved = intake.confirm_answers(db, user_id, {field: got[field]}, skipped=skipped)
        plan = intake.IntakePlan.model_validate(saved["plan"])
    return asked, problems


def needed(field: str, values: dict[str, Any], schemes: list[Any], as_of: date) -> bool:
    """Was asking `field` justified, knowing everything else? (see tests/test_conversation)"""
    unknown = {field} | ({GATES[field]} if field in GATES else set())
    partial = {k: v for k, v in values.items() if k not in unknown}
    used = _needed_by(relevant_schemes(schemes, Profile.from_plain(partial), as_of))
    for gate, follow_up in GATES.items():
        if follow_up in used:
            used[gate] = used[follow_up]
    return field in used


def run() -> EvalResult:  # noqa: PLR0914
    cases = yaml.safe_load(CASES_FILE.read_text("utf-8"))
    real = {s.scheme_id: s for s in load_scheme_files(REAL_DIR)}
    db = scratch_db()
    as_of = date.today()
    rows: list[dict[str, Any]] = []
    for n, persona in enumerate(cases["personas"]):
        values = persona_values(cases, persona)
        user = new_student(db, f"persona{n}")
        asked, problems = converse(db, user.id, values)
        repeated = len(asked) - len(set(asked))
        irrelevant = [
            f
            for f in asked
            if f not in ACADEMIC_DETAILS and not needed(f, values, list(real.values()), as_of)
        ]
        results = student_results(db, user.id, as_of)
        shown = [r for r in results.results if r.scheme_id not in results.not_relevant]
        full = Profile.from_plain(values)
        differ = [
            r.scheme_id
            for r in shown
            if r.trace.result != evaluate_scheme(real[r.scheme_id], full, as_of).trace.result
        ]
        form_total = profile_form(db, user.id, as_of).total
        rows.append(
            {
                "id": persona["id"],
                "questions": len(asked) + 1,
                "form": form_total,
                "repeated": repeated,
                "irrelevant": irrelevant,
                "shown": len(shown),
                "differ": differ,
                "problems": problems,
            }
        )
    db.close()

    n = len(rows)
    q = [r["questions"] for r in rows]
    f = [r["form"] for r in rows]
    fewer = sum(1 for r in rows if r["questions"] < r["form"])
    compared = sum(r["shown"] for r in rows)
    n_differ = sum(len(r["differ"]) for r in rows)
    n_repeated = sum(r["repeated"] for r in rows)
    n_irrelevant = sum(len(r["irrelevant"]) for r in rows)
    with_problems = [r for r in rows if r["problems"]]
    md = (
        f"{n} reference personas (every published real scheme), each walked through the "
        "conversation and compared with the profile form for the same student.\n\n"
        + md_table(
            ["Measure", "Result"],
            [
                [
                    "Questions asked (incl. the opening sentence): mean / median / max",
                    f"{mean(q):.1f} / {median(q):.0f} / {max(q)}",
                ],
                [
                    "Profile form questions for the same student: mean / median / max",
                    f"{mean(f):.1f} / {median(f):.0f} / {max(f)}",
                ],
                [
                    "Personas asked fewer questions than the form",
                    f"**{fewer}/{n}** ({pct(fewer / n)})",
                ],
                ["Repeated questions", f"**{n_repeated}**"],
                ["Irrelevant questions", f"**{n_irrelevant}**"],
                ["Scheme results compared with the engine on the full profile", compared],
                ["Results that differ from the engine", f"**{n_differ}**"],
                [
                    "Personas where an answer was misunderstood or the opening asked back",
                    len(with_problems),
                ],
            ],
        )
        + "\n\nThe form counts every field relevant to the student, including academic "
        "details for the application; the conversation asks those too, so both sides "
        "count them."
    )
    return EvalResult(
        name="conversation",
        title="J6: questions asked and decisions through the conversation (section 9, rows 3-4)",
        markdown=md,
        data={
            "personas": n,
            "fewer_than_form": fewer,
            "repeated": n_repeated,
            "irrelevant": n_irrelevant,
            "compared": compared,
            "differ": n_differ,
            "rows": rows,
        },
    )
