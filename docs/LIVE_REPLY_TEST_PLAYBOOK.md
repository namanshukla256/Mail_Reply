# Live Reply Test Playbook (Influencer Marketing Demo)

Last updated: 2026-04-09

## 1. Purpose

This guide explains how to test the project with **live replies enabled**.

It covers:

- how the system is configured and built
- how emails are filtered and routed
- when AI will reply vs review vs ignore
- sample emails for an influencer marketing company
- exact checks to prove real replies were sent

## 2. Current Runtime Setup

This playbook assumes:

- `LIVE_REPLY_ENABLED=true`
- one inbox
- one workflow
- one storage table: `mail_events`
- classifier service + Groq hosted LLM

### Environment variables used for live testing

Set in `.env`:

- `LLM_PROVIDER=groq`
- `LLM_MODEL=openai/gpt-oss-20b`
- `LLM_BASE_URL=https://api.groq.com/openai/v1`
- `LLM_TIMEOUT_SECONDS=20`
- `MAIL_ALLOWLIST_DOMAINS=gmail.com` (change this if your sender is not gmail.com)
- `LIVE_REPLY_ENABLED=true`
- `MAX_AUTO_REPLIES_PER_DAY=10`
- `REVIEW_NOTIFICATION_EMAIL=...`

Set in `docker-compose.yml` for n8n runtime:

- `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`

This is required because workflow expressions read env vars (`LIVE_REPLY_ENABLED`, `MAX_AUTO_REPLIES_PER_DAY`, `REVIEW_NOTIFICATION_EMAIL`).

## 3. How The System Is Built

### Services

1. `n8n`:
- Gmail Trigger polling
- routing
- Data Table writes
- Gmail reply send

2. `classifier` (FastAPI):
- safety filtering
- category scoring
- decisioning
- LLM drafting
- output validation

### Main workflow path

1. Gmail Trigger receives message
2. Normalize sender, headers, subject, body
3. Duplicate guard by `message_id`
4. POST to classifier (`/classify`)
5. Upsert result into `mail_events`
6. Route by decision:
- `ignore`
- `review`
- `auto_reply`
7. If `auto_reply` and live mode enabled:
- enforce daily limit
- send Gmail reply in thread
- update status to `replied` or `failed`

## 4. How Emails Are Filtered

Filtering happens in two layers.

### Layer A: hard safety filters (classifier)

If any of these match, decision becomes `ignore` immediately:

- blocked sender patterns:
  - `noreply@`
  - `no-reply@`
  - `donotreply@`
  - `mailer-daemon@`
  - `postmaster@`
- blocked subject patterns:
  - `out of office`
  - `automatic reply`
  - `auto-reply`
- blocked headers:
  - header exists: `list-id`, `list-unsubscribe`
  - header values:
    - `auto-submitted=auto-generated|auto-replied`
    - `precedence=bulk|list|junk`
- allowlist domain check (`MAIL_ALLOWLIST_DOMAINS`)

### Layer B: category + confidence + LLM validation

Categories:

- `acknowledgement`
- `scheduling`
- `document_request`
- `status_update`

Confidence is keyword-based over subject + body.

Thresholds:

- `auto_reply` when confidence >= `0.75` and category is not `unclassified`
- `review` for uncertain/unknown emails

If `auto_reply`, LLM still must pass validations:

- valid JSON output
- non-empty `reply_subject`
- non-empty `reply_body`
- reply body <= 120 words
- no phrases revealing automation (for example: "as an ai")

If LLM call fails or validation fails, decision is downgraded to `review`.

## 5. Exactly When AI Will Reply

AI sends a real reply only when **all** of the following are true:

1. message is not blocked by safety rules
2. sender domain is in allowlist
3. classifier decision = `auto_reply`
4. LLM draft succeeds and validates
5. `LIVE_REPLY_ENABLED=true`
6. daily cap not exceeded (`MAX_AUTO_REPLIES_PER_DAY`)
7. duplicate guard does not block (`message_id` not already processed)
8. Gmail node send succeeds

Then final row status becomes `replied` with `reply_message_id` and `sent_at`.

## 6. Live Test Procedure (Recommended)

## 6.1 Pre-flight

Run:

```bash
docker compose up -d n8n classifier
curl -sS http://localhost:8000/health
```

Check runtime env in n8n:

