# n8n Workflow Build Guide (Gmail + Hosted AI Drafting Service)

This guide explains how to build the demo workflow in n8n UI.

## Prerequisites

1. Start services:

```bash
docker compose up --build -d
```

2. Create a Groq API key and add it to `.env`:

```bash
LLM_PROVIDER=groq
LLM_MODEL=openai/gpt-oss-20b
LLM_BASE_URL=https://api.groq.com/openai/v1
GROQ_API_KEY=your_key_here
```

3. Open n8n at `http://localhost:5678`.
4. Configure Gmail credentials in n8n.
5. Verify classifier is up:

```bash
curl http://localhost:8000/health
```

6. Generate the workflow export matched to the live n8n database:

```bash
python3 scripts/sync_n8n_demo_assets.py
```

## Data Table Setup

Create a Data Table called `mail_events` with columns from `workflows/normalized_mail_schema.json`.

If the table already exists with the initial minimal columns, the helper script will report the missing columns. To apply them directly in SQLite, stop n8n first and then run:

```bash
python3 scripts/sync_n8n_demo_assets.py --sync-schema
```

The generated import file is written to `workflows/mail_reply_demo.workflow.json`.

## Workflow A: Intake + Decision

### Node 1: Gmail Trigger

- Mode: poll
- Filter: unread inbox messages

### Node 2: Set (Normalize)

Map inbound message to a standard shape:

- `message_id`
- `thread_id`
- `sender_email`
- `sender_name`
- `subject`
- `body`
- `headers`
- `received_at`

### Node 3: HTTP Request (Decision Service)

- Method: `POST`
- URL: `http://classifier:8000/classify`
- Body: JSON from Node 2
- Response format: JSON

This service should:

- run safety checks
- classify the mail
- call Groq for contextual reply drafting only when decision is `auto_reply`
- downgrade to `review` if AI generation fails

### Node 4: Data Table (Upsert Row)

Upsert using unique key `message_id`.
Store classifier response `normalized_record` fields.

### Node 5: IF (Decision Router)

Check `decision` from classifier response.

- Branch A: `ignore`
- Branch B: `review`
- Branch C: `auto_reply`

### Branch A (ignore)

- End workflow.

### Branch B (review)

- Optional: add tag/label in Gmail.
- Update Data Table status to `pending_review`.
- Optional: notify reviewer (email/Slack).

### Branch C (auto_reply)

Continue to Workflow B.

## Workflow B: Auto Reply + Audit

### Node 1: Gmail Reply

Use Gmail reply operation so thread continuity is preserved.

Inputs:

- thread/message reference from intake
- `reply_subject`
- `reply_body`

### Node 2: Data Table Update

Set:

- `status = replied`
- `reply_message_id`
- `sent_at`

### Error Branch

If send fails:

- `status = failed`
- store error code and message
- increment `send_attempts`

## Workflow C: Review Queue (Optional for v1)

1. Scheduled trigger every X minutes.
2. Query rows where `status = pending_review`.
3. Human approves/rejects.
4. Approved rows trigger Workflow B.

## Safety Checklist

1. Confirm `ignore` decision for no-reply/list mail.
2. Confirm unknown emails are not auto-replied.
3. Confirm one reply per `message_id`.

## Test Sequence

1. Send a scheduling email.
2. Verify decision is `auto_reply` and reply is sent.
3. Send a second scheduling email with different wording.
4. Verify the reply body is different and context-aware.
5. Send a random email.
6. Verify decision is `review` and no auto-reply is sent.
7. Send from `noreply@...`.
8. Verify decision is `ignore`.
