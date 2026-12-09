"""Automated audit of published real schemes (journey v2, J1; SPEC_VOICE_ASSISTANT 5.1).

No second reviewer is required (owner decision 5), so this audit shows the owner where the
risk is across all schemes. It only READS scheme data and never changes a rule or a result.

Checks per scheme (each finding has a severity):
  high    rule_without_quote      a rule (or manual check) has no source quote or document
  high    quote_source_unknown    a rule cites a document that is not in the scheme's sources
  high    todo_verify             a TODO_VERIFY_* placeholder is still in the scheme
  high    quote_not_in_source     the quote was not found in the stored source text
  high    no_level_condition      no course_level rule: the engine can say Eligible to a
                                  student at any education level (hidden only by relevance)
  medium  gr_partial / gr_unavailable / portal_only   how far the GR itself was checked
  medium  review_due / cohort_closed                  GR end date or a closed cohort
  medium  conflicts               the portal page and the GR disagree (gr_review.yaml)
  medium  open_issues             things the review could not confirm
  medium  unmapped_conditions     conditions the engine cannot check (shown as "check by hand")
  info    not_reviewed            no owner sign-off (scheme_signoff.yaml)
  info    source_text_missing     the source PDF/text is not stored, so quotes were not compared
  info    mahadbt_2_0_not_compared   MahaDBT rules come from 1.0 pages; 2.0 is behind login

Source texts: the repo stores only each source's SHA-256, not the PDF. If the owner saves a
source as backend/data/sources/<doc_id>.pdf (or .txt), its quotes are compared to the text.
That folder is git-ignored (official PDFs are not committed).
"""

import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel

from app.rules.dsl import SchemeDSL

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
SOURCES_DIR = DATA_DIR / "sources"
GR_REVIEW_PATH = DATA_DIR / "gr_review.yaml"

Severity = Literal["high", "medium", "info"]
SEVERITY_ORDER = {"high": 0, "medium": 1, "info": 2}


class Finding(BaseModel):
    code: str
    severity: Severity
    detail: str


class SchemeAudit(BaseModel):
    scheme_id: str
    name: str
    portal: str | None
    review_level: str
    lifecycle: str
    reviewed_by: str | None
    reviewed_on: date | None
    rules: int  # leaf conditions the engine evaluates
    unmapped: int  # conditions left for a manual check
    findings: list[Finding]


class AuditReport(BaseModel):
    generated_on: date
    schemes: list[SchemeAudit]
    # How many schemes have each finding code (e.g. {"no_level_condition": 23}).
    counts: dict[str, int]
    # Source documents whose text was available, so quotes were really compared.
    sources_checked: int


# --- helpers -----------------------------------------------------------------------------


def _leaves(node: dict[str, Any]) -> list[dict[str, Any]]:
    """All leaf conditions of a criteria tree (dicts from model_dump)."""
    if node.get("field") is not None:
        return [node]
    found: list[dict[str, Any]] = []
    for key in ("all", "any"):
        for child in node.get(key) or []:
            found += _leaves(child)
    negated = node.get("not_") or node.get("not")  # NotGroup dumps as "not_"
    if negated is not None:
        found += _leaves(negated)
    return found


