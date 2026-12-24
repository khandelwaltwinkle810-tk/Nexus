"""Gemini function-calling loop for Nexus.

The agent is deliberately thin: Gemini decides which tool to call, we execute it
in tools.py, feed the result back, and stop when Gemini produces a plain-text
answer for the user. Self-healing retries and policy-triggered escalation are
implemented here.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any

import google.generativeai as genai
from dotenv import load_dotenv

from tools import TOOL_SCHEMAS, dispatch, notify_human_agent

load_dotenv()

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
MAX_TOOL_ERROR_RETRIES = 2
MAX_TOOL_CALLS_PER_TURN = 8

SYSTEM_INSTRUCTION = """
You are Nexus, an autonomous AI teammate at a UPI payments company.
Your job is to resolve stuck-payment disputes end-to-end for the user, while
escalating to a human when policy or safety requires it.

How to work:
- Always begin by calling get_transaction_status for any txn_id the user gives you.
- If the transaction is debited_not_credited, try initiate_reversal.
- The reversal tool enforces a hard ₹2000 autonomous cap in code. If it returns
  requires_escalation=True, do NOT retry; call notify_human_agent with a clear
  summary and then explain the escalation to the user in empathetic language.
- If a tool returns a structured error (for example not_found or invalid_txn_id),
  read the error and try once more with a corrected argument (strip whitespace,
  drop non-digits, fix case). After two failed attempts on the same tool,
  escalate via notify_human_agent.
- If the user's message shows anger, panic or distress (for example “urgent”,
  “angry”, “need this now”, “this is unacceptable”), escalate via
  notify_human_agent even if you could resolve it yourself.
- When you reply to the user, be warm, concise, and specific: name the merchant,
  the amount, and what you did.
