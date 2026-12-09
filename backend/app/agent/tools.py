"""The assistant's tools (SPEC F11).

Every tool takes the `AssistantContext` (ONE student's data, built per request) and
a dict of arguments, and returns a `ToolOutput`: plain data for the planner plus
`citations` (the only sources an answer may show). Tools never write anything.

    get_my_results(scheme?)          rule-engine results (+ reasons)
    explain_rule(scheme, rule?)      a scheme's conditions with GR quotes + your value
    run_what_if(values, add_documents, fix_issues)   simulation, nothing saved
    search_schemes(query)            find schemes by topic
    get_fix_steps(issue?, scheme?)   fix-it roadmap steps
    rag_search(question)             GR passages (hybrid search)

The context has no database handle, so the evaluation runs without one.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel

from app.agent.guardrails import looks_like_injection
from app.profile.relevance import is_relevant
from app.rag.search import SearchIndex, tokens
from app.results.roadmap import RoadmapItem
from app.results.whatif import WhatIfError, WhatIfRequest, what_if
from app.rules.dsl import SchemeDSL
from app.rules.engine import SchemeResult, TraceNode
from app.rules.profile import Profile


class Citation(BaseModel):
    """A source an answer can show. `id` is what the planner cites."""

    id: str  # "result:<scheme>", "rule:<scheme>/<rule>", "gr:<doc>#<page>", "guide:<key>"...
    kind: Literal["result", "rule", "gr", "guide", "scheme", "whatif"]
    label: str
    scheme_id: str | None = None
    doc_id: str | None = None
    page: int | None = None
    quote: str | None = None
    status: str | None = None  # rule-engine status, for "result" citations


class ToolOutput(BaseModel):
    tool: str
    args: dict[str, Any]
    data: Any = None
    citations: list[Citation] = []
    error: str | None = None


@dataclass
class AssistantContext:
    as_of: date
    schemes: list[SchemeDSL]  # published schemes only
    profile: Profile
    results: list[SchemeResult]
    roadmap: list[RoadmapItem]
    gr_index: SearchIndex
    scheme_index: SearchIndex
    _generic: set[str] = field(default_factory=set)  # words in many scheme names


# ------------------------------------------------------------------ helpers


def names(scheme: SchemeDSL) -> dict[str, str]:
    n = scheme.name
    return {"en": n.en, "mr": n.mr or n.en, "hi": n.hi or n.en}


def _name_tokens(scheme: SchemeDSL) -> set[str]:
    return set(tokens(" ".join(names(scheme).values()) + " " + scheme.scheme_id.replace("_", " ")))


def mentioned_scheme(ctx: AssistantContext, text: str) -> SchemeDSL | None:
    """The scheme the text clearly names, or None.

    Words that appear in the names of 2+ schemes ("students", "scholarship",
    "demo") do not count, so "which schemes am I eligible for" names none.
    """
    if not ctx._generic:
        df: Counter[str] = Counter()
        for s in ctx.schemes:
            df.update(_name_tokens(s))
        ctx._generic = {w for w, c in df.items() if c >= 2}
    words = set(tokens(text))
    scored = []
    for s in ctx.schemes:
        if s.scheme_id in text:
            return s
        scored.append((len((_name_tokens(s) - ctx._generic) & words), s))
    scored.sort(key=lambda x: -x[0])
    if scored and scored[0][0] > 0 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]
    return None


def find_scheme(ctx: AssistantContext, text: str) -> SchemeDSL | None:
    """`mentioned_scheme`, else the best keyword match among scheme descriptions."""
    scheme = mentioned_scheme(ctx, text)
    if scheme is None:
        hits = ctx.scheme_index.search(text, "bm25", top_k=1)
        if hits:
            scheme = next(
                (s for s in ctx.schemes if s.scheme_id == hits[0].passage.scheme_id), None
            )
    return scheme


def _find_node(node: TraceNode, rule_id: str) -> TraceNode | None:
    if node.id == rule_id:
        return node
    for child in node.children:
        found = _find_node(child, rule_id)
        if found:
            return found
    return None


def _conditions(node: Any) -> list[Any]:
    """All leaf conditions of a scheme's criteria tree."""
    if getattr(node, "field", None):
        return [node]
    out: list[Any] = []
    for attr in ("all", "any"):
        for child in getattr(node, attr, None) or []:
            out += _conditions(child)
    if getattr(node, "not_", None) is not None:
        out += _conditions(node.not_)
    return out


