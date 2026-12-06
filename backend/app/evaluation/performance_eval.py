"""Performance + 1000-scheme scale test (SPEC §13 metric 10).

Measured in-process on this machine (no network, mock mode):
  - one eligibility check = rule engine over all published schemes for one profile;
  - what-if = two checks (before/after) on a simulated copy of the profile;
  - scale: the same with 1000 generated synthetic schemes (no code changes, only data);
  - time per document: taken from the document-extraction evaluation (real offline OCR).
Numbers depend on the machine; the README of the results says which one was used.
"""

import importlib.util
import json
import platform
import statistics
import time
from datetime import date
from typing import Any

from app.evaluation import EvalResult, md_table
from app.evaluation.engine_eval import PROFILES
from app.results.whatif import WhatIfRequest, what_if
from app.rules.dsl import SchemeDSL
from app.rules.engine import evaluate_all
from app.rules.profile import DocumentState, Profile
from app.schemes.catalog import DATA_DIR, SYNTHETIC_DIR, load_scheme_files

ROOT = DATA_DIR.parents[1]
RAW = ROOT / "docs" / "eval_results"
WHAT_IF = WhatIfRequest(
    values={"annual_family_income": 200000},
    fix_issues=["wrong_financial_year:income_certificate"],
)


def _scale_schemes(n: int) -> list[SchemeDSL]:
    """Build n schemes with the generator script (same code as `--scale 1000`)."""
    path = ROOT / "scripts" / "generate_synthetic_schemes.py"
    spec = importlib.util.spec_from_file_location("generate_synthetic_schemes", path)
    assert spec and spec.loader  # noqa: S101 (script is part of the repo)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [SchemeDSL.model_validate(d) for d in module.scale_variants(n)]


def _profiles() -> list[tuple[Profile, date]]:
    out = []
    for line in PROFILES.read_text("utf-8").splitlines():
        row = json.loads(line)
        docs = [DocumentState.model_validate(d) for d in row["documents"]]
        out.append((Profile.from_plain(row["values"], docs), date.fromisoformat(row["as_of"])))
    return out


def _timed(fn: Any, runs: list[Any]) -> dict[str, float]:
    """Mean / p95 / max in milliseconds of fn(item) for every item."""
    times = []
    for item in runs:
        started = time.perf_counter()
        fn(item)
        times.append((time.perf_counter() - started) * 1000)
    times.sort()
    return {
        "mean_ms": round(statistics.mean(times), 2),
        "p95_ms": round(times[int(0.95 * (len(times) - 1))], 2),
        "max_ms": round(times[-1], 2),
        "runs": len(times),
    }


def run(scale: int = 1000) -> EvalResult:
    schemes = load_scheme_files(SYNTHETIC_DIR)
    profiles = _profiles()

    check = _timed(lambda p: evaluate_all(schemes, p[0], p[1]), profiles)
    whatif = _timed(lambda p: what_if(schemes, p[0], WHAT_IF, p[1]), profiles)

    started = time.perf_counter()
    many = _scale_schemes(scale)
    load_ms = round((time.perf_counter() - started) * 1000, 1)
    sample = profiles[:20]
    check_scale = _timed(lambda p: evaluate_all(many, p[0], p[1]), sample)
    whatif_scale = _timed(lambda p: what_if(many, p[0], WHAT_IF, p[1]), sample)

    doc_file = RAW / "doc_extraction.json"
    per_doc = (
        json.loads(doc_file.read_text("utf-8")).get("mean_seconds_per_doc")
        if doc_file.exists()
        else None
    )

    def row(name: str, n: int, t: dict[str, float]) -> list[Any]:
        return [name, n, t["runs"], t["mean_ms"], t["p95_ms"], t["max_ms"]]

    md = (
        md_table(
            ["Operation", "Schemes", "Runs", "Mean (ms)", "p95 (ms)", "Max (ms)"],
            [
                row("Eligibility check (all schemes, one student)", len(schemes), check),
                row("What-if (before + after)", len(schemes), whatif),
                row("Eligibility check, scale test", scale, check_scale),
                row("What-if, scale test", scale, whatif_scale),
            ],
        )
        + f"\n\nLoading + validating {scale} generated scheme DSLs: {load_ms} ms. "
        "Adding schemes needed **no code change** (only data).\n\n"
        + (
            f"Document reading (quality check + offline OCR + classification + extraction): "
            f"**{per_doc:.1f} s per document** on average (from the document-extraction run).\n\n"
            if per_doc is not None
            else ""
        )
        + "College dashboard with 200 synthetic students: under 2 s (test "
        "`test_dashboard_200_students_under_2_seconds`; about 10 ms in the API).\n\n"
        f"Machine: {platform.system()} {platform.release()}, Python {platform.python_version()}, "
        f"{platform.processor() or platform.machine()}. LLM cost per user: 0 in mock mode; with a "
        "real provider every call's tokens are stored in `llm_calls` (prompt, model, tokens), so "
        "the cost per user can be summed from that table."
    )
    return EvalResult(
        name="performance",
        title="Performance and 1000-scheme scale test",
        markdown=md,
        data={
            "schemes": len(schemes),
            "check": check,
            "what_if": whatif,
            "scale_schemes": scale,
            "scale_load_ms": load_ms,
            "check_scale": check_scale,
            "what_if_scale": whatif_scale,
            "seconds_per_document": per_doc,
            "machine": platform.platform(),
        },
    )


if __name__ == "__main__":
    print(run().markdown)
