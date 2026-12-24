# Nexus — Agentic AI teammate for stuck UPI disputes

Nexus is a small Gemini-powered agent that resolves stuck UPI payment disputes end-to-end and escalates to a human on Slack when policy or self-healing limits are hit.

## What it does

1. Reads a user's complaint in plain language.
2. Calls `get_transaction_status` to look up the transaction.
3. Calls `initiate_reversal` if the transaction is `debited_not_credited`.
4. The ₹2,000 autonomous-reversal cap is enforced inside the tool, not only in the prompt, so the LLM cannot override it.
5. Calls `notify_human_agent` when the amount exceeds the cap, the user's message signals distress, or self-healing retries are exhausted.
6. Replies to the user in warm, concrete language.

## Structure

```text
nexus/
├── app.py
├── agent.py
├── tools.py
├── db.py
├── transactions.db       # generated on first run
├── requirements.txt
├── .env.example
└── README.md
```

## Setup

### PowerShell

```powershell
Copy-Item .env.example .env
# Edit .env and fill in GEMINI_API_KEY (and optionally SLACK_WEBHOOK_URL)
```

### Install dependencies

Python 3.11+ is recommended.

```bash
pip install -r requirements.txt
```

### Seed the mock transactions

```bash
python db.py
```

### Run the UI

```bash
streamlit run app.py
```

## Demo txn_ids

| txn_id | amount | status | expected behaviour |
|---|---:|---|---|
| 8892 | ₹500 | debited_not_credited | auto-reversed (happy path) |
| 8893 | ₹349 | debited_not_credited | auto-reversed |
| 8894 | ₹1,250 | debited_not_credited | auto-reversed |
| 8895 | ₹1,999 | debited_not_credited | auto-reversed (edge of policy) |
| 8896 | ₹4,599 | debited_not_credited | blocked + Slack escalation |
| 8897 | ₹7,850 | debited_not_credited | blocked + Slack escalation |
| 8898 | ₹12,499 | debited_not_credited | blocked + Slack escalation |
| 9001 | ₹280 | completed | not eligible for reversal |
| 7701 | ₹399 | failed | not eligible for reversal |

## Test prompts

```text
Happy path: My ₹500 payment to a store is stuck, txn ID 8892
Policy escalation: My ₹4,599 payment is stuck, txn ID 8896
Self-healing: My payment is stuck, txn ID 88x92
```

## Where the guardrail lives

See `initiate_reversal()` in `tools.py`. The tool refuses autonomous reversal when the transaction amount exceeds `AUTONOMOUS_REVERSAL_LIMIT_INR = 2000.0` and returns `requires_escalation: True`.

The LLM is told about the cap in the system prompt, but the tool is the actual enforcement point.