```bash
docker compose exec -T n8n sh -lc 'echo LIVE_REPLY_ENABLED=$LIVE_REPLY_ENABLED; echo N8N_BLOCK_ENV_ACCESS_IN_NODE=$N8N_BLOCK_ENV_ACCESS_IN_NODE'
```

Expected:

- `LIVE_REPLY_ENABLED=true`
- `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`

## 6.2 Send one controlled email

Use a unique subject each time to avoid confusion.

Example subject:

- `IM-LIVE-TEST-001`

Wait 60 to 120 seconds after sending.

## 6.3 Verify execution + stored row

```bash
sqlite3 -header -column data/n8n/database.sqlite "select id,status,mode,startedAt,stoppedAt from execution_entity where workflowId='RAUg8YV7x9inF9Fy' order by id desc limit 10;"
```

```bash
sqlite3 -header -column data/n8n/database.sqlite "select id,message_id,sender_email,sender_name,subject,decision,status,llm_status,reply_message_id,error_code,error_message,sent_at,classified_at from data_table_user_JAiBziBxi990vHQY order by id desc limit 20;"
```

Pass condition for real send:

- `decision=auto_reply`
- `llm_status=success`
- `status=replied`
- non-null `reply_message_id`
- non-null `sent_at`

## 7. Sample Emails (Influencer Marketing Company)

Use these directly for manual testing.

### A) Should auto-reply (scheduling)

Subject: `IM-LIVE-SCHED-001`

Body:

```
Hi team,
Can we schedule a kickoff call next week for the skincare campaign?
Please share your availability and time slots for Tuesday or Wednesday.
```

Expected:

- category: `scheduling`
- decision: `auto_reply`
- status: `replied` (live mode)

### B) Should auto-reply (document request)

Subject: `IM-LIVE-DOC-001`

Body:

```
Hello,
Please share your latest media kit, rate card, audience demographics, and pricing details for 2 reels + 3 stories.
```

Expected:

- category: `document_request`
- decision: `auto_reply`
- status: `replied` (live mode)

### C) Should auto-reply (status update)

Subject: `IM-LIVE-STATUS-001`

Body:

```
Hi,
Can you share a quick status update on campaign progress, timeline, and expected completion date for pending deliverables?
```

Expected:

- category: `status_update`
- decision: `auto_reply`
- status: `replied` (live mode)

### D) Should review (unknown/complex)

Subject: `IM-LIVE-REVIEW-001`

Body:

```
Hi,
Can you propose an influencer portfolio strategy for Germany expansion with category exclusivity and budget mix assumptions for Q3?
```

Expected:

- category likely `unclassified`
- decision: `review`
- status: `pending_review`
- no auto-send

### E) Should ignore (blocked sender)

From: `noreply@someplatform.com`

Subject: `IM-LIVE-IGNORE-001`

Body:

```
Automated campaign notification.
```

Expected:

- decision: `ignore`
- no send

## 8. How To Tell Why A Mail Was Routed

Inspect the `reasons` field in `mail_events`.

It contains traces such as:

- `blocked sender pattern matched: ...`
- `sender domain not in allowlist: ...`
- `best_category=...`
- `keyword_score=...`
- `llm http error: ...`
- `llm draft generated successfully`

This field is the fastest way to debug routing behavior.

## 9. Important Notes For Live Mode

1. Live mode sends real Gmail replies. Use controlled test inboxes.
2. Keep unique subjects to avoid ambiguity during verification.
3. If a run becomes `review` with `llm_status=error`, retry once before changing prompt/config.
4. Duplicate guard uses `message_id` and prevents repeat processing for already-stored messages.

## 10. Quick Troubleshooting

### Problem: decision is `review` instead of `auto_reply`

Check:

- sender domain in allowlist
- enough category keywords in subject/body
- `reasons` for LLM/API validation errors

### Problem: no real send even with auto_reply

Check:

- `LIVE_REPLY_ENABLED=true`
- daily limit not exceeded
- `status` and `error_code` fields in row

### Problem: workflow expression fails with env access error

Ensure n8n runtime has:

- `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`

## 11. Build/Sync Commands You May Need

Regenerate workflow JSON from current setup:

```bash
python3 scripts/sync_n8n_demo_assets.py
```

Sync active workflow snapshot used by runtime:

```bash
python3 scripts/sync_active_workflow_version.py
```

Reset Gmail trigger cursor for controlled replay windows:

```bash
python3 scripts/set_gmail_cursor.py 1775672400
```

(Use cursor reset carefully in live mode.)
