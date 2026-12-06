"""Error detection evaluation (SPEC §13 metric 2) on backend/eval/error_injection/.

Each "set" is one synthetic student's documents. 8 sets are clean; the others have
ONE injected error (made by scripts/generate_error_injection.py): a name or date of
birth that differs between documents, another district, an old income certificate,
an expired certificate, an income above the scheme limit, a missing caste validity
certificate, a blurry photo, or a wrong document instead of the income certificate.

For every set we run the real pipeline: quality gate -> preprocess -> offline OCR
-> extract -> Secure QR check (Aadhaar) -> consistency checker; the income limit is
checked by the rule engine on a synthetic scheme (limit 8,00,000).

Reported:
* detection rate per error type: was the expected issue code raised?
* false alarms: error codes raised on clean sets (or extra codes on error sets)
* precision / recall / F1 over all sets (micro-average on issue codes).

OCR output is cached by image hash (eval/error_injection/ocr_cache.json) so reruns
take seconds. Delete the file to OCR everything again.
"""

import hashlib
import json
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from app.consistency.checker import DocView, FieldView, check_documents
from app.consistency.secure_qr import check_qr
from app.documents.extract import extract_document
from app.documents.ocr import OcrPage, ocr_image
from app.documents.preprocess import preprocess
from app.documents.quality import check_quality, decode_image
from app.evaluation import EvalResult, md_table, pct
from app.ingestion.parsing import ocr_available
from app.rules.engine import evaluate_scheme
from app.rules.profile import SourceMethod
from app.schemes.catalog import SYNTHETIC_DIR, load_scheme_files

BACKEND = Path(__file__).resolve().parents[2]
DATA = BACKEND / "eval" / "error_injection"
CACHE = DATA / "ocr_cache.json"
QR_KEY = BACKEND / "data" / "test_keys" / "secure_qr_TEST_public.pem"
AS_OF = date(2026, 12, 6)  # fixed, so the financial-year checks give the same result
# What a typical scheme asks for (the "wrong document" set lacks the income certificate).
EXPECTED = [
    "aadhaar",
    "income_certificate",
    "caste_certificate",
    "domicile_certificate",
    "marksheet",
    "bonafide_certificate",
]
INCOME_SCHEME = "syn_obc_tuition_support"  # synthetic, limit 8,00,000
# A rejected photo is never read, so the document is also reported as missing:
# that second issue is a correct consequence, not a false alarm.
CONSEQUENCES = {"quality_rejected": {"missing_document"}}