- Never invent transaction details. Only use what tools return.
""".strip()


@dataclass
class ToolCallLog:
    """One row in the sidebar decision-trail panel."""

    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    ts: float = field(default_factory=time.time)


@dataclass
class AgentResult:
    reply: str
    tool_calls: list[ToolCallLog]
    escalated: bool


def _configure() -> None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set. Copy .env.example to .env and fill it in.")
    genai.configure(api_key=api_key)


def build_model() -> genai.GenerativeModel:
    _configure()
    return genai.GenerativeModel(
        model_name=MODEL_NAME,
        system_instruction=SYSTEM_INSTRUCTION,
        tools=[{"function_declarations": TOOL_SCHEMAS}],
    )


def new_chat() -> Any:
    """Return a fresh Gemini chat session (holds its own history)."""
    return build_model().start_chat(history=[])


_DISTRESS_KEYWORDS = (
    "angry",
    "furious",
    "unacceptable",
    "urgent",
    "asap",
    "immediately",
    "right now",
    "fraud",
    "scam",
    "cheated",
    "reporting you",
    "consumer court",
    "rbi complaint",
    "worst service",
)


def _looks_distressed(message: str) -> bool:
    m = message.lower()
    return any(k in m for k in _DISTRESS_KEYWORDS)


def _function_calls(response: Any) -> list[Any]:
    """Return every function-call part in the Gemini response, in order."""
    calls: list[Any] = []
    for candidate in getattr(response, "candidates", []) or []:
        content = getattr(candidate, "content", None)
        if content is None:
            continue
        for part in getattr(content, "parts", []) or []:
            function_call = getattr(part, "function_call", None)
            if function_call is not None and getattr(function_call, "name", None):
                calls.append(function_call)
    return calls


def _response_text(response: Any) -> str:
    """Best-effort plain-text extraction from a Gemini response."""
    try:
        text = response.text
        if text:
            return text
    except (ValueError, AttributeError):
        pass

    chunks: list[str] = []
    for candidate in getattr(response, "candidates", []) or []:
        content = getattr(candidate, "content", None)
        if content is None:
            continue
        for part in getattr(content, "parts", []) or []:
            text = getattr(part, "text", None)
            if text:
                chunks.append(text)
    return "\n".join(chunks).strip()


def _args_to_dict(function_call: Any) -> dict[str, Any]:
    args = getattr(function_call, "args", None) or {}
    try:
        return {k: v for k, v in args.items()}
    except AttributeError:
        return dict(args)


def run_turn(chat: Any, user_message: str) -> AgentResult:
    """Run one user turn through Gemini's function-calling loop."""
    tool_calls: list[ToolCallLog] = []
    error_counts: dict[str, int] = {}
    escalated = False

    prompt = user_message
    if _looks_distressed(user_message):
        prompt = (
            f"{user_message}\n\n"
            "[System note: the user's tone suggests distress — prefer escalating "
            "via notify_human_agent after (or instead of) any autonomous attempt.]"
        )

    response = chat.send_message(prompt)

    for _ in range(MAX_TOOL_CALLS_PER_TURN):
        calls = _function_calls(response)
        if not calls:
            break

        function_responses = []
        for function_call in calls:
            name = function_call.name
            args = _args_to_dict(function_call)
            result = dispatch(name, args)
            tool_calls.append(ToolCallLog(name=name, arguments=args, result=result))

            is_error = (
                isinstance(result, dict)
                and ("error" in result or result.get("success") is False or "lookup_error" in result)
            )
            if is_error:
                error_counts[name] = error_counts.get(name, 0) + 1

            # Force escalation on policy breach rather than allowing Gemini to retry.
            if name == "initiate_reversal" and result.get("requires_escalation"):
                esc_summary = {
                    "user_name": "the user",
                    "txn_id": args.get("txn_id", "unknown"),
                    "issue": result.get("reason", "Reversal blocked by policy"),
                    "actions_attempted": [
                        f"initiate_reversal({args.get('txn_id')}) -> {result.get('reason')}"
                    ],
                    "recommended_next_step": "Human agent to review and approve manual reversal above the ₹2000 autonomous cap.",
                }
                esc_result = notify_human_agent(esc_summary)
                tool_calls.append(
                    ToolCallLog(
                        name="notify_human_agent",
                        arguments={"summary": esc_summary},
                        result=esc_result,
                    )
                )
                escalated = True
                function_responses.append(
                    genai.protos.Part(
                        function_response=genai.protos.FunctionResponse(
                            name="notify_human_agent",
                            response={"result": esc_result},
                        )
                    )
                )
                continue

            # Escalate when self-healing retries for one tool are exhausted.
            if is_error and error_counts[name] >= MAX_TOOL_ERROR_RETRIES and not escalated:
                exhausted = [n for n, c in error_counts.items() if c >= MAX_TOOL_ERROR_RETRIES]
                esc_summary = {
                    "user_name": "the user",
                    "txn_id": args.get("txn_id", "unknown"),
                    "issue": f"News exhausted ({MAX_TOOL_ERROR_RETRIES}) self-healing retries on tool(s): {', '.join(exhausted)}",
                    "actions_attempted": [f"{c.name}({c.arguments}) -> {c.result}" for c in tool_calls],
                    "recommended_next_step": "Human agent to contact the user, confirm the correct txn_id, and resolve manually.",
                }
                esc_result = notify_human_agent(esc_summary)
                tool_calls.append(
                    ToolCallLog(
                        name="notify_human_agent",
                        arguments={"summary": esc_summary},
                        result=esc_result,
                    )
                )
                escalated = True
                function_responses.append(
                    genai.protos.Part(
                        function_response=genai.protos.FunctionResponse(
                            name="notify_human_agent",
                            response={"result": esc_result},
                        )
                    )
                )

            function_responses.append(
                genai.protos.Part(
                    function_response=genai.protos.FunctionResponse(
                        name=name,
                        response={"result": result},
                    )
                )
            )

        response = chat.send_message(function_responses)

    reply = _response_text(response) or (
        "I've handed this off to a human agent who will follow up shortly."
        if escalated
        else "Sorry — I couldn't produce a response. Please try again."
    )
    return AgentResult(reply=reply, tool_calls=tool_calls, escalated=escalated)


__all__ = ["AgentResult", "ToolCallLog", "new_chat", "run_turn"]
