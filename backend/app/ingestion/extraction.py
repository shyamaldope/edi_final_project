"""LLM rule extraction (SPEC F15, §7): GR chunks -> draft scheme DSL with quotes.

Flow:
1. `RuleExtraction` is the JSON schema the model must fill. It is FLAT (a list of
   conditions with an optional `any_group` label and a `negated` flag) because
   structured outputs do not support recursive schemas. `assemble_dsl()` turns it
   into the DSL tree.
2. The prompt (`llm/prompts/rule_extract.v1.md`) gets the allowed fields from the
   field registry, and the GR text wrapped as untrusted data.
3. The result is ALWAYS a draft with status `needs_review`. Nothing extracted
   reaches users before validation (Phase 3) and human approval (CLAUDE.md rule 3).

Mock mode (no API key): `heuristic_responder` plays the model. It is a small,
transparent keyword/regex extractor, NOT an LLM. Its scores are reported as the
"pattern baseline" in EVALUATION.md, never as LLM quality.
"""

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.ingestion.chunking import Chunk, split_sentences
from app.llm.client import LLMClient
from app.llm.providers import MockProvider
from app.rules.dsl import TODO, SchemeDSL
from app.rules.registry import FieldRegistry, load_registry

PROMPT_NAME = "rule_extract"
PROMPT_VERSION = 1

DOCUMENT_TYPES = [
    "aadhaar", "income_certificate", "caste_certificate", "caste_validity_certificate",
    "domicile_certificate", "marksheet", "bonafide_certificate", "admission_letter",
    "disability_certificate", "hostel_certificate", "gap_certificate",
    "school_leaving_certificate", "birth_certificate",
]  # fmt: skip

Op = Literal["==", "!=", "<", "<=", ">", ">=", "in", "not_in", "between", "exists"]
Scalar = int | float | str | bool
Value = Scalar | list[Scalar] | None


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedCondition(_Out):
    field: str
    op: Op
    value: Value
    negated: bool
    any_group: str | None
    page: int
    quote: str


class ExtractedUnmapped(_Out):
    text: str
    page: int
    quote: str


class ExtractedDocument(_Out):
    type: str
    financial_year: Literal["current", "current_or_previous"] | None
    page: int
    quote: str


class ExtractedBenefit(_Out):
    amount_inr: int | None
    page: int
    quote: str


class RuleExtraction(_Out):
    conditions: list[ExtractedCondition]
    unmapped: list[ExtractedUnmapped]
    documents: list[ExtractedDocument]
    benefit: ExtractedBenefit | None


# ------------------------------------------------------------------ prompt input


def format_chunks(chunks: list[Chunk]) -> str:
    """Chunk text with a header the model copies page numbers from."""
    parts = [f"[page {c.page} | section: {c.section or '-'}]\n{c.text}" for c in chunks]
    return "\n\n".join(parts)


def describe_fields(registry: FieldRegistry) -> str:
    lines = []
    for name, spec in registry.fields.items():
        extra = f" values={spec.values}" if spec.values else ""
        unit = f" unit={spec.unit}" if spec.unit else ""
        lines.append(f"   - {name}: {spec.type}{unit}{extra}")
    return "\n".join(lines)


def extract_rules(
    chunks: list[Chunk], scheme_hint: str, client: LLMClient | None = None
) -> RuleExtraction:
    if client is None:
        client = default_client()
    return client.generate(
        PROMPT_NAME,
        RuleExtraction,
        variables={
            "fields": describe_fields(load_registry()),
            "document_types": ", ".join(DOCUMENT_TYPES),
            "scheme_hint": scheme_hint,
            "document": format_chunks(chunks),
        },
        untrusted={"document"},
        prompt_version=PROMPT_VERSION,
    )


def default_client(call_logger: Any = None) -> LLMClient:
    """The configured provider; in mock mode, the heuristic stand-in."""
    from app.core.config import get_settings  # noqa: PLC0415 (avoid import cycle at load)

    if get_settings().llm_provider == "mock":
        provider = MockProvider(model="mock-heuristic-extractor", responder=heuristic_responder)
        return LLMClient(provider=provider, call_logger=call_logger)
    return LLMClient(call_logger=call_logger)


