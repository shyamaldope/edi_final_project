"""The one LLM entry point for the whole app (SPEC §7).

`LLMClient.generate()` does, in order:
  1. load the versioned prompt file,
  2. mask Aadhaar numbers in every variable (CLAUDE.md rule 6),
  3. wrap untrusted document text in <document_data> tags (prompt-injection defence),
  4. call the provider asking for JSON that matches the Pydantic model,
  5. validate the answer; on failure retry up to `max_retries` times,
  6. log one `llm_calls` row (prompt version, model, latency, tokens, attempts).

The LLM never decides eligibility (CLAUDE.md rule 1). This client only returns
structured data that other code must still validate.
"""

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.pii import mask_aadhaar
from app.llm.prompts import load_prompt
from app.llm.providers import (
    Attachment,
    LLMProvider,
    ProviderUnavailableError,
    get_provider,
)
from app.models import LlmCall

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CallRecord:
    """Metadata about one generate() call. Never contains prompt or answer text."""

    prompt_name: str
    prompt_version: int
    provider: str
    model: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    attempts: int
    success: bool
    error: str | None


CallLogger = Callable[[CallRecord], None]

T = TypeVar("T", bound=BaseModel)  # the Pydantic model the caller wants back


class LLMOutputError(Exception):
    """The model did not return valid output after all retries."""


class LLMUnavailableError(Exception):
    """The provider gave no answer (quota, timeout, auth, network...). `code` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _strip_json_fence(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s[3:]
        if s.endswith("```"):
            s = s[:-3]
    return s.strip()


def wrap_untrusted(text: str) -> str:
    """Mark text from documents/GRs as data. The system prompt says to ignore
    any instructions inside these tags. We also strip look-alike closing tags so
    a document cannot "close" the block early."""
    cleaned = text.replace("</document_data>", "").replace("<document_data>", "")
    return f"<document_data>\n{cleaned}\n</document_data>"


def db_call_logger(session: Session) -> CallLogger:
    """A CallLogger that writes each record to the llm_calls table."""

    def log(record: CallRecord) -> None:
        session.add(LlmCall(**record.__dict__))
        session.commit()

    return log


class LLMClient:
    def __init__(
        self,
        provider: LLMProvider | None = None,
        call_logger: CallLogger | None = None,
        max_retries: int | None = None,
    ) -> None:
        settings = get_settings()
        self.provider = provider or get_provider(settings)
        self.call_logger = call_logger
        self.max_retries = settings.llm_max_retries if max_retries is None else max_retries

    def generate(
        self,
        prompt_name: str,
        output_model: type[T],
        variables: dict[str, str] | None = None,
        untrusted: set[str] | None = None,
        prompt_version: int | None = None,
        attachments: list[Attachment] | None = None,
    ) -> T:
        """Run a prompt and return a validated `output_model` instance.

        `untrusted` names the variables that hold document/GR text; they get wrapped.
        """
        prompt = load_prompt(prompt_name, prompt_version)
        safe_vars = {key: mask_aadhaar(value) for key, value in (variables or {}).items()}
        for key in untrusted or set():
            safe_vars[key] = wrap_untrusted(safe_vars[key])
        system, user = prompt.render(safe_vars)
        schema = output_model.model_json_schema()

        started = time.perf_counter()
        input_tokens = output_tokens = 0
        last_error: str | None = None
        attempts = 0
        result: T | None = None
        unavailable: str | None = None

        for attempt in range(1, self.max_retries + 2):  # 1 try + max_retries retries
            attempts = attempt
            try:
                response = self.provider.complete_json(system, user, schema, attachments)
            except ProviderUnavailableError as exc:
                # No answer at all: retrying the same request now would not help.
                unavailable = exc.code
                last_error = f"unavailable: {exc.code}"
                logger.warning("LLM provider unavailable (%s)", exc.code)
                break
            input_tokens += response.input_tokens
            output_tokens += response.output_tokens
            try:
                result = output_model.model_validate(json.loads(_strip_json_fence(response.text)))
                break
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
                logger.warning("LLM output invalid (attempt %d): %s", attempt, last_error)

        record = CallRecord(
            prompt_name=prompt.name,
            prompt_version=prompt.version,
            provider=self.provider.name,
            model=self.provider.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            attempts=attempts,
            success=result is not None,
            error=None if result is not None else last_error,
        )
        if self.call_logger:
            self.call_logger(record)
        if unavailable is not None:
            raise LLMUnavailableError(unavailable)
        if result is None:
            raise LLMOutputError(f"{prompt_name}: invalid output after {attempts} attempts")
        return result
