"""J6, section 9 rows 5 to 8: the audit, documents asked, the draft, autofill safety.

audit      the J1 audit over every published real scheme, run twice: every finding
           must be reproducible (same findings both times); every education-level rule
           must carry a source quote.
documents  for every reference persona (full profile confirmed): each document the
           results ask for belongs to a scheme that is relevant and not NOT_ELIGIBLE.
draft      every published scheme on the synthetic personas: it reaches a draft; no
           field holds an unconfirmed value; no field is marked verified without a
           source; the hand-filled comparison runs only for sheets the owner filled.
autofill   the recordings fill only the MOCK portal, never a sensitive field, and only
           fields of the scheme's own form map. (The in-page behaviour is measured by
           frontend/src/test/autofill.test.ts and e2e/autofill.spec.ts.)
"""

from datetime import date
from pathlib import Path
from typing import Any

import yaml

from app.applications import service as app_service
from app.applications.autofill import FILLABLE_STATUSES, NEVER_RECORDED, load_recordings
from app.applications.form_maps import BASE_FOR_PORTAL, load_form_maps
from app.evaluation import EvalResult, md_table
from app.evaluation.conversation_eval import CASES_FILE, persona_values
from app.evaluation.journey_db import new_student, scratch_db
from app.intake import service as intake
from app.results.service import student_results
from app.rules.dsl import iter_conditions
from app.schemes.audit import audit_all
from app.schemes.catalog import REAL_DIR, load_scheme_files
from app.schemes.versioning import published_schemes

HAND_FILLED = Path(__file__).resolve().parents[2] / "tests" / "hand_filled"


def _audit() -> dict[str, Any]:
    schemes = load_scheme_files(REAL_DIR)
    first, second = audit_all(schemes), audit_all(schemes)
    same = [(a.scheme_id, [f.model_dump() for f in a.findings]) for a in first.schemes] == [
        (b.scheme_id, [f.model_dump() for f in b.findings]) for b in second.schemes
    ]
    level_rules = without_quote = 0
    for s in schemes:
        if s.synthetic:
            continue
        for cond in iter_conditions(s.criteria):
            if cond.field == "course_level":
                level_rules += 1
                if not (cond.source and cond.source.quote):
                    without_quote += 1
    findings = sum(len(a.findings) for a in first.schemes)
    return {
        "schemes": len(first.schemes),
        "findings": findings,
        "counts": first.counts,
        "reproducible": same,
        "level_rules": level_rules,
        "level_rules_without_quote": without_quote,
    }


