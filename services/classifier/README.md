# Classifier Service

Rule-based mail decision service for n8n workflows.

## What It Does

- Applies safety filters (no-reply, list headers, auto-generated headers).
- Classifies standard email intents using keyword rules.
- Calls Groq for contextual reply drafting on safe `auto_reply` candidates.
- Returns deterministic decision:
  - `auto_reply`
  - `review`
  - `ignore`
- Downgrades to `review` if hosted LLM generation fails or looks unsafe.
- Produces a normalized record payload for storage.

## Run Locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

## Config

Rules are in `app/rules.yaml`:

- thresholds
- safety filters
- category keywords
- fallback templates

Environment variables:

- `LLM_PROVIDER`
- `LLM_MODEL`
- `LLM_BASE_URL`
- `LLM_TIMEOUT_SECONDS`
- `GROQ_API_KEY`
- `MAIL_ALLOWLIST_DOMAINS`

Update this file to tune behavior without code changes.
