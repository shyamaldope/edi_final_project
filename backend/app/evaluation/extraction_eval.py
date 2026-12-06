"""Rule extraction quality (SPEC §13 metric 4): GR PDF -> extracted rules vs. truth.

Data: the synthetic GR PDFs (backend/data/synthetic_grs/pdf/) and the hand-written
synthetic schemes they were generated from (ground truth).

A rule counts as correct only if field, operator, value and negation all match
(lists compared as sets; `in` with one value equals `==`).

IMPORTANT for the viva: in mock mode the "model" is `heuristic_responder`, a
keyword/regex extractor. These numbers measure the pipeline + that pattern baseline,
NOT an LLM. Run with LLM_PROVIDER=claude to measure a real model.
"""

from collections import Counter
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from app.core.config import get_settings
from app.evaluation import EvalResult, md_table, pct
from app.ingestion.chunking import chunk_pages
from app.ingestion.extraction import RuleExtraction, default_client, extract_rules
from app.ingestion.parsing import ocr_available, parse_pdf
from app.rules.dsl import AllGroup, AnyGroup, Condition, NotGroup, SchemeDSL
from app.schemes.catalog import DATA_DIR, SYNTHETIC_DIR, load_scheme_files

PDF_DIR = DATA_DIR / "synthetic_grs" / "pdf"
RuleKey = tuple[str, str, Any, bool]  # (field, op, value, negated)


def _norm_value(value: Any) -> Any:
    if isinstance(value, list):
        return frozenset(_norm_value(v) for v in value)
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return float(value)
    return str(value).lower()


def rule_key(field: str, op: str, value: Any, negated: bool) -> RuleKey:
    if op in ("in", "not_in") and isinstance(value, list) and len(value) == 1:
        op, value = ("==" if op == "in" else "!="), value[0]
    if op == "between" and isinstance(value, list):
        return field, op, tuple(float(v) for v in value), negated
    return field, op, _norm_value(value), negated


def gold_keys(node: Any, negated: bool = False) -> list[RuleKey]:
    if isinstance(node, Condition):
        return [rule_key(node.field, node.op, node.value, negated)]
    if isinstance(node, NotGroup):
        return gold_keys(node.not_, not negated)
    children = node.all if isinstance(node, AllGroup) else node.any if isinstance(
        node, AnyGroup) else []  # fmt: skip
    return [k for child in children for k in gold_keys(child, negated)]


def score(gold: list[Any], got: list[Any]) -> tuple[int, int, int]:
    """(true positives, false positives, false negatives) with multiset matching."""
    g, e = Counter(gold), Counter(got)
    tp = sum((g & e).values())
    return tp, sum(e.values()) - tp, sum(g.values()) - tp


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def grounded(quote: str, source_text: str) -> bool:
    """Quote found in the source text (fuzzy >= 90, SPEC §5 layer 4)."""
    return fuzz.partial_ratio(" ".join(quote.split()), source_text) >= 90


def evaluate_one(gold: SchemeDSL, pdf: Path) -> dict[str, Any]:
    pages = parse_pdf(pdf.read_bytes())
    source_text = " ".join(" ".join(p.text.split()) for p in pages)
    extraction: RuleExtraction = extract_rules(chunk_pages(pages), gold.name.en, default_client())

    g_rules = gold_keys(gold.criteria)
    e_rules = [rule_key(c.field, c.op, c.value, c.negated) for c in extraction.conditions]
    g_docs = [d.type for d in gold.required_documents]
    e_docs = list(dict.fromkeys(d.type for d in extraction.documents))
    g_unmapped = [u.text for u in gold.unmapped_conditions]
    found_unmapped = sum(
        any(fuzz.ratio(t.lower(), u.text.lower()) >= 90 for u in extraction.unmapped)
        for t in g_unmapped
    )
    truth_amount = gold.benefit.amount if gold.benefit.amount_verified else None
    got_amount = extraction.benefit.amount_inr if extraction.benefit else None
    quotes = [c.quote for c in extraction.conditions]
    return {
        "scheme_id": gold.scheme_id,
        "pdf": pdf.name,
        "method": pages[0].method if pages else "empty",
        "rules": score(g_rules, e_rules),
        "per_field": {
            f: score([k for k in g_rules if k[0] == f], [k for k in e_rules if k[0] == f])
            for f in {k[0] for k in g_rules + e_rules}
        },  # fmt: skip
        "documents": score(g_docs, e_docs),
        "unmapped": (found_unmapped, len(g_unmapped)),
        "benefit_correct": truth_amount == got_amount,
        "quotes_grounded": (sum(grounded(q, source_text) for q in quotes), len(quotes)),
        "missed": [str(k) for k in (Counter(g_rules) - Counter(e_rules)).elements()],
        "extra": [str(k) for k in (Counter(e_rules) - Counter(g_rules)).elements()],
    }


