"""Readiness report PDF (SPEC F13), made with PyMuPDF (already used for GR parsing).

Contents: disclaimer (top and bottom, CLAUDE.md rule 9), readiness per scheme with
the reasons, the GR quotes and pages behind failed rules, document problems, the
fix-it roadmap and the verified benefit total. Text is HTML laid out by PyMuPDF's
Story engine, which falls back to its built-in Noto fonts for Devanagari.
"""

import io
from html import escape
from typing import Any

import pymupdf

from app.results.basis import BASED_ON_TEXT, based_on, value_status
from app.results.service import DISCLAIMER, RulesReview, StudentResults, review_text
from app.rules.engine import SchemeResult, TraceNode

# PyMuPDF has no type hints; treat it as Any so mypy strict accepts the calls.
pm: Any = pymupdf

STATUS_TEXT = {
    "ELIGIBLE": "Eligible",
    "ELIGIBLE_BUT_DOCUMENT_ISSUES": "Eligible, but documents need fixing",
    "NOT_ELIGIBLE": "Not eligible",
    "CANNOT_DECIDE": "Cannot decide yet (information missing)",
}
STATUS_COLOUR = {
    "ELIGIBLE": "#166534",
    "ELIGIBLE_BUT_DOCUMENT_ISSUES": "#92400e",
    "NOT_ELIGIBLE": "#991b1b",
    "CANNOT_DECIDE": "#374151",
}
CSS = """
body { font-family: sans-serif; font-size: 10pt; color: #111; }
h1 { font-size: 16pt; margin: 0 0 4pt 0; }
h2 { font-size: 12pt; margin: 10pt 0 3pt 0; }
h3 { font-size: 10.5pt; margin: 6pt 0 2pt 0; }
.disclaimer { border: 1pt solid #92400e; padding: 4pt; color: #92400e; font-weight: bold; }
.quote { color: #374151; font-style: italic; }
.small { font-size: 8.5pt; color: #4b5563; }
"""


def _name(result: SchemeResult, lang: str) -> str:
    return getattr(result.scheme_name, lang, None) or result.scheme_name.en


def _failed_leaves(node: TraceNode) -> list[TraceNode]:
    if node.kind == "condition":
        return [node] if node.result != "pass" else []
    return [leaf for child in node.children for leaf in _failed_leaves(child)]


def _scheme_html(r: SchemeResult, lang: str, review: RulesReview | None = None) -> str:
    parts = [
        f"<h3>{escape(_name(r, lang))}</h3>",
        f'<p><b style="color:{STATUS_COLOUR[r.status]}">{STATUS_TEXT[r.status]}</b>'
        + (" <span class='small'>(synthetic demo scheme)</span>" if r.synthetic else "")
        + "</p>",
        f"<p class='small'>{escape(review_text(review))}</p>",
        f"<p class='small'>{BASED_ON_TEXT[based_on(r)]}</p>",
    ]
    reasons = []
    for leaf in _failed_leaves(r.trace):
        found = "not known" if leaf.found is None else escape(str(leaf.found))
        line = (
            f"Rule {escape(str(leaf.id))}: {escape(str(leaf.field))} {escape(str(leaf.op))} "
            f"{escape(str(leaf.expected))} - found: {found}"
        )
        if leaf.value_source and leaf.value_source.document_type:
            line += f" (from your {escape(leaf.value_source.document_type)})"
        elif leaf.value_source and value_status(leaf.value_source.method) == "typed":
            line += " (you told us)"
        if leaf.rule_source:
            page = f", page {leaf.rule_source.page}" if leaf.rule_source.page else ""
            line += (
                f"<br/><span class='quote'>GR {escape(leaf.rule_source.doc_id)}{page}: "
                f"&ldquo;{escape(leaf.rule_source.quote)}&rdquo;</span>"
            )
        reasons.append(f"<li>{line}</li>")
    for check in r.document_checks:
        if check.status != "ok":
            codes = ", ".join(i.code for i in check.issues) or check.status
            reasons.append(f"<li>Document {escape(check.type)}: {escape(codes)}</li>")
    for item in r.unmapped_conditions:
        reasons.append(f"<li>Check manually: {escape(item.text)}</li>")
    if reasons:
        parts.append("<ul>" + "".join(reasons) + "</ul>")
    return "".join(parts)


