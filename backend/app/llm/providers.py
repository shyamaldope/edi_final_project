"""LLM providers (SPEC §7).

A provider does one thing: take a system + user prompt and a JSON schema, and return
the model's raw text plus token counts. Everything else (prompt loading, PII masking,
validation, retries, logging) lives in `client.py`, so it is the same for every provider.

Providers:
  * MockProvider: offline and deterministic, the default (CLAUDE.md rule 7).
  * ClaudeProvider: Anthropic Messages API with structured outputs. Optional: it needs
    `pip install -e ".[claude]"` and credentials (ANTHROPIC_API_KEY or `ant auth login`).
    Never used by tests. Gemini / Ollama are not implemented (see PROGRESS.md).
"""

import json
from collections import deque
from collections.abc import Callable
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


# A function that plays the model in mock mode: (system, user, schema) -> JSON text.
Responder = Callable[[str, str, dict[str, Any]], str]


class MockProvider:
    """Deterministic offline provider for tests and demos.

    * If `responses` were queued, they are returned in order (useful to test retries
      with deliberately broken output).
    * Else, if a `responder` was given, it produces the answer. Features use this to
      plug in a transparent rule-based stand-in (e.g. the heuristic GR extractor),
      so the full pipeline runs offline with meaningful output.
    * Otherwise it builds a minimal valid example from the JSON schema.
    The same input always gives the same output.
    """

    name = "mock"

    def __init__(
        self,
        model: str = "mock-1",
        responses: list[str] | None = None,
        responder: Responder | None = None,
    ) -> None:
        self.model = model
        self._queued: deque[str] = deque(responses or [])
        self.responder = responder
        self.calls: list[tuple[str, str]] = []  # (system, user) of every call, for tests

    def complete_json(
        self, system: str, user: str, json_schema: dict[str, Any]
    ) -> ProviderResponse:
        self.calls.append((system, user))
        if self._queued:
            text = self._queued.popleft()
        elif self.responder is not None:
            text = self.responder(system, user, json_schema)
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


# JSON-schema keywords that structured outputs do not accept. Pydantic adds some of
# them (e.g. `minimum` from `ge=`); we drop them here and Pydantic still checks them
# when LLMClient validates the answer.
_UNSUPPORTED_KEYS = {
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "minItems", "maxItems", "default", "pattern",
}  # fmt: skip


def strict_schema(schema: Any) -> Any:
    """Copy a JSON schema into the form structured outputs accept: unsupported
    keywords removed and `additionalProperties: false` on every object."""
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: strict_schema(v) for k, v in schema.items() if k not in _UNSUPPORTED_KEYS}
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


class ClaudeProvider:
    """Anthropic Messages API with structured outputs (`output_config.format`).

    `client` can be injected (tests pass a fake). Otherwise the official SDK is
    imported lazily, so the package is only needed when this provider is selected.
    """

    name = "claude"
    DEFAULT_MODEL = "claude-opus-5-5"

    def __init__(self, model: str | None = None, client: Any = None) -> None:
        self.model = model or self.DEFAULT_MODEL
        if client is None:
            try:
                import anthropic  # noqa: PLC0415 (optional dependency)
            except ImportError as exc:
                raise ProviderNotConfiguredError(
                    'LLM_PROVIDER=claude needs the SDK: pip install -e ".[claude]"'
                ) from exc
            client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY or `ant auth login`
        self._client = client

    def complete_json(
        self, system: str, user: str, json_schema: dict[str, Any]
    ) -> ProviderResponse:
        # Server-side refusal fallback (beta): if the model declines, the API retries
        # on a fallback model chosen by refusal category, in the same request.
        response = self._client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            model=self.model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": strict_schema(json_schema)}},
        )
        if response.stop_reason == "refusal":
            text = ""  # fails validation -> LLMClient retries, then raises
        else:
            text = next((b.text for b in response.content if b.type == "text"), "")
        return ProviderResponse(
            text=text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


def get_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "mock":
        return MockProvider(model=settings.llm_model)
    if settings.llm_provider == "claude":
        model = None if settings.llm_model.startswith("mock") else settings.llm_model
        return ClaudeProvider(model=model)
    raise ProviderNotConfiguredError(
        f"LLM provider '{settings.llm_provider}' is not implemented. "
        "Use LLM_PROVIDER=mock (default) or claude."
    )
