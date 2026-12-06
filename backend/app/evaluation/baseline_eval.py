"""Baseline: answering eligibility from retrieved GR text vs the rule engine (SPEC §13).

EVALUATION ONLY. The product never does this: in the app only the rule engine decides
(CLAUDE.md rule 1). This module shows *why*, on the same 800 profile x scheme pairs
as the engine evaluation:

  RAG-only = hybrid search -> top-5 GR passages of the scheme -> the LLM reads them
             with the student's values and answers ELIGIBLE / NOT_ELIGIBLE / CANNOT_DECIDE.

With a real provider (LLM_PROVIDER=anthropic + key) the answer comes from the LLM via
the normal client and prompt `eligibility_baseline.v1.md`. In mock mode (default, no
network) a transparent stand-in "reads" the passages with the same sentence patterns
as the Phase 2 extractor and checks the values. So the mock numbers measure the
pipeline's structural limits (retrieval misses, no document checks), not LLM quality.
"""

import json
import re
from collections import Counter
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel

from app.core.config import get_settings
from app.evaluation import EvalResult, md_table, pct
from app.evaluation.engine_eval import PROFILES, STATUSES
from app.ingestion.chunking import split_sentences
from app.ingestion.extraction import _condition_from_sentence
from app.llm.client import LLMClient
from app.llm.embeddings import get_embedder
from app.llm.providers import MockProvider
from app.rag.corpus import synthetic_passages
from app.rag.search import Passage, SearchIndex
from app.rules.profile import age_on
from app.schemes.catalog import SYNTHETIC_DIR, load_scheme_files

TOP_K = 5


class BaselineAnswer(BaseModel):
    status: Literal["ELIGIBLE", "NOT_ELIGIBLE", "CANNOT_DECIDE"]
    reason: str


# ------------------------------------------------------------------ mock reader


def _passes(op: str, have: Any, want: Any) -> bool:
    if op == "<=":
        return bool(have <= want)
    if op == "<":
        return bool(have < want)
    if op == ">=":
        return bool(have >= want)
    if op == "in":
        return have in want
    if op == "between":
        return bool(want[0] <= have <= want[1])
    return bool(have == want)


def reader_responder(system: str, user: str, schema: dict[str, Any]) -> str:
    """Stand-in for the LLM: checks each eligibility sentence it understands.
    Sentences saying "... are (also) eligible" form one OR group, as in the GRs."""
    profile: dict[str, Any] = json.loads(re.search(r"^PROFILE: (.*)$", user, re.M)[1])  # type: ignore[index]
    body = user.split("<document_data>", 1)[-1].split("</document_data>", 1)[0]
    # one passage per "[page N]" block; PDF lines wrap mid-sentence, so join them first
    blocks = [" ".join(block.split()) for block in re.split(r"\[page \d+\]", body)]
    sentences = [s for block in blocks for s in split_sentences(block)]
    failed, missing, group = [], [], []
    for sentence in sentences:
        found = _condition_from_sentence(sentence)
        if found is None:
            continue
        field, op, value, negated = found
        have = profile.get(field)
        if have is None:
            missing.append(field)
            continue
        ok = _passes(op, have, value) != negated
        if re.search(r"\bare (also )?eligible\b", sentence.lower()):
            group.append(ok)  # any one of these is enough
        elif not ok:
            failed.append(field)
    if group and not any(group):
        failed.append("eligible_groups")
    if failed:
        answer = {"status": "NOT_ELIGIBLE", "reason": f"not met: {failed}"}
    elif missing:
        answer = {"status": "CANNOT_DECIDE", "reason": f"missing: {missing}"}
    else:
        answer = {"status": "ELIGIBLE", "reason": "all conditions in the passages are met"}
    return json.dumps(answer)


def default_client() -> LLMClient:
    if get_settings().llm_provider == "mock":
        provider = MockProvider(model="mock-gr-reader", responder=reader_responder)
        return LLMClient(provider=provider, max_retries=0)
    return LLMClient()


# ------------------------------------------------------------------ evaluation


def _plain_values(values: dict[str, Any], as_of: date) -> dict[str, Any]:
    out = dict(values)
    if isinstance(values.get("date_of_birth"), str):
        out["age"] = age_on(date.fromisoformat(values["date_of_birth"]), as_of)
    return out