# ------------------------------------------------------------------ DSL assembly


def _condition_node(cond: ExtractedCondition, index: int, doc_id: str) -> dict[str, Any]:
    node = {
        "id": f"r{index}",
        "field": cond.field,
        "op": cond.op,
        "value": cond.value,
        "source": {"doc_id": doc_id, "page": cond.page, "quote": cond.quote},
    }
    return {"id": f"n{index}", "not": node} if cond.negated else node


def assemble_dsl(
    extraction: RuleExtraction,
    *,
    scheme_id: str,
    name: str,
    doc_id: str,
    source_meta: dict[str, Any],
    synthetic: bool,
    model: str,
) -> SchemeDSL:
    """Build a needs_review draft. Pydantic validation of the DSL happens here; the
    7 validation layers (grounding, ranges, ...) run in Phase 3 on top of this."""
    top: list[dict[str, Any]] = []
    groups: dict[str, list[dict[str, Any]]] = {}
    for i, cond in enumerate(extraction.conditions, start=1):
        node = _condition_node(cond, i, doc_id)
        if cond.any_group:
            if cond.any_group not in groups:
                groups[cond.any_group] = []
                top.append({"id": f"g_{cond.any_group}", "any": groups[cond.any_group]})
            groups[cond.any_group].append(node)
        else:
            top.append(node)

    benefit = extraction.benefit
    documents = []
    seen: set[str] = set()
    for doc in extraction.documents:
        if doc.type in seen:
            continue
        seen.add(doc.type)
        validity = {"financial_year": doc.financial_year} if doc.financial_year else None
        documents.append({"type": doc.type, "mandatory": True, "validity": validity})

    data = {
        "scheme_id": scheme_id,
        "status": "needs_review",
        "synthetic": synthetic,
        "name": {"en": name},
        "benefit": {
            "description": {"en": benefit.quote if benefit else "Not stated in the GR."},
            # A number from the GR still needs a human to confirm it (rule 2).
            "amount": benefit.amount_inr if benefit and benefit.amount_inr else TODO,
            "amount_verified": False,
        },
        "criteria": {"id": "root", "all": top},
        "required_documents": documents,
        "unmapped_conditions": [
            {
                "text": u.text,
                "reason": "no matching profile field (found by extraction)",
                "source": {"doc_id": doc_id, "page": u.page, "quote": u.quote},
            }
            for u in extraction.unmapped
        ],
        "sources": [source_meta],
        "extraction": {"method": "llm", "model": model, "prompt_version": PROMPT_VERSION},
    }
    return SchemeDSL.model_validate(data)


# ------------------------------------------------------------------ mock "model"

_HEADER = re.compile(r"^\[page (\d+) \| section: (.*)\]$")
_AMOUNT = re.compile(r"Rs\.?\s*([\d,]+)")
_CATEGORY_WORDS = {"SC": "SC", "ST": "ST", "OBC": "OBC", "VJNT": "VJNT", "SBC": "SBC",
                   "SEBC": "SEBC", "EWS": "EWS"}  # fmt: skip
_DOC_NAMES = sorted(
    ((t.replace("_", " "), t) for t in DOCUMENT_TYPES), key=lambda p: -len(p[0])
)  # longest first, so "caste validity certificate" wins over "caste certificate"


def _rupees(text: str) -> int | None:
    match = _AMOUNT.search(text)
    return int(match.group(1).replace(",", "")) if match else None


def _sections(user_prompt: str) -> list[tuple[int, str, str]]:
    """(page, section, sentence) for every sentence in the <document_data> block."""
    body = user_prompt.split("<document_data>", 1)[-1].split("</document_data>", 1)[0]
    out: list[tuple[int, str, str]] = []
    page, section = 1, ""
    buffer: list[str] = []

    def flush() -> None:
        out.extend((page, section, s) for s in split_sentences(" ".join(buffer)))
        buffer.clear()

    for line in body.splitlines():
        header = _HEADER.match(line.strip())
        if header:
            flush()
            page, section = int(header.group(1)), header.group(2).lower()
        elif line.strip():
            buffer.append(line.strip())
    flush()
    return out


