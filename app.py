"""Streamlit chat UI for Nexus."""
from __future__ import annotations

import json
import os
from datetime import datetime

import streamlit as st
from dotenv import load_dotenv

from agent import AgentResult, ToolCallLog, new_chat, run_turn
from db import DB_PATH, init_db

load_dotenv()

st.set_page_config(page_title="Nexus - UPI Dispute AI", page_icon="💳", layout="wide")

# One-time setup
if not os.path.exists(DB_PATH):
    init_db()

if "chat" not in st.session_state:
    st.session_state.chat = new_chat()
if "messages" not in st.session_state:
    st.session_state.messages: list[dict] = []
if "tool_log" not in st.session_state:
    st.session_state.tool_log: list[ToolCallLog] = []
if "init_error" not in st.session_state:
    st.session_state.init_error = None

# Sidebar: decision trail + controls
with st.sidebar:
    st.title("💳 Nexus")
    st.caption("Agentic AI teammate for stuck UPI disputes")
    st.markdown("---")
    st.subheader("Decision trail")
    st.caption("Every tool call Nexus made this session.")

    if not st.session_state.tool_log:
        st.info("No tool calls yet. Ask Nexus about a stuck payment.")
    else:
        for i, call in enumerate(reversed(st.session_state.tool_log), start=1):
            idx = len(st.session_state.tool_log) - i + 1
            ts = datetime.fromtimestamp(call.ts).strftime("%H:%M:%S")
            with st.expander(f"#{idx} · {call.name} · {ts}", expanded=False):
                st.markdown("**Arguments**")
                st.code(json.dumps(call.arguments, indent=2, default=str), language="json")
                st.markdown("**Result**")
                st.code(json.dumps(call.result, indent=2, default=str), language="json")

    if st.button("↻ Reset conversation", use_container_width=True):
        st.session_state.chat = new_chat()
        st.session_state.messages = []
        st.session_state.tool_log = []
        st.session_state.init_error = None
        st.rerun()

    with st.expander("Demo txn_ids", expanded=False):
        st.markdown(
            """
- `8892` — ₹500, stuck (happy path, auto-reverse)
- `8896` — ₹4,599, stuck (blocked → escalation)
- `8898` — ₹12,499, stuck (blocked → escalation)
- `9001` — completed (not eligible)
- `7701` — failed (not eligible)
- `88x92` — malformed (self-healing retry demo)
            """
        )

st.title("Nexus — resolve a stuck UPI payment")
st.caption(
    "Tell Nexus what happened. It will check the transaction, attempt an auto-reversal within policy, "
    "and escalate to a human on Slack when needed."
)

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("escalated"):
            st.warning("⚠️ This case was escalated to a human agent.")

user_input = st.chat_input(
    'Describe your issue, e.g. "My ₹500 payment is stuck, txn ID 8892"'
)

if user_input:
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        placeholder = st.empty()
        placeholder.markdown("Nexus is investigating…")
        try:
            result: AgentResult = run_turn(st.session_state.chat, user_input)
        except Exception as exc:
            st.session_state.init_error = str(exc)
            placeholder.error(f"Nexus hit an error: {exc}")
            st.session_state.messages.append({"role": "assistant", "content": f"Error: {exc}"})
        else:
            placeholder.markdown(result.reply)
            if result.escalated:
                st.warning("⚠️ This case was escalated to a human agent.")
            st.session_state.tool_log.extend(result.tool_calls)
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": result.reply,
                    "escalated": result.escalated,
                }
            )

    # Refresh so the sidebar decision trail updates immediately.
    st.rerun()
