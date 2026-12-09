"""Summarise the J6 user study record sheet (docs/user_study/PROTOCOL.md).

    backend/.venv/Scripts/python.exe scripts/user_study_report.py \
        docs/user_study/results/record_sheet.csv

Writes docs/user_study/RESULTS.md. Reads only the anonymous record sheet (participant
codes, no names). Raw sheets live in docs/user_study/results/, which git ignores.

SUS scoring (Brooke, 1996): odd items score (answer - 1), even items (5 - answer); the
sum times 2.5 gives 0 to 100 per participant. About 68 is average.
"""

import csv
import sys
from pathlib import Path
from statistics import mean, median
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "user_study" / "RESULTS.md"


def sus_score(row: dict[str, str]) -> float | None:
    """0-100, or None when any of the 10 answers is missing or not 1-5."""
    total = 0
    for i in range(1, 11):
        raw = (row.get(f"sus{i}") or "").strip()
        if raw not in {"1", "2", "3", "4", "5"}:
            return None
        answer = int(raw)
        total += (answer - 1) if i % 2 == 1 else (5 - answer)
    return total * 2.5


def _yes(value: str | None) -> bool:
    return (value or "").strip().lower() in {"yes", "y", "1", "true"}


def _seconds(values: list[str]) -> list[float]:
    return [float(v) for v in values if v.strip()]


def _span(values: list[float]) -> str:
    if not values:
        return "no data"
    return (
        f"median {median(values) / 60:.1f} min "
        f"(range {min(values) / 60:.1f} to {max(values) / 60:.1f}, n={len(values)})"
    )


def summarise(rows: list[dict[str, str]]) -> dict[str, Any]:
    sus = [s for s in (sus_score(r) for r in rows) if s is not None]
    trust = {
        f"trust{i}": [int(r[f"trust{i}"]) for r in rows if (r.get(f"trust{i}") or "").strip()]
        for i in (1, 2, 3)
    }
    voice: dict[str, list[bool]] = {}
    for r in rows:
        lang = (r.get("voice_language") or "").strip()
        if lang and (r.get("voice_worked") or "").strip():
            voice.setdefault(lang, []).append(_yes(r["voice_worked"]))
    return {
        "participants": len(rows),
        "languages": sorted({r["language"] for r in rows}),
        "sus": sus,
        "t1": _seconds([r["t1_seconds"] for r in rows]),
        "t3": _seconds([r["t3_seconds"] for r in rows if _yes(r.get("t3_finished"))]),
        "t3_finished": sum(1 for r in rows if _yes(r.get("t3_finished"))),
        "next_step": sum(1 for r in rows if _yes(r.get("t2_next_step_correct"))),
        "helped": sum(int(r["helped"] or 0) for r in rows),
        "trust": trust,
        "voice": voice,
        "problems": [
            (r["participant"], p.strip())
            for r in rows
            for p in r["problems"].split(";")
            if p.strip()
        ],
        "wording": [
            (r["participant"], r["language"], w.strip())
            for r in rows
            for w in r["wording"].split(";")
            if w.strip()
        ],
    }


def to_markdown(s: dict[str, Any]) -> str:
    n = s["participants"]
    sus = s["sus"]
    lines = [
        "# User study results (J6)",
        "",
        f"Participants: **{n}** (languages: {', '.join(s['languages'])}). Each played a "
        "SYNTHETIC persona card. With so few people these are indications, not statistics.",
        "",
        "| Measure | Result |",
        "|---|---|",
        f"| Time to know eligibility (task 1) | {_span(s['t1'])} |",
        f"| Could say the next step (task 2) | {s['next_step']}/{n} |",
        f"| Prepared an application (task 3) | {s['t3_finished']}/{n}; {_span(s['t3'])} |",
        f"| Times the observer had to help | {s['helped']} |",
        "| SUS (0-100, ~68 is average) | "
        + (f"mean {mean(sus):.1f}, median {median(sus):.1f} (n={len(sus)})" if sus else "no data")
        + " |",
    ]
    for key, label in (
        ("trust1", "Understood why each result (1-5)"),
        ("trust2", "Would trust the list to start a real application (1-5)"),
        ("trust3", "Knew what to do next (1-5)"),
    ):
        values = s["trust"][key]
        lines.append(
            f"| {label} | "
            + (f"mean {mean(values):.1f} (n={len(values)})" if values else "no data")
            + " |"
        )
    for lang, worked in sorted(s["voice"].items()):
        lines.append(f"| Voice worked, {lang} | {sum(worked)}/{len(worked)} |")
    lines += ["", "## Problems students hit", ""]
    lines += [f"- {p}: {text}" for p, text in s["problems"]] or ["- none recorded"]
    lines += ["", "## Wording problems (fix in the i18n files)", ""]
    lines += [f"- {p} ({lang}): {text}" for p, lang, text in s["wording"]] or ["- none recorded"]
    lines += ["", "Pre-check only. Final verification by the government authority.", ""]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    with Path(argv[1]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        print("The record sheet has no rows yet.")
        return 1
    OUT.write_text(to_markdown(summarise(rows)), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(rows)} participants)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
