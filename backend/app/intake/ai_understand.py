"""Gemini understanding of a student's free-form text (journey v2, J2, decision 3).

Used only when the J1 gate allows it (app/llm/gemini_gate.py: configured, GEMINI_TIER,
current ai_cloud consent, confirmed age 18+). Otherwise the deterministic parser
(understand.py) is used. The result has the same shape either way: candidate values that
the student confirms. Gemini never returns, explains or influences an eligibility decision.

Safety on the way out:
  * only the student's TEXT is sent (never audio), Aadhaar masked by LLMClient,
    wrapped as untrusted data (prompt-injection defence);
  * a strict JSON schema; any field that is not an allowed registry field is dropped;
  * every value is converted to the registry type and must pass the registry check;
  * the same plausibility checks and confirmation as the deterministic path follow.

In mock mode (tests, no key) the provider's responder returns the deterministic result,
so the whole path runs offline.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.intake.understand import FreeParse, parse_free_text
from app.llm.client import LLMClient, LLMOutputError, LLMUnavailableError, db_call_logger
from app.llm.providers import gemini_from_settings
from app.rules.registry import FieldRegistry, load_registry

PROMPT = "intake_understand"

# The fields Gemini may return: the ones the deterministic parser understands too.
ALLOWED_FIELDS = (
    "course_level",
    "course_stream",
    "course_year",
    "school_class",
    "degree_name",
    "gender",
    "category",
    "minority_community",
    "annual_family_income",
    "date_of_birth",
    "domicile_state",
    "has_disability",
    "disability_percentage",
    "previous_marks_percentage",
    "is_hosteller",
    "marital_status",
    "admission_type",
    "parent_ex_serviceman",
    "parent_freedom_fighter",
)


class AICandidate(BaseModel):
    field: str
    value: str
    snippet: str = ""


class AIUnderstanding(BaseModel):
    candidates: list[AICandidate] = []
    unclear: list[str] = []
    stated_age: int | None = None


def field_list(registry: FieldRegistry) -> str:
    lines = []
    for name in ALLOWED_FIELDS:
        spec = registry.fields[name]
        allowed = f" ({', '.join(str(v) for v in spec.values)})" if spec.values else ""
        lines.append(f"   - {name}: {spec.type}{allowed}")
    return "\n".join(lines)


def to_registry_value(field: str, raw: str, registry: FieldRegistry) -> Any:
    """The model's string -> the registry type. None if it does not fit (then dropped)."""
    spec = registry.fields.get(field)
    if spec is None or field not in ALLOWED_FIELDS:
        return None
    text = raw.strip()
    value: Any
    try:
        if spec.type == "integer":
            value = int(float(text.replace(",", "")))
        elif spec.type == "number":
            value = float(text.replace(",", ""))
        elif spec.type == "boolean":
            if text.lower() not in ("true", "false"):
                return None
            value = text.lower() == "true"
        elif spec.type == "date":
            value = date.fromisoformat(text)
        elif spec.type == "enum":
            match = [v for v in spec.values or [] if str(v).lower() == text.lower()]
            if not match:
                return None
            value = match[0]
        else:
            value = text
    except ValueError:
        return None
    if not spec.accepts(value):
        return None
    return value.isoformat() if isinstance(value, date) else value


def from_ai(result: AIUnderstanding, registry: FieldRegistry) -> FreeParse:
    out = FreeParse(stated_age=result.stated_age)
    for cand in result.candidates:
        value = to_registry_value(cand.field, cand.value, registry)
        if value is not None:
            out.values.setdefault(cand.field, value)
    for name in result.unclear:
        if name in ALLOWED_FIELDS:
            out.unclear[name] = "several_levels" if name == "course_level" else "no_unit"
            out.values.pop(name, None)
    return out


def mock_responder(system: str, user: str, json_schema: dict[str, Any]) -> str:
    """Offline stand-in: the deterministic parser's answer, in the model's format."""
    text = user.split("<document_data>", 1)[-1].split("</document_data>", 1)[0]
    parsed = parse_free_text(text)
    return json.dumps(
        {
            "candidates": [
                {"field": k, "value": str(v).lower() if isinstance(v, bool) else str(v)}
                for k, v in parsed.values.items()
                if k in ALLOWED_FIELDS
            ],
            "unclear": list(parsed.unclear),
            "stated_age": parsed.stated_age,
        }
    )


def ai_text_client(db: Session) -> LLMClient:
    """The Gemini client (same model as document reading); every call logged, metadata only."""
    return LLMClient(provider=gemini_from_settings(get_settings()), call_logger=db_call_logger(db))


def understand_with_ai(db: Session, text: str, client: LLMClient | None = None) -> FreeParse | None:
    """Gemini's understanding, or None if it gave no usable answer (caller falls back)."""
    registry = load_registry()
    llm = client or ai_text_client(db)
    try:
        result = llm.generate(
            PROMPT,
            AIUnderstanding,
            variables={"fields": field_list(registry), "text": text},
            untrusted={"text"},
        )
    except (LLMUnavailableError, LLMOutputError):
        return None
    return from_ai(result, registry)
