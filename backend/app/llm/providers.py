"""LLM providers (SPEC §7).

A provider does one thing: take a system + user prompt and a JSON schema, and return
the model's raw text plus token counts. Everything else (prompt loading, PII masking,
validation, retries, logging) lives in `client.py`, so it is the same for every provider.

Phase 0 ships only the MockProvider, so the whole system runs offline (CLAUDE.md
rule 7). Real providers (Claude / Gemini / Ollama) are added in Phase 2.
"""

import json
from collections import deque
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import Settings


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    input_tokens: int
    output_tokens: int


class LLMProvider(Protocol):
    name: str
    model: str

    def complete_json(
        self, system: str, user: str, json_schema: dict[str, Any]
    ) -> ProviderResponse:
        """Return the model's answer as JSON text that should match `json_schema`."""
        ...


class ProviderNotConfiguredError(Exception):
    pass


def _rough_token_count(text: str) -> int:
    return len(text.split())


class MockProvider:
    """Deterministic offline provider for tests and demos.

    * If `responses` were queued, they are returned in order (useful to test retries
      with deliberately broken output).
    * Otherwise it builds a minimal valid example from the JSON schema.
    The same input always gives the same output.
    """

    name = "mock"

    def __init__(self, model: str = "mock-1", responses: list[str] | None = None) -> None:
        self.model = model
        self._queued: deque[str] = deque(responses or [])
        self.calls: list[tuple[str, str]] = []  # (system, user) of every call, for tests

    def complete_json(
        self, system: str, user: str, json_schema: dict[str, Any]
    ) -> ProviderResponse:
        self.calls.append((system, user))
        if self._queued:
            text = self._queued.popleft()
        else:
            text = json.dumps(example_from_schema(json_schema, json_schema))
        return ProviderResponse(
            text=text,
            input_tokens=_rough_token_count(system) + _rough_token_count(user),
            output_tokens=_rough_token_count(text),
        )


def example_from_schema(schema: dict[str, Any], root: dict[str, Any]) -> Any:
    """Build a simple value that satisfies a (Pydantic-generated) JSON schema."""
    if "$ref" in schema:  # e.g. "#/$defs/Field"
        ref_name = schema["$ref"].split("/")[-1]
        return example_from_schema(root["$defs"][ref_name], root)
    if "default" in schema:
        return schema["default"]
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:  # Optional[X] etc.: use the first non-null option
        options = [s for s in schema["anyOf"] if s.get("type") != "null"]
        return example_from_schema(options[0], root) if options else None

    kind = schema.get("type")
    if kind == "object":
        props = schema.get("properties", {})
        return {key: example_from_schema(sub, root) for key, sub in props.items()}
    if kind == "array":
        return [example_from_schema(schema.get("items", {}), root)]
    if kind == "string":
        return "mock"
    if kind == "integer":
        return max(0, int(schema.get("minimum", 0)))
    if kind == "number":
        return float(schema.get("minimum", 0.0))
    if kind == "boolean":
        return False
    return None


def get_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "mock":
        return MockProvider(model=settings.llm_model)
    raise ProviderNotConfiguredError(
        f"LLM provider '{settings.llm_provider}' is not available yet (added in Phase 2). "
        "Use LLM_PROVIDER=mock."
    )