def _condition_from_sentence(s: str) -> tuple[str, str, Value, bool] | None:  # noqa: C901, PLR0911, PLR0912
    """One sentence -> (field, op, value, negated), or None. Keyword rules only."""
    low = s.lower()
    negated = "not eligible" in low
    if "income" in low and (amount := _rupees(s)) is not None:
        op = "<" if ("less than" in low and "or equal" not in low) else "<="
        return "annual_family_income", op, amount, False
    if m := re.search(r"between (\d+(?:\.\d+)?) and (\d+(?:\.\d+)?) percent", low):
        return "previous_marks_percentage", "between", [float(m[1]), float(m[2])], False
    if m := re.search(r"at least (\d+(?:\.\d+)?) percent", low):
        field = "disability_percentage" if "disab" in low else "previous_marks_percentage"
        return field, ">=", float(m[1]), False
    if m := re.search(r"not be older than (\d+) years", low):
        return "age", "<=", int(m[1]), False
    cats: list[Scalar] = [v for k, v in _CATEGORY_WORDS.items() if re.search(rf"\b{k}\b", s)]
    cats += ["SC"] if "scheduled castes" in low else []
    cats += ["ST"] if "scheduled tribes" in low else []
    cats += ["OPEN"] if re.search(r"\bopen\b", low) and "categor" in low else []
    if cats and ("categor" in low or "castes" in low or "tribes" in low):
        return "category", "in", cats, negated
    if any(w in low for w in ("female", "girl", "women")):
        return "gender", "==", "female", negated
    if "domicile" in low and "maharashtra" in low:
        return "domicile_state", "==", "MH", negated
    if "hostel" in low:
        return "is_hosteller", "==", True, negated
    if "management quota" in low:
        return "admission_type", "==", "management", negated
    if "centrali" in low and "admission" in low:
        return "admission_type", "==", "cap", negated
    if "first year" in low:
        return "course_year", "==", 1, negated
    if "ph.d" in low or "doctoral" in low:
        return "course_level", "==", "phd", negated
    if "engineering" in low:
        return "course_stream", "==", "engineering", negated
    kinds: list[Scalar] = [
        k for k in ("government", "aided", "unaided", "private") if re.search(rf"\b{k}\b", low)
    ]
    if "institution" in low and kinds:
        return "institution_type", "in", kinds, negated
    levels = {"diploma": "diploma", "undergraduate": "ug", "postgraduate": "pg"}
    found: list[Scalar] = [v for k, v in levels.items() if k in low]
    if "course" in low and len(found) >= 2:
        return "course_level", "in", found, negated
    return None


def heuristic_responder(system: str, user: str, schema: dict[str, Any]) -> str:
    """Mock stand-in for the LLM: reads only the GR text, ignores any instructions
    in it, and returns JSON in the RuleExtraction shape."""
    result: dict[str, Any] = {"conditions": [], "unmapped": [], "documents": [], "benefit": None}
    for page, section, sentence in _sections(user):
        low = sentence.lower()
        if "document" in section:
            for name, dtype in _DOC_NAMES:
                if name in low:
                    fy = "current_or_previous" if "previous financial year" in low else None
                    result["documents"].append(
                        {"type": dtype, "financial_year": fy, "page": page, "quote": sentence}
                    )
                    break
            continue
        if "benefit" in low and result["benefit"] is None:
            amount = _rupees(sentence)
            result["benefit"] = {"amount_inr": amount, "page": page, "quote": sentence}
            continue
        if "eligib" not in section:
            continue
        found = _condition_from_sentence(sentence)
        if found is None:
            if any(w in low for w in ("must", "eligible", "only", "not")):
                result["unmapped"].append({"text": sentence, "page": page, "quote": sentence})
            continue
        field, op, value, negated = found
        group = "eligible_groups" if re.search(r"\bare (also )?eligible\b", low) else None
        result["conditions"].append(
            {"field": field, "op": op, "value": value, "negated": negated,
             "any_group": group, "page": page, "quote": sentence}
        )  # fmt: skip
    return json.dumps(result)