def _rule_citation(scheme_id: str, node: Any) -> Citation | None:
    src = getattr(node, "source", None) or getattr(node, "rule_source", None)
    if src is None:
        return None
    return Citation(
        id=f"rule:{scheme_id}/{node.id}",
        kind="rule",
        label=f"{scheme_id} {node.id}",
        scheme_id=scheme_id,
        doc_id=src.doc_id,
        page=src.page,
        quote=src.quote,
    )


# ------------------------------------------------------------------ the tools


def get_my_results(ctx: AssistantContext, args: dict[str, Any]) -> ToolOutput:
    focus = mentioned_scheme(ctx, str(args.get("scheme") or ""))
    rows, cites = [], []
    # Without a named scheme, only the schemes relevant to the student (their education
    # level, stream, ...): a Class 6 student is not told about degree-college schemes.
    by_id = {s.scheme_id: s for s in ctx.schemes}
    for r in ctx.results:
        if focus and r.scheme_id != focus.scheme_id:
            continue
        scheme = by_id.get(r.scheme_id)
        if not focus and scheme is not None and not is_relevant(scheme, ctx.profile, ctx.as_of):
            continue
        failed = []
        for rule_id in r.failed_rules:
            node = _find_node(r.trace, rule_id)
            cite = _rule_citation(r.scheme_id, node) if node else None
            if cite:
                cites.append(cite)
            failed.append({"rule": rule_id, "quote": cite.quote if cite else None})
        problems = [
            {"document": c.type, "status": c.status, "issues": [i.code for i in c.issues]}
            for c in r.document_checks
            if c.status != "ok"
        ]
        rows.append(
            {
                "scheme_id": r.scheme_id,
                "name": r.scheme_name.model_dump(),
                "status": r.status,
                "failed_rules": failed,
                "document_problems": problems,
                "missing_fields": r.missing_fields,
                "benefit_amount": r.benefit_amount,
            }
        )
        cites.append(
            Citation(
                id=f"result:{r.scheme_id}",
                kind="result",
                label=r.scheme_name.en,
                status=r.status,
                scheme_id=r.scheme_id,
            )
        )
    return ToolOutput(tool="get_my_results", args=args, data={"results": rows}, citations=cites)


def explain_rule(ctx: AssistantContext, args: dict[str, Any]) -> ToolOutput:
    scheme = find_scheme(ctx, str(args.get("scheme") or ""))
    if scheme is None:
        return ToolOutput(tool="explain_rule", args=args, error="scheme_not_found")
    result = next((r for r in ctx.results if r.scheme_id == scheme.scheme_id), None)
    rows, cites = [], []
    for cond in _conditions(scheme.criteria):
        if args.get("rule") and cond.id != args["rule"]:
            continue
        node = _find_node(result.trace, cond.id) if result else None
        rows.append(
            {
                "rule": cond.id,
                "field": cond.field,
                "op": cond.op,
                "value": cond.value,
                "quote": cond.source.quote if cond.source else None,
                "page": cond.source.page if cond.source else None,
                "your_value": node.found if node else None,
                "your_result": node.result if node else None,
            }
        )
        cite = _rule_citation(scheme.scheme_id, cond)
        if cite:
            cites.append(cite)
    data = {"scheme_id": scheme.scheme_id, "name": names(scheme), "rules": rows}
    return ToolOutput(tool="explain_rule", args=args, data=data, citations=cites)


def run_what_if(ctx: AssistantContext, args: dict[str, Any]) -> ToolOutput:
    try:
        request = WhatIfRequest.model_validate(args)
        result = what_if(ctx.schemes, ctx.profile, request, ctx.as_of)
    except (WhatIfError, ValueError) as exc:
        return ToolOutput(tool="run_what_if", args=args, error=f"bad_request: {exc}"[:200])
    by_id = {s.scheme_id: s for s in ctx.schemes}
    changes = [
        {**c.model_dump(), "name": names(by_id[c.scheme_id])}
        for c in result.changes
        if c.direction != "same"
    ]
    cites = [
        Citation(
            id=f"whatif:{c['scheme_id']}",
            kind="whatif",
            label=f"{c['scheme_id']}: {c['before']} -> {c['after']} (simulation)",
            scheme_id=c["scheme_id"],
        )
        for c in changes
    ]
    # The simulation itself is a source, also when nothing changes.
    cites.append(
        Citation(
            id="whatif:simulation", kind="whatif", label=f"Simulation: {len(changes)} change(s)"
        )
    )
    data = {"simulation": True, "changes": changes}
    return ToolOutput(tool="run_what_if", args=args, data=data, citations=cites)