def _normalise(text: str) -> str:
    """Lower case, one space between words, typographic quotes/dashes made plain."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"')
    text = text.replace("”", '"').replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip().lower()


def _quote_candidates(quote: str) -> list[str]:
    """The quote itself, plus the part before an English gloss in brackets.

    GR quotes are often written "<Marathi clause> (English gloss)"; only the Marathi part
    is in the PDF.
    """
    found = [_normalise(quote)]
    if " (" in quote:
        found.append(_normalise(quote.split(" (", 1)[0]))
    return [q for q in found if len(q) >= 8]


def load_source_text(doc_id: str, sources_dir: Path) -> str | None:
    """Text of a stored source (<doc_id>.txt, or <doc_id>.pdf read with PyMuPDF)."""
    txt = sources_dir / f"{doc_id}.txt"
    if txt.is_file():
        return _normalise(txt.read_text(encoding="utf-8"))
    pdf = sources_dir / f"{doc_id}.pdf"
    if pdf.is_file():
        import pymupdf  # only needed when the owner stored PDFs

        pm: Any = pymupdf  # PyMuPDF has no type hints (as in results/report.py)
        with pm.open(pdf) as document:
            return _normalise(" ".join(page.get_text() for page in document))
    return None


def load_conflicts(path: Path = GR_REVIEW_PATH) -> dict[str, list[str]]:
    """Recorded portal-vs-GR conflicts per MahaDBT scheme (backend/data/gr_review.yaml)."""
    if not path.is_file():
        return {}
    review = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {
        scheme_id: [str(c) for c in entry.get("conflicts") or []]
        for scheme_id, entry in (review.get("schemes") or {}).items()
    }


# --- the audit ---------------------------------------------------------------------------


def audit_scheme(
    scheme: SchemeDSL,
    conflicts: dict[str, list[str]],
    source_texts: dict[str, str | None],
) -> SchemeAudit:
    data = scheme.model_dump(mode="json")
    v = scheme.verification
    findings: list[Finding] = []

    def add(code: str, severity: Severity, detail: str) -> None:
        findings.append(Finding(code=code, severity=severity, detail=detail))

    leaves = _leaves(data["criteria"])
    cited = [*leaves, *data.get("unmapped_conditions", [])]
    known_docs = {src["doc_id"] for src in data.get("sources", [])}

    # 1. Every rule and manual check must quote a known source.
    for item in cited:
        label = item.get("id") or item.get("text", "")[:60]
        source = item.get("source") or {}
        if not source.get("quote") or not source.get("doc_id"):
            add("rule_without_quote", "high", f"{label}: no source quote")
            continue
        if source["doc_id"] not in known_docs:
            add("quote_source_unknown", "high", f"{label}: cites {source['doc_id']}")
            continue
        # 2. Compare the quote with the stored source text, when the owner stored it.
        text = source_texts.get(source["doc_id"])
        if text is not None and not any(q in text for q in _quote_candidates(source["quote"])):
            page = source.get("page")
            where = f"{source['doc_id']}" + (f" p.{page}" if page else "")
            add("quote_not_in_source", "high", f"{label}: quote not found in {where}")
    if "TODO_VERIFY" in str(data):
        add("todo_verify", "high", "A TODO_VERIFY placeholder is still in the scheme")

    # 3. Missing education-level condition.
    if not any(leaf["field"] == "course_level" for leaf in leaves):
        levels = ", ".join(scheme.catalogue.education_levels) or "none recorded"
        add(
            "no_level_condition",
            "high",
            f"No course_level rule; catalogue levels: {levels}. "
            "Hidden from other levels by the relevance filter only.",
        )

    # 4. How far the GR itself was checked, and whether the GR is still current.
    if not scheme.synthetic and v.review_level != "gr_checked":
        add(v.review_level, "medium", f"Review level: {v.review_level}")
    if v.lifecycle != "active":
        add(v.lifecycle, "medium", f"Lifecycle: {v.lifecycle}")
    for conflict in conflicts.get(scheme.scheme_id, []):
        add("conflicts", "medium", conflict)
    if v.open_issues:
        add("open_issues", "medium", f"{len(v.open_issues)} open issue(s) recorded")
    if scheme.unmapped_conditions:
        add(
            "unmapped_conditions",
            "medium",
            f"{len(scheme.unmapped_conditions)} condition(s) the engine cannot check",
        )

    # 5. Honest status notes.
    if not (v.reviewed_by and v.reviewed_on):
        add("not_reviewed", "info", "Rules not yet reviewed by a person")
    missing = sorted(d for d in known_docs if source_texts.get(d) is None)
    if missing:
        add(
            "source_text_missing",
            "info",
            f"Quotes not compared: source text not stored for {', '.join(missing)}",
        )
    if scheme.catalogue.portal == "MahaDBT":
        add("mahadbt_2_0_not_compared", "info", "Rules from MahaDBT 1.0; 2.0 not compared")

    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.code))
    return SchemeAudit(
        scheme_id=scheme.scheme_id,
        name=scheme.name.en,
        portal=scheme.catalogue.portal,
        review_level=v.review_level,
        lifecycle=v.lifecycle,
        reviewed_by=v.reviewed_by,
        reviewed_on=v.reviewed_on,
        rules=len(leaves),
        unmapped=len(scheme.unmapped_conditions),
        findings=findings,
    )


def audit_all(
    schemes: list[SchemeDSL],
    sources_dir: Path = SOURCES_DIR,
    conflicts: dict[str, list[str]] | None = None,
    today: date | None = None,
) -> AuditReport:
    """Audit every given scheme. Synthetic schemes are skipped (test data, decision 4)."""
    real = sorted((s for s in schemes if not s.synthetic), key=lambda s: s.scheme_id)
    conflicts = load_conflicts() if conflicts is None else conflicts
    doc_ids = {src.doc_id for s in real for src in s.sources}
    texts = {doc_id: load_source_text(doc_id, sources_dir) for doc_id in sorted(doc_ids)}
    audits = [audit_scheme(s, conflicts, texts) for s in real]
    counts = Counter(code for a in audits for code in {f.code for f in a.findings})
    return AuditReport(
        generated_on=today or date.today(),
        schemes=audits,
        counts=dict(sorted(counts.items())),
        sources_checked=sum(text is not None for text in texts.values()),
    )
