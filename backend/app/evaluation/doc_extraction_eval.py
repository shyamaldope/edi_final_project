"""Document extraction evaluation (SPEC §13 metric 1) on backend/eval/docs_synthetic/.

For every synthetic certificate: quality gate -> preprocess -> real offline OCR
(RapidOCR) -> classify -> extract -> compare with the true values in labels.jsonl.

Reported: field accuracy (exact, after normalisation), CER on text fields,
classification accuracy, all by document type and by image condition; the quality
gate (bad photos rejected, good ones accepted); share of fields with a box; time.

Honest note: in mock mode the "LLM" path is the regex finder behind the LLM
interface, so "OCR + LLM" and "OCR + regex" give the same numbers here. A real
model (LLM_PROVIDER=claude) can be compared with the same code.
"""

import json
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from rapidfuzz.distance import Levenshtein

from app.documents.extract import extract_document
from app.documents.ocr import ocr_image
from app.documents.preprocess import preprocess
from app.documents.quality import check_quality, decode_image
from app.evaluation import EvalResult, md_table, pct
from app.ingestion.parsing import ocr_available

DATA = Path(__file__).resolve().parents[2] / "eval" / "docs_synthetic"
TEXT_FIELDS = {"name", "father_name", "district", "caste"}


def load_labels() -> list[dict[str, Any]]:
    lines = (DATA / "labels.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def cer(truth: str, got: str | None) -> float:
    """Character error rate: edits needed / length of the true text."""
    return Levenshtein.distance(truth, got or "") / max(len(truth), 1)


class Tally:
    def __init__(self) -> None:
        self.ok = 0
        self.n = 0

    def add(self, good: bool) -> None:
        self.ok += int(good)
        self.n += 1

    @property
    def rate(self) -> float:
        return self.ok / self.n if self.n else 0.0

    def cell(self) -> str:
        return f"{pct(self.rate)} ({self.ok}/{self.n})" if self.n else "-"


def run() -> EvalResult:
    if not ocr_available():
        return EvalResult(
            "doc_extraction",
            "Document extraction (synthetic set)",
            '_Skipped: OCR not installed (`pip install -e ".[ml]"`)._',
            {"skipped": True},
        )
    labels = load_labels()
    fields_all, cls_all, boxes = Tally(), Tally(), Tally()
    fields_by_type: dict[str, Tally] = defaultdict(Tally)
    fields_by_cond: dict[str, Tally] = defaultdict(Tally)
    cls_by_cond: dict[str, Tally] = defaultdict(Tally)
    per_field: dict[str, Tally] = defaultdict(Tally)
    cers: list[float] = []
    gate = {"bad_rejected": 0, "bad_total": 0, "good_rejected": 0, "good_total": 0}
    warned = 0
    seconds: list[float] = []
    errors: list[dict[str, Any]] = []

    for row in labels:
        image = decode_image((DATA / row["file"]).read_bytes())
        report = check_quality(image)
        key = "bad" if row["expect_reject"] else "good"
        gate[f"{key}_total"] += 1
        gate[f"{key}_rejected"] += int(not report.ok)
        if row["expect_reject"] or not report.ok:
            continue  # a rejected photo is never read (the user retakes it)
        warned += int(bool(report.issues))

        started = time.perf_counter()
        cleaned, _ = preprocess(image)
        result = extract_document([ocr_image(cleaned)])
        seconds.append(time.perf_counter() - started)

        cond, dtype = row["condition"], row["doc_type"]
        type_ok = result.doc_type == dtype
        cls_all.add(type_ok)
        cls_by_cond[cond].add(type_ok)
        got = {f.name: f for f in result.fields}
        for name, truth in row["fields"].items():
            value = got[name].value if name in got else None
            good = value == truth
            for tally in (fields_all, fields_by_type[dtype], fields_by_cond[cond], per_field[name]):
                tally.add(good)
            if name in TEXT_FIELDS:
                cers.append(cer(str(truth), None if value is None else str(value)))
            if name in got:
                boxes.add(got[name].bbox is not None)
            if not good:
                errors.append({"doc": row["id"], "field": name, "truth": truth, "got": value})

    mean_cer = sum(cers) / len(cers) if cers else 0.0
    mean_s = sum(seconds) / len(seconds) if seconds else 0.0
    md = (
        f"Synthetic documents read: **{cls_all.n}** (+{gate['bad_total']} that must be "
        f"rejected). Field accuracy (exact, after normalisation): **{fields_all.cell()}**. "
        f"Mean CER on names/district/caste: **{mean_cer:.3f}**. Classification: "
        f"**{cls_all.cell()}**. Fields with a box on the image: **{boxes.cell()}**. "
        f"Mean time per document (preprocess + OCR + extract, CPU): **{mean_s:.1f} s**.\n\n"
        f"Quality gate: bad photos rejected {gate['bad_rejected']}/{gate['bad_total']}; "
        f"good photos wrongly rejected {gate['good_rejected']}/{gate['good_total']}; "
        f"{warned} accepted with a warning.\n\n"
        + md_table(
            ["Image condition", "Field accuracy", "Classification"],
            [[c, fields_by_cond[c].cell(), cls_by_cond[c].cell()] for c in sorted(fields_by_cond)],
        )
        + "\n\n"
        + md_table(
            ["Document type", "Field accuracy"],
            [[t, fields_by_type[t].cell()] for t in sorted(fields_by_type)],
        )
        + "\n\n"
        + md_table(["Field", "Accuracy"], [[f, per_field[f].cell()] for f in sorted(per_field)])
        + "\n\nMock mode: the LLM path is the regex finder behind the LLM interface, so OCR+LLM "
        "equals OCR+regex here. Errors are OCR misreads (e.g. `Kamble` -> `Kambile`, `/` read as "
        "`1` in a date, which is then left empty rather than guessed). RapidOCR reads Latin "
        "script only, so the Marathi title lines are not used."
    )
    return EvalResult(
        name="doc_extraction",
        title="Document extraction (synthetic set, real offline OCR)",
        markdown=md,
        data={
            "documents": cls_all.n,
            "field_accuracy": fields_all.rate,
            "mean_cer_text_fields": mean_cer,
            "classification_accuracy": cls_all.rate,
            "box_coverage": boxes.rate,
            "by_condition": {c: t.rate for c, t in fields_by_cond.items()},
            "by_type": {t: v.rate for t, v in fields_by_type.items()},
            "per_field": {f: t.rate for f, t in per_field.items()},
            "quality_gate": gate,
            "accepted_with_warning": warned,
            "mean_seconds_per_doc": mean_s,
            "errors": errors,
        },
    )
