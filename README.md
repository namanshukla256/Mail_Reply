# Mail Reply Demo (n8n + Python + Groq)

This repository contains a starter implementation of a free local demo for:

1. Detecting standard inbound emails.
2. Auto-replying with contextual AI-generated replies only when safety rules allow it.
3. Storing normalized records for every decision in one system (n8n Data Tables).

## Implemented Components

- Local n8n stack via Docker Compose.
- Python decision service used by n8n.
- Config-driven safety/classification rules.
- Hosted Groq-based reply drafting.
- Generated n8n workflow export aligned to the live Gmail credential + `mail_events` table.
- Local script to sync the Data Table schema and regenerate workflow assets.
- Detailed system specification and n8n workflow build guide.

## Quick Start

1. Copy environment variables.

```bash
cp .env.example .env
```

2. Start the stack.

```bash
docker compose up --build -d
```

3. Create a Groq API key and place it in `.env`.

```bash
LLM_PROVIDER=groq
LLM_MODEL=openai/gpt-oss-20b
LLM_BASE_URL=https://api.groq.com/openai/v1
GROQ_API_KEY=your_key_here
MAIL_ALLOWLIST_DOMAINS=yourdomain.com
LIVE_REPLY_ENABLED=false
MAX_AUTO_REPLIES_PER_DAY=10
REVIEW_NOTIFICATION_EMAIL=you@example.com
```

4. Verify services.

- n8n: http://localhost:5678
- classifier health:

```bash
curl http://localhost:8000/health
```

5. Configure and build workflow in n8n.

Generate the current workflow export and inspect any missing Data Table columns:

```bash
python3 scripts/sync_n8n_demo_assets.py
```

If you want the script to add the missing `mail_events` columns directly in SQLite, stop n8n first and then run:

```bash
python3 scripts/sync_n8n_demo_assets.py --sync-schema
```

Then either import `workflows/mail_reply_demo.workflow.json` into n8n or follow the manual build guide in `workflows/n8n_workflow_build_guide.md`.

## Decision Service API

`POST /classify`

```json
{
  "message_id": "abc123",
  "thread_id": "thread123",
  "sender_email": "user@example.com",
  "sender_name": "User",
  "subject": "Schedule meeting",
  "body": "Please share your availability and calendar time slots.",
  "headers": {
    "auto-submitted": "no"
  }
}
```

Response includes:

- `decision`: `auto_reply`, `review`, or `ignore`
- `category`: matched rule category
- `confidence`: keyword score
- `reply_subject` and `reply_body` generated from the email context for safe auto-reply decisions
- `llm_provider`, `llm_model`, `llm_status`, and `llm_latency_ms` for audit/debugging
- `normalized_record`: ready to store in n8n Data Tables

## Local Development (Python service only)

```bash
cd services/classifier
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

## Project Files

- `Mail_Auto_Reply_Demo_Spec.md`: full technical specification.
- `docker-compose.yml`: local runtime for n8n + classifier.
- `services/classifier`: Python classification service.
- `scripts/sync_n8n_demo_assets.py`: schema sync + workflow export helper for the live n8n instance.
- `workflows/mail_reply_demo.workflow.json`: generated n8n workflow export for this setup.
- `workflows/n8n_workflow_build_guide.md`: step-by-step n8n implementation guide.
