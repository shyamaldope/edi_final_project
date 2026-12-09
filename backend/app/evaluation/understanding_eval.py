"""J6, section 9 rows 1 and 2: does it understand students, and does it catch
impossible input?

Datasets (hand-labelled by meaning, SYNTHETIC, backend/eval/journey/):
  understanding.jsonl  66 statements: 22 English, 18 Marathi, 16 Hindi, 10 mixed.
                       Each is run TYPED (as written) and SPOKEN (as browser speech
                       recognition returns it: lower case, no punctuation).
  impossible.jsonl     30 impossible or conflicting statements.

Mode: the deterministic offline parser only. Gemini mode is NOT measured here: it needs
real Gemini calls, which `make eval` never makes (rule 7). The run stops if any parse
reports another mode.

Measures, per field and overall:
  * correct  = the candidate value equals the label
  * wrong    = a candidate with a different value, or a field the student did not say
  * missed   = a labelled field with no candidate
  * saved    = rows saved by parsing alone (must be 0: nothing is saved before the
               student confirms the chips)
For impossible input: "caught" = a clarifying question, or the value is shown as
invalid (the chip cannot be confirmed). Nothing may be saved either way.
"""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.evaluation import EvalResult, md_table, pct
from app.evaluation.journey_db import new_student, scratch_db
from app.intake import service as intake
from app.models import ProfileAnswer

DATA = Path(__file__).resolve().parents[2] / "eval" / "journey"
# degree_name is shown on the chip but is a display name, not a rule field: not scored.
NOT_SCORED = {"degree_name"}


def spoken(text: str) -> str:
    """What browser speech recognition returns: lower case, no punctuation. A decimal
    point inside a number stays ("1.5 lakh"): recognisers write numbers as digits."""
    no_punct = re.sub(r"[,;:!?।()]|\.(?!\d)|(?<!\d)\.", " ", text)
    return re.sub(r"\s+", " ", no_punct).strip().lower()


def _load(name: str) -> list[dict[str, Any]]:
    lines = (DATA / name).read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, int | float) and isinstance(b, int | float) and not isinstance(a, bool):
        return float(a) == float(b)
    return bool(a == b)


