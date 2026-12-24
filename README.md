# Nexus

An agentic AI teammate for **autonomous UPI dispute resolution** — combining Gemini Function Calling, deterministic policy guardrails, SQLite state tracking, and Slack human-in-the-loop (HITL) escalations.

> **Autonomous. Accountable. Always escalating when it matters.**

---

## Overview

Most support chatbots only reply with canned instructions and push routine payment issues into human ticket queues. **Nexus** perceives user complaints, checks live transaction and wallet state via backend tools, evaluates coded refund/reversal policies, and either executes the resolution directly or escalates edge cases to a human agent with full context and an auditable decision trail.

---

## How It Works

1. **Perceive** — Parses the user's complaint to extract intent (e.g., failed/stuck UPI transfer), transaction ID, and risk/sentiment cues.
2. **Retrieve** — Calls live read tools against the SQLite payments backend to inspect transaction and wallet records.
3. **Decide** — Evaluates the case against **coded policy guardrails** (e.g., auto-reverse if debited but not credited and within the ₹2,000 autonomous cap).
4. **Act or Escalate** — Executes reversals directly for eligible transactions, or flags high-value / high-risk cases and escalates them to a Slack channel with full reasoning and attempted actions.

---

## Key Features

- **Autonomous Action Execution:** Reads and updates transaction/wallet state instead of just replying with text.
- **Deterministic Guardrails:** Refund and reversal limits live in code rather than relying solely on LLM prompts.
- **Auditable Decision Trail:** Every tool call, argument, and policy outcome is logged in the session sidebar for transparency.
- **Human-in-the-Loop (HITL) Escalations:** Routes cases exceeding the ₹2,000 autonomous cap or flagged for risk directly to Slack via webhooks.

---

## Tech Stack

- **AI & Orchestration:** Gemini API with native Function Calling
- **Frontend / UI:** Streamlit
- **Database (Mock CRM):** SQLite (`transactions.db`)
- **Human-in-the-Loop:** Slack Incoming Webhooks
- **Language:** Python

---

## Project Structure

```text
Nexus/
├── app.py             # Streamlit chat interface & live decision trail UI
├── agent.py           # Gemini agent loop & function calling orchestration
├── tools.py           # Read/write transaction tools, policy checks & Slack escalation
├── db.py              # SQLite database initialization & query helpers
├── requirements.txt   # Python dependencies
├── .env.example       # Environment variable template
├── .gitignore
├── LICENSE
└── README.md