def run(top_k: int = TOP_K, client: LLMClient | None = None) -> EvalResult:  # noqa: PLR0914
    client = client or default_client()
    schemes = {s.scheme_id: s for s in load_scheme_files(SYNTHETIC_DIR)}
    index = SearchIndex(synthetic_passages(), get_embedder(get_settings()))
    retrieved: dict[str, list[Passage]] = {}
    for sid, scheme in schemes.items():
        query = f"{scheme.name.en} eligibility conditions income category who is eligible"
        retrieved[sid] = [h.passage for h in index.search(query, top_k=top_k, scheme_id=sid)]

    confusion: Counter[tuple[str, str]] = Counter()
    for line in PROFILES.read_text("utf-8").splitlines():
        row = json.loads(line)
        values = _plain_values(row["values"], date.fromisoformat(row["as_of"]))
        for sid, truth in row["expected"].items():
            passages = "\n".join(f"[page {p.page}] {p.text}" for p in retrieved[sid])
            answer = client.generate(
                "eligibility_baseline",
                BaselineAnswer,
                variables={
                    "scheme": schemes[sid].name.en,
                    "profile": json.dumps(values, ensure_ascii=False),
                    "passages": passages,
                },
                untrusted={"passages"},
            )
            confusion[(truth, answer.status)] += 1

    total = sum(confusion.values())
    correct = sum(n for (t, g), n in confusion.items() if t == g)
    false_eligible = sum(
        n for (t, g), n in confusion.items() if g == "ELIGIBLE" and t != "ELIGIBLE"
    )
    ebdi = sum(n for (t, g), n in confusion.items() if t == "ELIGIBLE_BUT_DOCUMENT_ISSUES")
    ebdi_as_eligible = confusion[("ELIGIBLE_BUT_DOCUMENT_ISSUES", "ELIGIBLE")]
    # fair view: count "eligible but documents need fixing" as eligible
    merged = {"ELIGIBLE_BUT_DOCUMENT_ISSUES": "ELIGIBLE"}
    lenient = sum(n for (t, g), n in confusion.items() if merged.get(t, t) == g)
    covered = sum(1 for sid in schemes if retrieved[sid])

    from app.evaluation.engine_eval import run as engine_run  # noqa: PLC0415

    engine = engine_run().data
    provider = client.provider.name
    reader = "LLM" if provider != "mock" else "mock GR reader (no LLM; see note)"
    md = (
        f"Same {total} profile × scheme pairs as above. RAG-only = hybrid search, top-{top_k} GR "
        f"passages of the scheme ({covered}/{len(schemes)} schemes had passages), then the "
        f"{reader} answers directly.\n\n"
        + md_table(
            [
                "System",
                "Accuracy (4 statuses)",
                "Accuracy if document issues count as eligible",
                "Wrong 'ELIGIBLE'",
                "Document problems missed",
            ],
            [
                [
                    "**Rule engine**",
                    f"**{pct(engine['accuracy'])}**",
                    "–",
                    f"**{engine['false_positives']}**",
                    "0",
                ],
                [
                    f"RAG-only ({provider})",
                    pct(correct / total),
                    pct(lenient / total),
                    false_eligible,
                    f"{ebdi_as_eligible}/{ebdi}",
                ],
            ],
        )
        + "\n\nConfusion matrix of the RAG-only baseline (rows = truth, columns = answer):\n\n"
        + md_table(
            ["truth \\ answer", *STATUSES],
            [[f"**{t}**", *[confusion[(t, g)] for g in STATUSES]] for t in STATUSES],
        )
        + "\n\nWhy the gap: a text answer cannot see whether the income certificate is from the "
        "right financial year, expired, or whether the caste validity certificate exists, so "
        'every "eligible but fix documents" case comes out as plain "eligible" (a student '
        "would apply with a document that gets rejected). The value conditions themselves are "
        "read correctly here, because top-5 retrieval found every eligibility page of these "
        "short synthetic GRs; with long real GRs a condition on a page that is not retrieved "
        "would be skipped silently. In mock mode the reader understands the same sentence "
        "patterns as the extractor, so this is a *best case* for RAG-only; run with a real LLM "
        "provider to measure an actual model."
    )
    return EvalResult(
        name="baseline",
        title="Baseline: RAG-only eligibility vs the rule engine",
        markdown=md,
        data={
            "provider": provider,
            "top_k": top_k,
            "pairs": total,
            "accuracy": correct / total,
            "accuracy_lenient": lenient / total,
            "false_eligible": false_eligible,
            "document_issues_missed": ebdi_as_eligible,
            "document_issue_cases": ebdi,
            "engine_accuracy": engine["accuracy"],
            "engine_false_positives": engine["false_positives"],
            "confusion": {f"{t}->{g}": n for (t, g), n in confusion.items()},
        },
    )