def _summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    tp, fp, fn = (sum(i["rules"][n] for i in items) for n in range(3))
    dtp, dfp, dfn = (sum(i["documents"][n] for i in items) for n in range(3))
    qok, qn = (sum(i["quotes_grounded"][n] for i in items) for n in range(2))
    uok, un = (sum(i["unmapped"][n] for i in items) for n in range(2))
    p, r, f1 = prf(tp, fp, fn)
    dp, dr, df1 = prf(dtp, dfp, dfn)
    return {
        "grs": len(items), "tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1,
        "doc_precision": dp, "doc_recall": dr, "doc_f1": df1,
        "benefit_accuracy": sum(i["benefit_correct"] for i in items) / len(items),
        "grounded_rate": qok / qn if qn else 1.0, "hallucinated_quotes": qn - qok,
        "unmapped_found": uok, "unmapped_total": un,
    }  # fmt: skip


def run() -> EvalResult:
    golds = {s.scheme_id: s for s in load_scheme_files(SYNTHETIC_DIR)}
    with_ocr = ocr_available()
    items: list[dict[str, Any]] = []
    for pdf in sorted(PDF_DIR.glob("gr_*.pdf")):
        scanned = pdf.stem.endswith("_scanned")
        if scanned and not with_ocr:
            continue
        scheme_id = pdf.stem.removeprefix("gr_").removesuffix("_scanned")
        item = evaluate_one(golds[scheme_id], pdf)
        item["variant"] = "scanned (OCR)" if scanned else "digital"
        items.append(item)

    variants = {
        v: _summary([i for i in items if i["variant"] == v])
        for v in ("digital", "scanned (OCR)")
        if any(i["variant"] == v for i in items)
    }
    per_field: dict[str, list[int]] = {}
    for item in (i for i in items if i["variant"] == "digital"):
        for f, s in item["per_field"].items():
            per_field.setdefault(f, [0, 0, 0])
            per_field[f] = [a + b for a, b in zip(per_field[f], s, strict=True)]

    provider = get_settings().llm_provider
    label = ("pattern baseline (`heuristic_responder`, mock mode; not an LLM)"
             if provider == "mock" else f"LLM provider `{provider}`")  # fmt: skip
    rows = [
        [v, s["grs"], pct(s["precision"]), pct(s["recall"]), pct(s["f1"]), pct(s["doc_f1"]),
         pct(s["benefit_accuracy"]), pct(s["grounded_rate"]),
         f"{s['unmapped_found']}/{s['unmapped_total']}"]
        for v, s in variants.items()
    ]  # fmt: skip
    field_rows = [[f, *s, *(pct(x) for x in prf(*s))] for f, s in sorted(per_field.items())]
    md = (
        f"Extractor: {label}. Ground truth: the 8 hand-written synthetic schemes. "
        "A rule is correct only if field, operator, value and negation all match.\n\n"
        + md_table(
            [
                "Variant",
                "GRs",
                "Precision",
                "Recall",
                "F1",
                "Documents F1",
                "Benefit amount",
                "Quotes grounded",
                "Unmapped found",
            ],
            rows,
        )  # fmt: skip
        + "\n\nPer field (digital PDFs):\n\n"
        + md_table(["Field", "TP", "FP", "FN", "Precision", "Recall", "F1"], field_rows)
        + ("" if with_ocr else "\n\n_Scanned variants skipped: OCR (`[ml]` extra) not installed._")
    )
    return EvalResult(
        name="extraction",
        title="Rule extraction from GR PDFs",
        markdown=md,
        data={"extractor": label, "variants": variants, "per_field": per_field, "items": items},
    )
