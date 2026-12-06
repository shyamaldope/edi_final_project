"""Name matching evaluation (SPEC §13) on backend/eval/name_pairs.csv.

160 synthetic pairs, labelled "same" person (written differently: case, word order,
initials, Marathi script, titles, OCR typos, a left-out middle name, spellings) or
"different" person (another first name, a sibling, another surname, look-alikes).

Positive class = "same person". A method says "same" when:
* exact baseline: the two strings are identical;
* normalised baseline: same lower-case words in any order (no titles, no script);
* our matcher: verdict "match" or "minor" (minor = same person, but warn the user).
  "major" = different person -> the checker raises a failing mismatch.

Also a threshold curve for a plain fuzzy score (rapidfuzz token_sort_ratio on the
phonetic keys) to show why one threshold alone is not enough.

Honest note: the matcher's rules and thresholds were tuned on this same set, so the
numbers are optimistic; a held-out set of real (consented) pairs is future work.
"""

import csv
from collections import Counter, defaultdict
from pathlib import Path

from rapidfuzz import fuzz

from app.consistency.names import compare_names, normalise_name
from app.evaluation import EvalResult, md_table, pct

DATA = Path(__file__).resolve().parents[2] / "eval" / "name_pairs.csv"


def load_pairs() -> list[dict[str, str]]:
    with DATA.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def prf(pred: list[bool], truth: list[bool]) -> tuple[float, float, float, float]:
    tp = sum(p and t for p, t in zip(pred, truth, strict=True))
    fp = sum(p and not t for p, t in zip(pred, truth, strict=True))
    fn = sum(t and not p for p, t in zip(pred, truth, strict=True))
    acc = sum(p == t for p, t in zip(pred, truth, strict=True)) / len(truth)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1, acc


def run() -> EvalResult:
    pairs = load_pairs()
    truth = [p["label"] == "same" for p in pairs]
    exact = [p["name_a"] == p["name_b"] for p in pairs]
    normal = [
        sorted(p["name_a"].lower().split()) == sorted(p["name_b"].lower().split()) for p in pairs
    ]
    verdicts = [compare_names(p["name_a"], p["name_b"]) for p in pairs]
    ours = [v.verdict != "major" for v in verdicts]

    methods = {"Exact string": exact, "Lower-case, any word order": normal, "Our matcher": ours}
    rows = []
    data: dict[str, object] = {"pairs": len(pairs), "same": sum(truth)}
    for label, pred in methods.items():
        p, r, f, a = prf(pred, truth)
        rows.append([label, f"{p:.3f}", f"{r:.3f}", f"{f:.3f}", pct(a)])
        data[label] = {"precision": p, "recall": r, "f1": f, "accuracy": a}

    # Verdicts per kind of variation.
    by_kind: dict[str, Counter[str]] = defaultdict(Counter)
    label_of = {}
    for pair, v in zip(pairs, verdicts, strict=True):
        by_kind[pair["kind"]][v.verdict] += 1
        label_of[pair["kind"]] = pair["label"]
    kind_rows = [
        [k, label_of[k], str(c["match"]), str(c["minor"]), str(c["major"])]
        for k, c in sorted(by_kind.items(), key=lambda kv: (label_of[kv[0]], kv[0]))
    ]

    # One fuzzy threshold on its own.
    scores = [
        fuzz.token_sort_ratio(
            " ".join(normalise_name(p["name_a"])), " ".join(normalise_name(p["name_b"]))
        )
        for p in pairs
    ]
    curve = []
    for threshold in (60, 70, 80, 85, 90, 95):
        p, r, f, a = prf([s >= threshold for s in scores], truth)
        curve.append([str(threshold), f"{p:.3f}", f"{r:.3f}", f"{f:.3f}", pct(a)])
    data["threshold_curve"] = curve

    errors = [
        {"a": p["name_a"], "b": p["name_b"], "label": p["label"], "verdict": v.verdict}
        for p, v, t, o in zip(pairs, verdicts, truth, ours, strict=True)
        if t != o
    ]
    data["errors"] = errors
    md = (
        f"Pairs: **{len(pairs)}** ({sum(truth)} same person, {len(pairs) - sum(truth)} "
        'different). Positive class = same person; our matcher says "same" for verdict '
        "match or minor (minor = warn).\n\n"
        + md_table(["Method", "Precision", "Recall", "F1", "Accuracy"], rows)
        + "\n\nVerdicts by kind of variation:\n\n"
        + md_table(["Kind", "Truth", "match", "minor (warn)", "major (fail)"], kind_rows)
        + "\n\nA single fuzzy threshold (token_sort_ratio on phonetic keys) instead:\n\n"
        + md_table(["Threshold", "Precision", "Recall", "F1", "Accuracy"], curve)
        + '\n\nA single threshold cannot separate "Ramesh/Mahesh Sachin Bhosale" (brothers) '
        "from an OCR typo, so the matcher also compares word by word. **Caveat:** the rules and "
        "thresholds were tuned on this same synthetic set, so these numbers are optimistic. "
        "One pair (Chavan / Chauhan) was taken out of the set: they are usually different "
        "surnames, so labelling them the same person was wrong."
    )
    return EvalResult("name_matching", "Name matching (synthetic pairs)", md, data)