def _roadmap_html(results: StudentResults, lang: str) -> str:
    if not results.roadmap:
        return "<p>No problems found.</p>"
    rows = []
    for number, item in enumerate(results.roadmap, start=1):
        text: dict[str, Any] = item.text.get(lang) or item.text["en"]
        params = {"document": item.document_type or "", "field": item.field or ""}
        title = str(text["title"]).format(**params)
        steps = "".join(f"<li>{escape(str(s).format(**params))}</li>" for s in text["steps"])
        unlocks = (
            f"<p class='small'>Unlocks {len(item.unlocks)} scheme(s)</p>" if item.unlocks else ""
        )
        office = (
            "<p class='small'>Office and time: confirm with your college "
            "(not confirmed from the GR).</p>"
            if item.office in (None, "TODO_VERIFY_FROM_GR")
            else f"<p class='small'>Office: {escape(str(item.office))}</p>"
        )
        rows.append(
            f"<h3>{number}. {escape(title)}{' (done)' if item.done else ''}</h3>"
            f"<p>{escape(str(text['why']))}</p><ol>{steps}</ol>{unlocks}{office}"
        )
    return "".join(rows)


def report_html(results: StudentResults, student_name: str, lang: str = "en") -> str:
    eligible = sum(r.status == "ELIGIBLE" for r in results.results)
    issues = sum(r.status == "ELIGIBLE_BUT_DOCUMENT_ISSUES" for r in results.results)
    total = results.benefit.total_verified
    return (
        f"<h1>Scheme readiness report</h1>"
        f"<p>{escape(student_name)} &middot; checked on {results.as_of.isoformat()}</p>"
        f"<p class='disclaimer'>{DISCLAIMER}</p>"
        f"<h2>Summary</h2><p>{eligible} scheme(s) ready, {issues} need document fixes, "
        f"out of {len(results.results)} checked. "
        f"Benefit total (amounts from the GR): Rs. {total:,.0f}"
        + (
            f" (+{len(results.benefit.schemes_without_verified_amount)} scheme(s) "
            "whose amount is not available)"
            if results.benefit.schemes_without_verified_amount
            else ""
        )
        + "</p><h2>Schemes</h2>"
        + "".join(
            _scheme_html(r, lang, results.rules_review.get(r.scheme_id)) for r in results.results
        )
        + "<h2>Fix-it roadmap (most useful first)</h2>"
        + _roadmap_html(results, lang)
        + f"<p class='disclaimer'>{DISCLAIMER}</p>"
    )


def render_pdf_bytes(html: str) -> bytes:
    """Lay the HTML out over as many A4 pages as needed, then stamp the disclaimer
    and the page number in the footer of every page."""
    out = io.BytesIO()
    story = pm.Story(html=html, user_css=CSS)
    writer = pm.DocumentWriter(out)
    page_rect = pm.paper_rect("a4")
    content = page_rect + (40, 40, -40, -50)
    more = True
    while more:
        device = writer.begin_page(page_rect)
        more, _ = story.place(content)
        story.draw(device)
        writer.end_page()
    writer.close()
    pdf: Any = pm.open("pdf", out.getvalue())
    for number in range(1, pdf.page_count + 1):
        page = pdf[number - 1]
        footer = f"{DISCLAIMER}   Page {number} of {pdf.page_count}"
        page.insert_text((40, page.rect.height - 25), footer, fontsize=8, color=(0.4, 0.4, 0.4))
    data: bytes = pdf.tobytes()
    pdf.close()
    return data


def build_report(results: StudentResults, student_name: str, lang: str = "en") -> bytes:
    return render_pdf_bytes(report_html(results, student_name, lang))
