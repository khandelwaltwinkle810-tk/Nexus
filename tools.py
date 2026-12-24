"""Nexus tools + Gemini function-calling schemas.

The autonomous-reversal policy (INR 2,000 cap) is enforced inside the tool,
not merely in the LLM prompt. The tool is the authority.
"""
from __future__ import annotations

import json
import os
from typing import Any

import requests

from db import get_connection

AUTONOMOUS_REVERSAL_LIMIT_INR = 2000.0


def get_transaction_status(txn_id: str) -> dict[str, Any]:
    """Look up a UPI transaction and return its status and key details."""
    if not isinstance(txn_id, str) or not txn_id.strip():
        return {
            "error": "invalid_txn_id",
            "message": "txn_id must be a non-empty string",
            "received": repr(txn_id),
        }

    cleaned = txn_id.strip()
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT txn_id, user_name, merchant_name, amount, status,
                   reversal_applied, timestamp
            FROM transactions
            WHERE txn_id = ?
            """,
            (cleaned,),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return {
            "error": "not_found",
            "message": f"No transaction with txn_id={cleaned}.",
            "hint": "If the user typed the ID, try trimming whitespace or asking them to re-check.",
            "queried_txn_id": cleaned,
        }

    return {
        "txn_id": row["txn_id"],
        "user_name": row["user_name"],
        "merchant_name": row["merchant_name"],
        "amount": row["amount"],
        "status": row["status"],
        "reversal_applied": bool(row["reversal_applied"]),
        "timestamp": row["timestamp"],
    }


def initiate_reversal(txn_id: str) -> dict[str, Any]:
    """Attempt an automatic reversal of a stuck UPI debit."""
    lookup = get_transaction_status(txn_id)
    if "error" in lookup:
        # Bubble the lookup error up unchanged so the agent can self-heal.
        return {
            "success": False,
            "reason": lookup["message"],
            "lookup_error": lookup,
        }

    # Guardrail 1: only stuck debits are reversible.
    if lookup["status"] != "debited_not_credited":
        return {
            "success": False,
            "reason": "not eligible for reversal",
            "detail": (
                f"status is {lookup['status']!r}; only "
                "'debited_not_credited' transactions can be reversed"
            ),
            "txn_id": lookup["txn_id"],
        }

    # Guardrail 2: hard policy cap. The LLM cannot override this.
    if lookup["amount"] > AUTONOMOUS_REVERSAL_LIMIT_INR:
        return {
            "success": False,
            "reason": (
                f"exceeds autonomous reversal limit of "
                f"₹{int(AUTONOMOUS_REVERSAL_LIMIT_INR)}"
            ),
            "requires_escalation": True,
            "txn_id": lookup["txn_id"],
            "amount": lookup["amount"],
        }

    # Idempotent success if already reversed.
    if lookup["reversal_applied"]:
        return {
            "success": True,
            "already_applied": True,
            "txn_id": lookup["txn_id"],
            "amount": lookup["amount"],
        }

    conn = get_connection()
    try:
        conn.execute(
            "UPDATE transactions SET reversal_applied = 1 WHERE txn_id = ?",
            (lookup["txn_id"],),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "success": True,
        "txn_id": lookup["txn_id"],
        "amount": lookup["amount"],
    }


def notify_human_agent(summary: dict[str, Any]) -> dict[str, Any]:
    """Escalate a case to human support through a Slack incoming webhook."""
    webhook = os.getenv("SLACK_WEBHOOK_URL", "").strip()

    user_name = summary.get("user_name", "unknown user")
    txn_id = summary.get("txn_id", "unknown")
    issue = summary.get("issue", "Payment dispute requires human review.")
    actions = summary.get("actions_attempted", [])
    next_step = summary.get(
        "recommended_next_step",
        "Please review and take over the case.",
    )

    if isinstance(actions, list):
        actions_text = "\n".join(f"• {a}" for a in actions) or "• None"
    else:
        actions_text = str(actions)

    blocks = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": "⚠️ Nexus escalation — human review needed"},
        },
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": f"*User:*\n{user_name}"},
                {"type": "mrkdwn", "text": f"*Transaction:*\n{txn_id}"},
            ],
        },
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*Issue:*\n{issue}"}},
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Actions already attempted:*\n{actions_text}"},
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"*Recommended next step:*\n{next_step}"},
        },
        {
            "type": "context",
            "elements": [{"type": "mrkdwn", "text": "Escalated by Nexus AI teammate."}],
        },
    ]
    payload = {
        "text": f"Nexus escalation for {user_name} ({txn_id})",
        "blocks": blocks,
    }

    if not webhook:
        return {
            "sent": False,
            "reason": "SLACK_WEBHOOK_URL not configured",
            "payload": payload,
        }

    try:
        resp = requests.post(webhook, json=payload, timeout=10)
        return {"sent": resp.ok, "status_code": resp.status_code}
    except requests.RequestException as exc:
        return {"sent": False, "reason": f"request failed: {exc}"}


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "get_transaction_status",
        "description": (
            "Look up a UPI transaction by its txn_id and return its current status, "
            "amount, merchant, user, and whether a reversal has already been applied. "
            "Returns a structured error dict if the txn_id is missing, malformed, or not found; "
            "read the error and try to correct the txn_id (for example, strip whitespace) before retrying."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "txn_id": {
                    "type": "string",
                    "description": "The transaction ID to look up, e.g. '8892'.",
                }
            },
            "required": ["txn_id"],
        },
    },
    {
        "name": "initiate_reversal",
        "description": (
            "Attempt to auto-reverse a stuck UPI debit. This is subject to a hard policy "
            "enforced in code: transactions above ₹2000 CANNOT be reversed autonomously and "
            "will return requires_escalation=True. If that happens, do NOT retry; call notify_human_agent instead."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "txn_id": {
                    "type": "string",
                    "description": "The transaction ID to reverse.",
                }
            },
            "required": ["txn_id"],
        },
    },
    {
        "name": "notify_human_agent",
        "description": (
            "Escalate the case to a human support agent via Slack. Use this when a reversal is "
            "blocked by policy, when the user is clearly distressed/angry, or when self-healing retries have been exhausted."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "object",
                    "description": "Structured summary of the case.",
                    "properties": {
                        "user_name": {"type": "string"},
                        "txn_id": {"type": "string"},
                        "issue": {
                            "type": "string",
                            "description": "One or two sentence description of the problem.",
                        },
                        "actions_attempted": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "What Nexus already tried, in order.",
                        },
                        "recommended_next_step": {
                            "type": "string",
                            "description": "What the human agent should do next.",
                        },
                    },
                    "required": ["user_name", "txn_id", "issue"],
                }
            },
            "required": ["summary"],
        },
    },
]

TOOL_REGISTRY = {
    "get_transaction_status": get_transaction_status,
    "initiate_reversal": initiate_reversal,
    "notify_human_agent": notify_human_agent,
}


def dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Invoke a tool by name with kwargs. Never raises to the agent loop."""
    fn = TOOL_REGISTRY.get(name)
    if fn is None:
        return {"error": "unknown_tool", "message": f"The tool named {name!r} does not exist."}
    try:
        return fn(**(args or {}))
    except TypeError as exc:
        return {
            "error": "bad_arguments",
            "message": str(exc),
            "received_args": args,
        }
    except Exception as exc:
        return {"error": "tool_exception", "message": f"{type(exc).__name__}: {exc}"}


__all__ = [
    "AUTONOMOUS_REVERSAL_LIMIT_INR",
    "TOOL_REGISTRY",
    "TOOL_SCHEMAS",
    "dispatch",
    "get_transaction_status",
    "initiate_reversal",
    "notify_human_agent",
]