def _documents_and_drafts(cases: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:  # noqa: PLR0914
    db = scratch_db()
    as_of = date.today()
    requested = bad_requests = 0
    bad: list[str] = []
    todo = {s.scheme_id for s in published_schemes(db)}
    total_schemes = len(todo)
    drafts = fields = filled = unconfirmed = 0
    for n, persona in enumerate(cases["personas"]):
        user = new_student(db, f"docs{n}")
        intake.confirm_answers(db, user.id, persona_values(cases, persona))
        res = student_results(db, user.id, as_of)
        status = {r.scheme_id: r.status for r in res.results}
        for item in res.roadmap:
            if item.code != "missing_document":
                continue
            requested += 1
            wrong = [
                sid
                for sid in item.affected_schemes
                if sid in res.not_relevant or status[sid] == "NOT_ELIGIBLE"
            ]
            if wrong:
                bad_requests += 1
                bad.append(f"{persona['id']}: {item.document_type} for {wrong}")
        possible = [
            r.scheme_id
            for r in res.results
            if r.scheme_id not in res.not_relevant and r.status != "NOT_ELIGIBLE"
        ]
        for sid in [s for s in possible if s in todo]:
            todo.discard(sid)
            ws = app_service.workspace(db, user.id, sid, as_of)
            drafts += 1
            for section in ws.sections:
                for f in section.fields:
                    fields += 1
                    if f.value is not None:
                        filled += 1
                        if f.value_status not in FILLABLE_STATUSES:
                            unconfirmed += 1
    db.close()
    unsourced = sum(
        1
        for body in load_form_maps().values()
        for f in body.fields
        if f.verification != "unknown" and not (f.source_url and f.basis)
    )
    sheets = sorted(HAND_FILLED.glob("*.yaml"))
    filled_sheets = [
        p.stem for p in sheets if yaml.safe_load(p.read_text("utf-8")).get("filled_by")
    ]
    return (
        {"requested": requested, "for_impossible_schemes": bad_requests, "examples": bad[:10]},
        {
            "published": total_schemes,
            "reached_a_draft": drafts,
            "never_reached": sorted(todo),
            "fields": fields,
            "filled_from_confirmed_values": filled,
            "unconfirmed_values": unconfirmed,
            "verified_without_source": unsourced,
            "hand_fill_sheets": len(sheets),
            "hand_fill_sheets_filled": filled_sheets,
        },
    )


def _autofill() -> dict[str, Any]:
    pages = load_recordings()
    maps = load_form_maps()
    sensitive = outside_map = 0
    for page in pages:
        keys = {f.form_key for f in page.fields}
        sensitive += len(keys & NEVER_RECORDED)
        # A shared profile page may hold its portal's base map; a scheme page its own map.
        map_id = page.scheme_id or BASE_FOR_PORTAL[page.portal]
        allowed = {f.key for f in maps[map_id].fields} if map_id in maps else set()
        outside_map += len(keys - allowed)
    return {
        "pages": len(pages),
        "mock_pages": sum(1 for p in pages if p.mock),
        "real_pages": sum(1 for p in pages if not p.mock),
        "recorded_fields": sum(len(p.fields) for p in pages),
        "sensitive_recorded": sensitive,
        "outside_its_map": outside_map,
    }


def run() -> EvalResult:
    cases = yaml.safe_load(CASES_FILE.read_text("utf-8"))
    audit = _audit()
    documents, draft = _documents_and_drafts(cases)
    autofill = _autofill()
    top = sorted(audit["counts"].items(), key=lambda kv: -kv[1])
    sheets = draft["hand_fill_sheets_filled"]
    md = md_table(
        ["Question (section 9)", "Result"],
        [
            [
                "Is the audit useful?",
                f"{audit['schemes']} schemes, {audit['findings']} findings; reproducible: "
                f"**{'yes' if audit['reproducible'] else 'NO'}**. Education-level rules: "
                f"{audit['level_rules']}, without a quote: "
                f"**{audit['level_rules_without_quote']}**. "
                "Most common: " + ", ".join(f"{k} {v}" for k, v in top[:4]),
            ],
            [
                "Are documents asked sensibly?",
                f"{documents['requested']} document requests over "
                f"{len(cases['personas'])} personas; "
                f"for a scheme the student cannot get: **{documents['for_impossible_schemes']}**",
            ],
            [
                "Is the draft right?",
                f"{draft['reached_a_draft']}/{draft['published']} published schemes reach a "
                "draft on the reference personas"
                + (f" (not: {', '.join(draft['never_reached'])})" if draft["never_reached"] else "")
                + "; "
                f"{draft['filled_from_confirmed_values']} of {draft['fields']} fields filled, "
                f"unconfirmed values: **{draft['unconfirmed_values']}**; marked verified without "
                f"a source: **{draft['verified_without_source']}**. Hand-filled comparison: "
                + (
                    f"{len(sheets)}/{draft['hand_fill_sheets']} sheets filled ({', '.join(sheets)})"
                    if sheets
                    else f"**NOT MEASURED** (0/{draft['hand_fill_sheets']} sheets filled "
                    "by the owner yet)"
                ),
            ],
            [
                "Is autofill safe?",
                f"{autofill['pages']} recorded pages ({autofill['mock_pages']} MOCK, "
                f"{autofill['real_pages']} real), {autofill['recorded_fields']} fields; sensitive "
                f"fields recorded: **{autofill['sensitive_recorded']}**; outside the scheme's form "
                f"map: **{autofill['outside_its_map']}**. In-page: see the autofill tests.",
            ],
        ],
    )
    return EvalResult(
        name="journey_checks",
        title="J6: audit, documents, draft and autofill (section 9, rows 5-8)",
        markdown=md,
        data={"audit": audit, "documents": documents, "draft": draft, "autofill": autofill},
    )
