"""Validation catch rate (SPEC §13 metric 5): planted mistakes vs the 7 layers.

Data: backend/eval/corrupted_rules.jsonl (204 synthetic schemes, one planted mistake
each, from scripts/generate_corrupted_rules.py). Layer 4 gets the GR text; layer 5
gets an independent second extraction of the GR (the offline pattern extractor).

* caught  = any flag (error or warning) on the bad rule, or a scheme-level error
* blocked = an ERROR on the bad rule or the scheme (publishing is refused)
Ablation: the same run with one layer removed, to show what each layer adds.
False alarms: the same layers on the 8 clean synthetic schemes.
"""

import json
from collections import Counter, defaultdict
from functools import cache
from typing import Any

from app.evaluation import EvalResult, md_table, pct
from app.ingestion.chunking import chunk_pages
from app.ingestion.extraction import default_client, extract_rules
from app.ingestion.parsing import parse_text
from app.schemes.catalog import DATA_DIR, SYNTHETIC_DIR
from app.validation.keys import RuleKey, rule_key
from app.validation.layers import LAYERS, ValidationReport, validate_scheme

DATASET = DATA_DIR.parent / "eval" / "corrupted_rules.jsonl"


@cache
def gr_text(scheme_id: str) -> str:
    gr = json.loads((DATA_DIR / "synthetic_grs" / f"gr_{scheme_id}.json").read_text("utf-8"))
    return "\f".join("\n".join(page) for page in gr["pages"])


@cache
def second_extraction(scheme_id: str) -> tuple[RuleKey, ...]:
    chunks = chunk_pages(parse_text(gr_text(scheme_id).encode()))
    extraction = extract_rules(chunks, scheme_id, default_client())
    return tuple(rule_key(c.field, c.op, c.value, c.negated) for c in extraction.conditions)


def check(scheme: dict[str, Any], layers: tuple[str, ...] = LAYERS) -> ValidationReport:
    sid = scheme["scheme_id"]
    return validate_scheme(
        scheme,
        source_text=gr_text(sid).replace("\f", "\n"),
        second_extraction=list(second_extraction(sid)),
        layers=layers,
    )


def outcome(report: ValidationReport, bad_rule: str) -> tuple[bool, bool, set[str]]:
    mine = [f for f in report.flags if f.rule_id == bad_rule]
    scheme_errors = [f for f in report.flags if f.rule_id == "scheme" and f.severity == "error"]
    caught = bool(mine or scheme_errors)
    blocked = any(f.severity == "error" for f in mine) or bool(scheme_errors)
    return caught, blocked, {f.layer for f in mine + scheme_errors}


def run() -> EvalResult:
    rows = [json.loads(line) for line in DATASET.read_text("utf-8").splitlines()]
    by_type: dict[str, Counter[str]] = defaultdict(Counter)
    layer_hits: Counter[str] = Counter()
    caught_all = blocked_all = 0
    for row in rows:
        caught, blocked, layers = outcome(check(row["scheme"]), row["bad_rule_id"])
        c = by_type[row["corruption"]]
        c["n"] += 1
        c["caught"] += caught
        c["blocked"] += blocked
        caught_all += caught
        blocked_all += blocked
        for layer in layers:
            layer_hits[layer] += 1
            c[layer] += 1

    ablation = {}
    for removed in LAYERS:
        kept = tuple(layer for layer in LAYERS if layer != removed)
        n_caught = sum(outcome(check(r["scheme"], kept), r["bad_rule_id"])[0] for r in rows)
        ablation[removed] = n_caught / len(rows)

    clean = [json.loads(p.read_text("utf-8")) for p in sorted(SYNTHETIC_DIR.glob("*.json"))]
    clean_reports = [check(s) for s in clean]
    clean_rules = sum(len(r.rule_confidence) for r in clean_reports)
    false_errors = sum(len(r.errors) for r in clean_reports)
    false_warns = sum(len(r.flags) - len(r.errors) for r in clean_reports)

    n = len(rows)
    type_rows = [
        [
            t,
            c["n"],
            pct(c["caught"] / c["n"]),
            pct(c["blocked"] / c["n"]),
            ", ".join(f"{layer} {c[layer]}" for layer in LAYERS if c[layer]) or "-",
        ]
        for t, c in sorted(by_type.items())
    ]
    layer_rows = [
        [
            layer,
            layer_hits[layer],
            pct(layer_hits[layer] / n),
            pct(ablation[layer]),
            pct(caught_all / n - ablation[layer]),
        ]
        for layer in LAYERS
    ]
    md = (
        f"Planted mistakes: **{n}** (one per scheme). Caught by at least one layer: "
        f"**{pct(caught_all / n)}**. Blocked from publishing (error): **{pct(blocked_all / n)}**. "
        f"Clean schemes: {false_errors} false errors and {false_warns} warnings on "
        f"{clean_rules} correct rules.\n\n"
        + md_table(["Mistake type", "N", "Caught", "Blocked", "Flagged by (count)"], type_rows)
        + "\n\nPer layer (caught alone) and ablation (catch rate with the layer removed):\n\n"
        + md_table(
            ["Layer", "Catches", "Share", "Catch rate without it", "Unique value"], layer_rows
        )
        + "\n\nLayer 5 compares with a second extraction by the offline pattern extractor; "
        "with a real LLM it would be a second LLM run."
    )
    return EvalResult(
        name="validation",
        title="Validation layers vs planted rule mistakes",
        markdown=md,
        data={
            "n": n,
            "caught_rate": caught_all / n,
            "blocked_rate": blocked_all / n,
            "by_type": {k: dict(v) for k, v in by_type.items()},
            "per_layer": dict(layer_hits),
            "ablation": ablation,
            "clean_false_errors": false_errors,
            "clean_warnings": false_warns,
            "clean_rules": clean_rules,
        },
    )