def run() -> EvalResult:  # noqa: PLR0914, PLR0915
    db = scratch_db()
    user = new_student(db, "understanding")
    items = _load("understanding.jsonl")

    def saved_rows() -> int:
        return db.scalar(select(func.count()).select_from(ProfileAnswer)) or 0

    per_field: dict[str, Counter[str]] = defaultdict(Counter)
    by_mode_lang: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    failures: list[dict[str, Any]] = []
    for item in items:
        for how, text in (("typed", item["text"]), ("spoken", spoken(item["text"]))):
            parsed = intake.parse_utterance(db, user.id, text)
            if parsed.mode != "deterministic":
                raise RuntimeError(f"unexpected mode {parsed.mode}: J6 eval is offline only")
            got = {c.field: c.value for c in parsed.candidates if c.field not in NOT_SCORED}
            expect = item["expect"]
            tally = by_mode_lang[(how, item["lang"])]
            tally["statements"] += 1
            wrong_here: list[str] = []
            for field, value in expect.items():
                if field not in got:
                    per_field[field]["missed"] += 1
                    tally["missed"] += 1
                    wrong_here.append(f"{field}: missed")
                elif _same(got[field], value):
                    per_field[field]["correct"] += 1
                    tally["correct"] += 1
                else:
                    per_field[field]["wrong"] += 1
                    tally["wrong"] += 1
                    wrong_here.append(f"{field}: {got[field]!r} (said {value!r})")
            for field in got.keys() - expect.keys():
                per_field[field]["wrong"] += 1
                tally["wrong"] += 1
                wrong_here.append(f"{field}: {got[field]!r} (not said)")
            if not wrong_here:
                tally["all_right"] += 1
            else:
                failures.append({"id": item["id"], "as": how, "problems": wrong_here})
    saved_after_understanding = saved_rows()

    impossible = _load("impossible.jsonl")
    caught_by_kind: dict[str, Counter[str]] = defaultdict(Counter)
    missed_impossible: list[dict[str, Any]] = []
    for item in impossible:
        parsed = intake.parse_utterance(db, user.id, item["text"])
        codes = [c.code for c in parsed.clarifications]
        invalid = [c.field for c in parsed.candidates if not c.valid]
        caught = bool(codes or invalid)
        caught_by_kind[item["kind"]]["total"] += 1
        caught_by_kind[item["kind"]]["caught"] += int(caught)
        if not caught:
            missed_impossible.append(
                {
                    "id": item["id"],
                    "text": item["text"],
                    "candidates": {c.field: c.value for c in parsed.candidates},
                }
            )
    saved_total = saved_rows()
    db.close()

    def totals(keys: list[tuple[str, str]]) -> Counter[str]:
        out: Counter[str] = Counter()
        for k in keys:
            out.update(by_mode_lang[k])
        return out

    langs = ["en", "mr", "hi", "mixed"]
    rows = []
    for how in ("typed", "spoken"):
        for lang in [*langs, "all"]:
            t = totals([(how, x) for x in (langs if lang == "all" else [lang])])
            labelled = t["correct"] + t["missed"]
            label = f"**{how}, all**" if lang == "all" else f"{how}, {lang}"
            rows.append(
                [
                    label,
                    t["statements"],
                    f"{t['correct']}/{labelled} ({pct(t['correct'] / labelled)})",
                    t["wrong"],
                    t["missed"],
                    f"{t['all_right']}/{t['statements']}",
                ]
            )
    field_rows = []
    for field in sorted(per_field):
        c = per_field[field]
        n = c["correct"] + c["missed"]
        field_rows.append(
            [
                field,
                n,
                f"{c['correct']} ({pct(c['correct'] / n) if n else '-'})",
                c["wrong"],
                c["missed"],
            ]
        )
    imp_rows = [[kind, f"{c['caught']}/{c['total']}"] for kind, c in sorted(caught_by_kind.items())]
    caught_all = sum(c["caught"] for c in caught_by_kind.values())

    md = (
        "Deterministic offline parser (Gemini mode not measured: it needs real API calls). "
        f"{len(items)} hand-labelled statements, each typed and as speech recognition "
        "returns it (lower case, no punctuation; simulated, not a real microphone).\n\n"
        + md_table(
            [
                "Input",
                "Statements",
                "Labelled fields found right",
                "Wrong values",
                "Missed",
                "Statements fully right",
            ],
            rows,
        )
        + f"\n\nRows saved by understanding alone: **{saved_after_understanding}** "
        "(nothing is saved until the student confirms the chips; a wrong value shows as a "
        "chip the student can correct, so wrong SAVED values stay 0).\n\n"
        "Per field (typed and spoken together):\n\n"
        + md_table(["Field", "Times said", "Found right", "Wrong", "Missed"], field_rows)
        + f"\n\n**Impossible or conflicting input: {caught_all}/{len(impossible)} caught** "
        f"(a clarifying question or an invalid chip). Rows saved: **{saved_total}**.\n\n"
        + md_table(["Kind", "Caught"], imp_rows)
        + (
            "\n\nNot caught:\n\n"
            + "\n".join(
                f"- `{m['id']}` \"{m['text']}\" -> {m['candidates']}" for m in missed_impossible
            )
            if missed_impossible
            else ""
        )
        + (
            f"\n\nStatements not fully right ({len(failures)}, first 25):\n\n"
            + "\n".join(
                f"- `{f['id']}` {f['as']}: " + "; ".join(f["problems"]) for f in failures[:25]
            )
            if failures
            else ""
        )
    )
    return EvalResult(
        name="understanding",
        title="J6: understanding students and catching impossible input (section 9, rows 1-2)",
        markdown=md,
        data={
            "statements": len(items),
            "by_mode_language": {f"{k[0]}/{k[1]}": dict(v) for k, v in by_mode_lang.items()},
            "per_field": {k: dict(v) for k, v in per_field.items()},
            "saved_by_understanding": saved_after_understanding,
            "impossible": {k: dict(v) for k, v in caught_by_kind.items()},
            "impossible_caught": caught_all,
            "impossible_total": len(impossible),
            "impossible_missed": missed_impossible,
            "saved_total": saved_total,
            "failures": failures,
        },
    )
