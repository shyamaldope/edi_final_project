"""End-to-end eligibility accuracy: rule engine vs. hand-written oracle (SPEC §13 metric 6).

Dataset: backend/eval/profiles.jsonl (100 profiles x 8 synthetic schemes).
False positives (engine says ELIGIBLE, truth says otherwise) are reported separately,
because telling a student they qualify when they don't is the most harmful error.
"""

import json
from collections import Counter
from datetime import date
from pathlib import Path

from app.evaluation import EvalResult, md_table, pct
from app.rules.engine import evaluate_scheme
from app.rules.profile import DocumentState, Profile
from app.schemes.catalog import DATA_DIR, SYNTHETIC_DIR, load_scheme_files

PROFILES = DATA_DIR.parent / "eval" / "profiles.jsonl"
STATUSES = ["ELIGIBLE", "ELIGIBLE_BUT_DOCUMENT_ISSUES", "NOT_ELIGIBLE", "CANNOT_DECIDE"]


def run(path: Path = PROFILES) -> EvalResult:
    schemes = {s.scheme_id: s for s in load_scheme_files(SYNTHETIC_DIR)}
    confusion: Counter[tuple[str, str]] = Counter()
    mismatches = []
    for line in path.read_text("utf-8").splitlines():
        row = json.loads(line)
        docs = [DocumentState.model_validate(d) for d in row["documents"]]
        profile = Profile.from_plain(row["values"], docs)
        for sid, truth in row["expected"].items():
            got = evaluate_scheme(schemes[sid], profile, date.fromisoformat(row["as_of"])).status
            confusion[(truth, got)] += 1
            if got != truth:
                mismatches.append({"profile": row["id"], "scheme": sid, "truth": truth, "got": got})

    total = sum(confusion.values())
    correct = sum(n for (t, g), n in confusion.items() if t == g)
    false_pos = sum(n for (t, g), n in confusion.items() if g == "ELIGIBLE" and t != "ELIGIBLE")
    rows = [[f"**{t}**", *[confusion[(t, g)] for g in STATUSES]] for t in STATUSES]
    md = (
        f"Pairs evaluated: {total}. Accuracy: **{pct(correct / total)}**. "
        f"False 'ELIGIBLE' answers: **{false_pos}**.\n\n"
        "Confusion matrix (rows = truth from the oracle, columns = engine):\n\n"
        + md_table(["truth \\ engine", *STATUSES], rows)
    )
    if mismatches:
        md += f"\n\nFirst mismatches: {mismatches[:5]}"
    return EvalResult(
        name="engine",
        title="End-to-end eligibility (rule engine vs oracle)",
        markdown=md,
        data={
            "pairs": total,
            "accuracy": correct / total,
            "false_positives": false_pos,
            "confusion": {f"{t}->{g}": n for (t, g), n in confusion.items()},
            "mismatches": mismatches,
        },
    )
