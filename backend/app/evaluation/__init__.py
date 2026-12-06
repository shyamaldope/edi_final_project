"""Evaluation code (SPEC §13). Each module exposes `run() -> EvalResult`.

`scripts/evaluate.py --all` runs them, writes raw JSON to docs/eval_results/ and the
tables to docs/EVALUATION.md. All datasets are synthetic, all seeds are fixed.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EvalResult:
    name: str
    title: str
    markdown: str  # tables/text for EVALUATION.md
    data: dict[str, Any] = field(default_factory=dict)  # raw numbers for the JSON file


def md_table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"
