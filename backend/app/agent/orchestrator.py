"""The assistant loop (SPEC F11).

    question -> check_input (refuse?) -> [planner -> tool]* (max 4) -> answer -> check_answer

The planner is the LLM (prompt `assistant.v1.md`) or, in mock mode, the rule-based
`planner_responder`. Either way it only sees tool results, wrapped as untrusted
<document_data>, and the guardrails check its final answer.
"""

import json
from typing import Any, Literal

from pydantic import BaseModel

from app.agent.guardrails import MESSAGES, Lang, check_answer, check_input, detect_lang
from app.agent.mock_planner import planner_responder
from app.agent.tools import TOOL_DESCRIPTIONS, AssistantContext, Citation, ToolOutput, run_tool
from app.llm.client import CallLogger, LLMClient, LLMOutputError
from app.llm.providers import MockProvider
from app.results.service import DISCLAIMER

PROMPT_NAME = "assistant"
MAX_TOOL_CALLS = 4


class AgentStep(BaseModel):
    """One planner reply. `args_json` is a JSON string so strict structured output
    (no free-form objects) can still carry any tool's arguments."""

    action: Literal["tool", "answer"]
    tool: str = ""
    args_json: str = "{}"
    answer: str = ""
    sources: list[str] = []


class ToolCall(BaseModel):
    tool: str
    args: dict[str, Any]
    ok: bool


class ChatReply(BaseModel):
    answer: str
    lang: Lang
    sources: list[Citation]
    tool_calls: list[ToolCall]
    guardrail: str | None = None  # which guardrail fired, if any
    disclaimer: str = DISCLAIMER


def default_client(call_logger: CallLogger | None = None) -> LLMClient:
    from app.core.config import get_settings  # noqa: PLC0415

    if get_settings().llm_provider == "mock":
        provider = MockProvider(model="mock-rule-planner", responder=planner_responder)
        return LLMClient(provider=provider, call_logger=call_logger, max_retries=0)
    return LLMClient(call_logger=call_logger)


def _history(outputs: list[ToolOutput]) -> str:
    return json.dumps([o.model_dump() for o in outputs], ensure_ascii=False, default=str)


def chat(question: str, ctx: AssistantContext, client: LLMClient | None = None) -> ChatReply:
    question = question.strip()
    lang = detect_lang(question)
    refusal = check_input(question)
    if refusal:
        return ChatReply(
            answer=MESSAGES[refusal][lang], lang=lang, sources=[], tool_calls=[], guardrail=refusal
        )
    client = client or default_client()
    outputs: list[ToolOutput] = []
    answer: AgentStep | None = None
    for _ in range(MAX_TOOL_CALLS + 1):  # up to 4 tool calls, then one answer
        try:
            step = client.generate(
                PROMPT_NAME,
                AgentStep,
                variables={
                    "tools": TOOL_DESCRIPTIONS,
                    "max_steps": str(MAX_TOOL_CALLS),
                    "lang": lang,
                    "question": question,
                    "history": _history(outputs),
                },
                untrusted={"history"},
            )
        except LLMOutputError:
            break
        if step.action == "answer":
            answer = step
            break
        if len(outputs) >= MAX_TOOL_CALLS:
            break  # the planner wants more tools than allowed: no answer
        try:
            args = json.loads(step.args_json or "{}")
        except json.JSONDecodeError:
            args = None
        if not isinstance(args, dict):
            outputs.append(ToolOutput(tool=step.tool, args={}, error="bad_args"))
            continue
        outputs.append(run_tool(ctx, step.tool, args))

    citations = {c.id: c for o in outputs if not o.error for c in o.citations}
    tools_used = {o.tool for o in outputs if not o.error}
    calls = [ToolCall(tool=o.tool, args=o.args, ok=o.error is None) for o in outputs]
    if answer is None:
        return ChatReply(
            answer=MESSAGES["dont_know"][lang],
            lang=lang,
            sources=[],
            tool_calls=calls,
            guardrail="no_answer",
        )
    text, kept, guard = check_answer(
        answer.answer, answer.sources, set(citations), tools_used, lang
    )
    return ChatReply(
        answer=text,
        lang=lang,
        sources=[citations[c] for c in dict.fromkeys(kept)],
        tool_calls=calls,
        guardrail=guard,
    )