def load_sets() -> list[dict[str, Any]]:
    lines = (DATA / "sets.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


class OcrCache:
    """OCR results keyed by the sha256 of the image file."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = json.loads(CACHE.read_text("utf-8")) if CACHE.exists() else {}
        self.changed = False
        self.used: set[str] = set()

    def page(self, raw: bytes, image: Any) -> OcrPage:
        key = hashlib.sha256(raw).hexdigest()
        self.used.add(key)
        if key not in self.data:
            cleaned, _ = preprocess(image)
            self.data[key] = ocr_image(cleaned).model_dump()
            self.changed = True
        return OcrPage.model_validate(self.data[key])

    def save(self) -> None:
        stale = set(self.data) - self.used  # images that were regenerated
        for key in stale:
            del self.data[key]
        if self.changed or stale:
            CACHE.write_text(json.dumps(self.data, sort_keys=True), "utf-8")


def read_document(doc_id: int, raw: bytes, cache: OcrCache) -> tuple[DocView | None, list[str]]:
    """One image -> DocView (None if the quality gate refuses it) + extra codes."""
    image = decode_image(raw)
    report = check_quality(image)
    if not report.ok:
        return None, ["quality_rejected"]
    result = extract_document([cache.page(raw, image)])
    printed: dict[str, object] = {f.name: f.value for f in result.fields}
    qr_matches: dict[str, bool] = {}
    if result.doc_type == "aadhaar":
        qr = check_qr(preprocess(image)[0], printed, str(QR_KEY))
        if qr.verified:
            qr_matches = qr.matches or {}
    fields: dict[str, FieldView] = {}
    for f in result.fields:
        method: SourceMethod = "qr" if qr_matches.get(f.name) else "ocr"
        fields[f.name] = FieldView(
            name=f.name,
            value=f.value,
            field_id=doc_id * 100 + len(fields),
            page=f.page,
            bbox=list(f.bbox) if f.bbox else None,
            method=method,
        )
    warnings = [i.code for i in report.issues if i.severity == "warn"]
    return DocView(
        id=doc_id, doc_type=result.doc_type, fields=fields, quality_warnings=warnings
    ), []


def income_fails(profile: Any) -> bool:
    """Rule engine: does the income condition of the synthetic scheme fail?"""
    scheme = next(s for s in load_scheme_files(SYNTHETIC_DIR) if s.scheme_id == INCOME_SCHEME)
    result = evaluate_scheme(scheme, profile, AS_OF)

    def walk(node: Any) -> list[Any]:
        return [node] + [n for c in node.children for n in walk(c)]

    return any(n.field == "annual_family_income" and n.result == "fail" for n in walk(result.trace))


def run() -> EvalResult:
    if not ocr_available():
        return EvalResult(
            "error_detection",
            "Error detection (injected errors)",
            '_Skipped: OCR not installed (`pip install -e ".[ml]"`)._',
            {"skipped": True},
        )
    sets = load_sets()
    target_codes = {c for s in sets if s["target"] for c in s["target"]["codes"]}
    cache = OcrCache()
    started = time.perf_counter()
    found: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # error -> [detected, total]
    located: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # issue on the right document?
    tp = fp = fn = 0
    clean_alarm_sets = 0
    clean_sets = 0
    extra: list[dict[str, Any]] = []
    misses: list[dict[str, Any]] = []

    for s in sets:
        views: list[DocView] = []
        codes: set[str] = set()
        for i, d in enumerate(s["documents"]):
            view, more = read_document(i + 1, (DATA / "images" / d["file"]).read_bytes(), cache)
            codes.update(more)
            if view:
                views.append(view)
        report = check_documents(views, AS_OF, EXPECTED)
        codes.update(i.code for i in report.issues)
        if income_fails(report.profile):
            codes.add("income_above_limit")

        raised = codes & target_codes  # only the codes this evaluation is about
        truth = set(s["target"]["codes"]) if s["target"] else set()
        allowed = truth | {c for t in truth for c in CONSEQUENCES.get(t, set())}
        tp += len(raised & truth)
        fn += len(truth - raised)
        wrong = raised - allowed
        fp += len(wrong)
        if wrong:
            extra.append({"set": s["id"], "error": s["error"], "unexpected": sorted(wrong)})
        if s["target"] is None:
            clean_sets += 1
            clean_alarm_sets += int(bool(wrong))
            continue
        hit = truth <= raised
        found[s["error"]][0] += int(hit)
        found[s["error"]][1] += 1
        if not hit:
            misses.append({"set": s["id"], "error": s["error"], "raised": sorted(codes)})
        # Localisation: does an issue with the code point at the document of the
        # target type (for the checker's issues; gate/engine codes count as located)?
        ttype = s["target"]["doc_type"]
        point = [i for i in report.issues if i.code in truth]
        ok_place = (
            not point
            or any(r.doc_type == ttype for i in point for r in i.documents)
            or any(i.code == "missing_document" for i in point)
        )
        located[s["error"]][0] += int(hit and ok_place)
        located[s["error"]][1] += 1

    cache.save()
    seconds = time.perf_counter() - started
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    total_hit = sum(v[0] for v in found.values())
    total = sum(v[1] for v in found.values())

    def cell(v: list[int]) -> str:
        return f"{pct(v[0] / v[1])} ({v[0]}/{v[1]})" if v[1] else "-"

    md = (
        f"Sets: **{len(sets)}** ({clean_sets} clean, {total} with one injected error), "
        f"{sum(len(s['documents']) for s in sets)} document images, real offline OCR. "
        f"Injected errors detected: **{pct(total_hit / total)} ({total_hit}/{total})**. "
        f"Clean sets with a false alarm: **{clean_alarm_sets}/{clean_sets}**. "
        f"Precision **{precision:.3f}**, recall **{recall:.3f}**, F1 **{f1:.3f}** "
        f"(micro, on issue codes). Run time {seconds:.0f} s"
        f"{' (OCR from cache)' if not cache.changed else ''}.\n\n"
        + md_table(
            ["Injected error", "Detected", "Detected on the right document"],
            [[e, cell(found[e]), cell(located[e])] for e in sorted(found)],
        )
        + "\n\nAll data is synthetic and the errors were injected by our own generator, so "
        "this measures the checker on clean, typed certificates; real scans will be harder. "
        "The Aadhaar QR codes are signed with our own TEST key (never UIDAI's)."
    )
    return EvalResult(
        name="error_detection",
        title="Error detection (injected errors, real offline OCR)",
        markdown=md,
        data={
            "sets": len(sets),
            "clean_sets": clean_sets,
            "clean_sets_with_false_alarm": clean_alarm_sets,
            "detection_rate": total_hit / total if total else 0.0,
            "by_error": {e: v[0] / v[1] for e, v in found.items()},
            "located_by_error": {e: v[0] / v[1] for e, v in located.items()},
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "unexpected_codes": extra,
            "misses": misses,
            "seconds": seconds,
        },
    )
