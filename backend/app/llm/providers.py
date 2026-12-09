"""LLM providers (SPEC §7).

A provider does one thing: take a system + user prompt and a JSON schema, and return
the model's raw text plus token counts. Everything else (prompt loading, PII masking,
validation, retries, logging) lives in `client.py`, so it is the same for every provider.

Providers:
  * MockProvider: offline and deterministic, the default (CLAUDE.md rule 7).
  * ClaudeProvider: Anthropic Messages API with structured outputs. Optional: it needs
    `pip install -e ".[claude]"` and credentials (ANTHROPIC_API_KEY or `ant auth login`).
    Never used by tests.
  * GeminiProvider: Google Gemini API (REST over httpx, no extra SDK), JSON output with
    a response schema, optional page images ("attachments") for document reading. Needs
    GEMINI_API_KEY. Tests use a fake HTTP transport; real calls only in the opt-in
    smoke test (scripts/gemini_smoke.py, tests marked real_gemini).
"""

import base64
import copy
import json
import logging
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Attachment:
    """A file sent WITH the prompt (a page image). Only providers that can read images
    use it; the others ignore it. The caller is responsible for redacting it first."""

    mime: str
    data: bytes


class LLMProvider(Protocol):
    name: str
    model: str

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        attachments: list[Attachment] | None = None,
    ) -> ProviderResponse:
        """Return the model's answer as JSON text that should match `json_schema`."""
        ...


class ProviderNotConfiguredError(Exception):
    pass


class ProviderUnavailableError(Exception):
    """The provider could not answer (not a bad answer: no answer at all).

    `code` is one of: quota, timeout, auth, server, network, bad_request, blocked.
    Callers fall back to the offline path and tell the user why (an i18n key).
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}"[:300])
        self.code = code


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
        self.attachments: list[list[Attachment]] = []  # what each call was sent, for tests

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        attachments: list[Attachment] | None = None,
    ) -> ProviderResponse:
        self.calls.append((system, user))
        self.attachments.append(list(attachments or []))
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
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        attachments: list[Attachment] | None = None,  # not used: text only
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


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Replace every {"$ref": "#/$defs/X"} by a copy of X and drop $defs (Gemini's
    response schema is simplest without references). Unsupported keywords are removed."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
        return {
            k: walk(v)
            for k, v in node.items()
            if k not in _UNSUPPORTED_KEYS and k not in ("$defs", "title", "additionalProperties")
        }

    out: dict[str, Any] = walk(schema)
    return out


class GeminiProvider:
    """Google Gemini `generateContent` over HTTPS (httpx). No SDK needed.

    * The key goes in the `x-goog-api-key` header, never in the URL (URLs end up in logs).
    * JSON output: `responseMimeType=application/json` + `responseJsonSchema`. If the API
      rejects the schema (400), the request is sent once more without it; the answer is
      validated by Pydantic in LLMClient either way.
    * Errors become ProviderUnavailableError(code). 5xx / timeouts are retried once;
      a quota error (429) is not retried (it would only burn more quota).
    * `transport` lets tests inject an httpx.MockTransport (no network).
    """

    name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        timeout_s: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        retry_wait_s: float = 1.5,
        thinking: str = "",
    ) -> None:
        if not api_key:
            raise ProviderNotConfiguredError("GEMINI_API_KEY is not set")
        self.model = model
        self._key = api_key
        self._retry_wait_s = retry_wait_s
        self.thinking = thinking  # "" = model default; dropped if the model rejects it
        self._http = httpx.Client(timeout=timeout_s, transport=transport)

    def _body(
        self, system: str, user: str, schema: dict[str, Any] | None, attachments: list[Attachment]
    ) -> dict[str, Any]:
        parts: list[dict[str, Any]] = [{"text": user}]
        for a in attachments:
            parts.append(
                {"inlineData": {"mimeType": a.mime, "data": base64.b64encode(a.data).decode()}}
            )
        config: dict[str, Any] = {"temperature": 0, "responseMimeType": "application/json"}
        if schema is not None:
            config["responseJsonSchema"] = schema
        if self.thinking:
            config["thinkingConfig"] = {"thinkingLevel": self.thinking}
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": config,
        }

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        url = f"{self.BASE_URL}/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self._key, "Content-Type": "application/json"}
        last: Exception | None = None
        for attempt in range(2):
            try:
                response = self._http.post(url, json=body, headers=headers)
            except httpx.TimeoutException as exc:
                last = ProviderUnavailableError("timeout", type(exc).__name__)
            except httpx.TransportError as exc:
                last = ProviderUnavailableError("network", type(exc).__name__)
            else:
                if response.status_code < 500:
                    return response
                last = ProviderUnavailableError("server", f"HTTP {response.status_code}")
            if attempt == 0:
                time.sleep(self._retry_wait_s)
        raise last or ProviderUnavailableError("network", "no response")

    @staticmethod
    def _error(response: httpx.Response) -> ProviderUnavailableError:
        try:
            message = str(response.json().get("error", {}).get("message", ""))[:200]
        except ValueError:
            message = ""
        code = {429: "quota", 401: "auth", 403: "auth"}.get(response.status_code, "bad_request")
        return ProviderUnavailableError(code, f"HTTP {response.status_code} {message}")

    def complete_json(
        self,
        system: str,
        user: str,
        json_schema: dict[str, Any],
        attachments: list[Attachment] | None = None,
    ) -> ProviderResponse:
        schema = inline_refs(json_schema)
        response = self._post(self._body(system, user, schema, list(attachments or [])))
        if response.status_code == 400 and "thinking" in response.text.lower() and self.thinking:
            logger.warning("Gemini model rejected thinkingConfig; retrying without it")
            self.thinking = ""
            response = self._post(self._body(system, user, schema, list(attachments or [])))
        if response.status_code == 400 and "schema" in response.text.lower():
            logger.warning("Gemini rejected the response schema; retrying without it")
            schema_text = json.dumps(schema)
            response = self._post(
                self._body(
                    system + "\n\nThe JSON must match this schema:\n" + schema_text,
                    user,
                    None,
                    list(attachments or []),
                )
            )
        if response.status_code != 200:
            raise self._error(response)
        data = response.json()
        usage = data.get("usageMetadata", {})
        tokens_in = int(usage.get("promptTokenCount", 0))
        tokens_out = int(usage.get("candidatesTokenCount", 0))
        if data.get("promptFeedback", {}).get("blockReason"):
            raise ProviderUnavailableError("blocked", str(data["promptFeedback"]["blockReason"]))
        candidates = data.get("candidates") or []
        if not candidates:
            return ProviderResponse("", tokens_in, tokens_out)  # -> invalid -> retry/fail
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if candidates[0].get("finishReason") in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT"):
            raise ProviderUnavailableError("blocked", str(candidates[0].get("finishReason")))
        return ProviderResponse(text, tokens_in, tokens_out)


def gemini_from_settings(settings: Settings) -> GeminiProvider:
    return GeminiProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
        timeout_s=settings.gemini_timeout_s,
        thinking=settings.gemini_thinking,
    )


def get_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "mock":
        return MockProvider(model=settings.llm_model)
    if settings.llm_provider == "claude":
        model = None if settings.llm_model.startswith("mock") else settings.llm_model
        return ClaudeProvider(model=model)
    if settings.llm_provider == "gemini":
        return gemini_from_settings(settings)
    raise ProviderNotConfiguredError(
        f"LLM provider '{settings.llm_provider}' is not implemented. "
        "Use LLM_PROVIDER=mock (default), claude or gemini."
    )