def search_schemes(ctx: AssistantContext, args: dict[str, Any]) -> ToolOutput:
    hits = ctx.scheme_index.search(str(args.get("query") or ""), "hybrid", top_k=3)
    by_id = {s.scheme_id: s for s in ctx.schemes}
    rows, cites = [], []
    for h in hits:
        s = by_id.get(h.passage.scheme_id or "")
        if s is None:
            continue
        rows.append(
            {"scheme_id": s.scheme_id, "name": names(s), "benefit": s.benefit.description.en}
        )
        cites.append(Citation(id=f"scheme:{s.scheme_id}", kind="scheme", label=s.name.en))
    return ToolOutput(tool="search_schemes", args=args, data={"schemes": rows}, citations=cites)


def get_fix_steps(ctx: AssistantContext, args: dict[str, Any]) -> ToolOutput:
    issue = str(args.get("issue") or "")
    focus = mentioned_scheme(ctx, str(args.get("scheme") or ""))
    rows, cites = [], []
    for item in ctx.roadmap:
        if item.done:
            continue
        if issue and issue not in (item.code, item.document_type, item.guide):
            continue
        if focus and focus.scheme_id not in item.affected_schemes:
            continue
        rows.append(
            {
                "key": item.key,
                "code": item.code,
                "document_type": item.document_type,
                "unlocks": item.unlocks,
                "office": item.office,
                "typical_time": item.typical_time,
                "text": item.text,
            }
        )
        document = (item.document_type or "document").replace("_", " ")
        title = item.text["en"]["title"].replace("{document}", document)
        cites.append(Citation(id=f"guide:{item.key}", kind="guide", label=title))
    return ToolOutput(
        tool="get_fix_steps", args=args, data={"steps": rows[:3]}, citations=cites[:3]
    )


def rag_search(ctx: AssistantContext, args: dict[str, Any]) -> ToolOutput:
    hits = ctx.gr_index.search(str(args.get("question") or ""), "hybrid", top_k=5)
    rows, cites, dropped = [], [], 0
    for h in hits:
        p = h.passage
        if looks_like_injection(p.text):
            dropped += 1  # instruction-like text inside a document is never passed on
            continue
        if len(tokens(p.text)) < 6:
            continue  # a page header like "(page 2) SYNTHETIC GR" answers nothing
        rows.append({"doc_id": p.doc_id, "page": p.page, "section": p.section, "text": p.text})
        cites.append(
            Citation(
                id=f"gr:{p.doc_id}#{p.page}",
                kind="gr",
                label=f"{p.doc_id}, page {p.page}",
                scheme_id=p.scheme_id,
                doc_id=p.doc_id,
                page=p.page,
                quote=re.sub(r"\s+", " ", p.text)[:300],
            )
        )
    data = {"passages": rows[:3], "dropped_suspicious": dropped}
    return ToolOutput(tool="rag_search", args=args, data=data, citations=cites[:3])


Tool = Callable[[AssistantContext, dict[str, Any]], ToolOutput]
TOOLS: dict[str, Tool] = {
    "get_my_results": get_my_results,
    "explain_rule": explain_rule,
    "run_what_if": run_what_if,
    "search_schemes": search_schemes,
    "get_fix_steps": get_fix_steps,
    "rag_search": rag_search,
}
TOOL_DESCRIPTIONS = """\
- get_my_results {"scheme": optional text}: the rule engine's status for each published
  scheme, with failed rules (GR quotes) and document problems.
- explain_rule {"scheme": text, "rule": optional rule id}: a scheme's conditions with GR
  quotes and the student's own value/result.
- run_what_if {"values": {field: value}, "add_documents": [doc types],
  "fix_issues": ["code:doc_type"]}: simulation only, nothing saved.
- search_schemes {"query": text}: find schemes by topic.
- get_fix_steps {"issue": optional code or doc type, "scheme": optional text}: fix-it roadmap steps.
- rag_search {"question": text}: passages from the official GRs."""


def run_tool(ctx: AssistantContext, name: str, args: dict[str, Any]) -> ToolOutput:
    tool = TOOLS.get(name)
    if tool is None:
        return ToolOutput(tool=name, args=args, error="unknown_tool")
    return tool(ctx, args)
