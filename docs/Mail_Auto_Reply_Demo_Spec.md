# Mail Auto Reply Demo - Hosted AI Technical Spec

Last reviewed: 2026-04-08

## 1. Goal

Build a small personal project that:

1. Watches one mailbox.
2. Detects standard, low-risk emails that are safe to auto-reply to.
3. Uses a free hosted LLM to draft the reply from the actual email context.
4. Sends the reply in the same thread.
5. Stores every inbound email, decision, draft, and send result in one place.

This is a demo build, not a production support platform.

## 2. Answer to the Main Question

Yes, there are multiple free hosted LLM options in the market.

For this project, the best fit is:

- `Groq` with `openai/gpt-oss-20b`

Best backup:

- `Gemini Developer API` with `Gemini 2.5 Flash`

## 3. Why Groq Is the Best Fit

Groq is the strongest choice for this exact demo because it gives us:

- a real free plan
- OpenAI-compatible API shape
- structured outputs with strict JSON-schema mode
- predictable free-plan limits
- easy use from Python and n8n
- better privacy posture than some free tiers

For this project, those points matter more than having the absolute biggest model list.

## 4. Hosted Free LLM Options Reviewed

Official docs checked on 2026-04-08.

### Option A - Groq

Best overall choice.

Why it stands out:

- `openai/gpt-oss-20b` supports `JSON Schema Mode`
- Groq structured outputs support `strict: true`
- Groq is OpenAI-compatible at `https://api.groq.com/openai/v1`
- Groq says customer data is not retained by default for inference requests

Free-plan limits from Groq docs for `openai/gpt-oss-20b`:

- `30 RPM`
- `1K RPD`
- `8K TPM`
- `200K TPD`

Why this is good enough:

- for a personal email demo, `1K` replies or draft calls per day is more than enough
- strict structured output is ideal for generating a validated email reply payload

### Option B - Gemini Developer API

Best runner-up, especially if you prefer Google tooling.

Good points:

- free tier is officially available
- structured output is supported
- n8n has Google/Gemini support
- easy onboarding through Google AI Studio

Downside that matters here:

- Google states free-tier usage is used to improve its products
- rate limits are model-based and can vary by tier/project instead of being as straightforward as Groq's published free-plan table

Conclusion:

- Gemini is a valid fallback
- I would not choose it as the primary option for email content unless you are comfortable with the free-tier data policy

### Option C - OpenRouter

Good backup aggregator, not the best primary option here.

Good points:

- many free models
- OpenAI-compatible API
- OpenRouter itself says it does not train on your data
- provider policy filtering exists

Main downside:

- official free plan limit is only `50 requests/day`

Conclusion:

- good for experimentation
- too constrained for a workflow you may iterate on frequently

### Option D - SambaNova Cloud

Interesting, but not a good fit for this repo right now.

Good points:

- free tier exists without a payment method
- OpenAI compatibility exists

Main downside from current docs:

- free tier for relevant text models is typically `20 RPM`, `20 RPD`, and `200K TPD`

Conclusion:

- the daily request cap is too small for practical tuning and repeated demo runs

## 5. Final Recommendation

Use this stack:

- `n8n Community Edition` for orchestration
- `Gmail Trigger` + `Gmail` nodes for mailbox polling and threaded replies
- `FastAPI` Python service for safety checks, classification, prompt building, LLM calls, and validation
- `Groq API` with model `openai/gpt-oss-20b`
- `n8n Data Tables` as the single demo storage system
- `Docker Compose` for local runtime

## 6. Core Design Choice

Do not let the LLM decide everything.

Use rules for:

- safety checks
- category detection
- auto-reply eligibility

Use the LLM only for:

- writing the contextual reply draft after the email is approved

This keeps the demo:

- simple
- safer
- easier to debug

## 7. Current Technical Realities

These points matter for the build:

1. Self-hosted `n8n` does not get managed Google OAuth. For Gmail nodes, we need to create a custom Google OAuth app in Google Cloud.
2. The `Gmail Trigger` node works by polling for new messages. That is fine for a demo.
3. Gmail threading requires proper reply handling. Google documents that replies should include the target `threadId`, `References`, `In-Reply-To`, and matching `Subject`.
4. n8n's generic `Send Email (SMTP)` node does not support `In-Reply-To` and `References`, so it is not the best main path for threaded Gmail replies.
5. n8n `Data Tables` are intended for light to moderate storage. The default limit is `50MB`, which is enough for a demo.
6. Groq gives us a hosted API, so we do not need local model runtime or GPU setup.

## 8. Recommended Model Choice

Recommended default model:

- `openai/gpt-oss-20b`

Why:

- good instruction following
- structured outputs support
- enough quality for short professional emails
- free-plan limits are practical for a personal workflow

Possible fallback models on Groq:

- `llama-3.3-70b-versatile`
- `qwen/qwen3-32b`

Recommended backup provider:

- `Gemini 2.5 Flash`

## 9. Recommended Architecture

```text
Gmail Inbox
   |
   v
n8n Gmail Trigger
   |
   v
Normalize message
   |
   v
Duplicate check in Data Table
   |
   v
HTTP Request -> Python decision service
                 |
                 +--> rules + safety checks
                 |
                 +--> if safe for auto-reply:
                        call Groq
                        validate structured draft
   |
   v
Store / update row in mail_events
   |
   v
Decision router
   |
   +--> ignore  -> mark ignored -> stop
   |
   +--> review  -> mark pending_review -> notify yourself -> stop
   |
   +--> auto_reply -> Gmail Reply -> update row as replied
```

## 10. Scope for V1

### In Scope

- one Gmail inbox
- one n8n workflow
- one Python decision service
- one hosted LLM provider
- one storage table: `mail_events`
- four standard categories
- basic manual review path
- local deployment for n8n + classifier

### Out of Scope

- multiple mailboxes
- attachments/OCR
- CRM integration
- production-grade queues, retries, and observability
- automated test suite

## 11. Functional Behavior

For every new email:

1. Read sender, subject, body, headers, message ID, and thread ID.
2. Normalize into a standard payload.
3. Run safety checks.
4. Classify into one of these decisions:
   - `auto_reply`
   - `review`
   - `ignore`
5. If `auto_reply`, call the hosted LLM to generate a contextual reply.
6. Validate the LLM output.
7. Store the result in `mail_events`.
8. If validation passes, send the reply in the same Gmail thread.
9. If LLM generation fails, downgrade to `review`.

## 12. Category Model

Use these standard categories in v1:

- `acknowledgement`
- `scheduling`
- `document_request`
- `status_update`

Anything else becomes:

- `review` if it looks like a real human email but not a standard case
- `ignore` if it is clearly automated, bulk, or unsafe to reply to

## 13. Safety Rules

### Blocked sender patterns

- `noreply@`
- `no-reply@`
- `donotreply@`
- `mailer-daemon@`
- `postmaster@`

### Blocked subject patterns

- `out of office`
- `automatic reply`
- `auto-reply`

### Blocked headers

- Header exists: `list-id`, `list-unsubscribe`
- Header values:
  - `auto-submitted = auto-generated|auto-replied`
  - `precedence = bulk|list|junk`

### Extra demo guardrails

- start with sender/domain allowlist enabled
- add `max_auto_replies_per_day`
- do not auto-reply twice to the same `message_id`
- if Groq times out or returns invalid output, downgrade to `review`
- never send if the model output fails validation

## 14. LLM Drafting Rules

The LLM should write replies based on the actual email content, but under strict limits.

Prompt rules:

- use the email subject and body as the main context
- acknowledge what the sender actually asked
- do not invent facts, commitments, dates, or attachments
- do not promise delivery unless that fact is already known
- if the sender asks for something missing, reply with a polite acknowledgement and say a human follow-up will happen
- keep the reply short
- no markdown
- no chain-of-thought in output

Recommended output format:

```json
{
  "reply_subject": "Re: Original subject",
  "reply_body": "Short contextual reply text",
  "tone": "professional",
  "missing_information": false,
  "risk_flags": []
}
```

Use JSON-schema validation in the Python service so only valid drafts can be sent.

## 15. Minimal Build Components

### A. n8n workflow

Responsibilities:

- receive inbound email
- normalize payload
- call the Python decision service
- store audit record
- send Gmail reply when approved
- notify you for review items

### B. Python decision service

Responsibilities:

- apply rule-based classification
- apply safety checks
- decide if the mail is eligible for auto-reply
- build the LLM prompt
- call Groq
- validate the LLM JSON output
- return a normalized record for storage

Recommended behavior:

- keep `POST /classify`
- extend it so that when decision is `auto_reply`, it also generates `reply_subject` and `reply_body` from Groq
- if the Groq call fails, return `review`

### C. Storage

Use one n8n Data Table named `mail_events`.

Required fields:

- `message_id`
- `thread_id`
- `fingerprint`
- `sender_email`
- `sender_name`
- `subject`
- `body_excerpt`
- `received_at`
- `category`
- `confidence`
- `decision`
- `reasons`
- `reply_subject`
- `reply_body`
- `status`
- `classified_at`

Useful optional fields:

- `reply_message_id`
- `send_attempts`
- `error_code`
- `error_message`
- `sent_at`
- `workflow_execution_id`
- `llm_provider`
- `llm_model`
- `llm_status`
- `llm_latency_ms`
- `prompt_version`

## 16. Workflow Design

Use one workflow for v1.

### Step 1: Gmail Trigger

- Event: new message received
- Poll every 1 to 5 minutes
- Start with a label or small inbox if possible

### Step 2: Normalize

Create a standard JSON payload:

```json
{
  "message_id": "gmail_message_id",
  "thread_id": "gmail_thread_id",
  "sender_email": "user@example.com",
  "sender_name": "User Name",
  "subject": "Mail subject",
  "body": "Plain text body",
  "headers": {},
  "received_at": "2026-04-08T10:00:00Z"
}
```

### Step 3: Duplicate Check

- Look up `message_id` in `mail_events`
- If already processed, stop

### Step 4: Decision + Draft

- `POST /classify` to the Python service
- The Python service does:
  - safety checks
  - category scoring
  - Groq draft generation when safe
  - LLM output validation

### Step 5: Store

- Insert or upsert the returned record into `mail_events`

### Step 6: Route

- `ignore` -> set `status = ignored`
- `review` -> set `status = pending_review` and notify yourself
- `auto_reply` -> continue

### Step 7: Reply

- Use the `Gmail` node reply operation
- Keep the reply in the same Gmail thread

### Step 8: Update result

If send succeeds:

- `status = replied`
- store `reply_message_id`
- set `sent_at`

If send fails:

- `status = failed`
- store `error_code` and `error_message`
- increment `send_attempts`

## 17. Suggested Prompt Strategy

Use a fixed system prompt such as:

- you are drafting a short professional email reply
- reply only using facts present in the email
- if information is missing, acknowledge and say a follow-up will happen
- do not mention internal systems, AI, or automation
- keep the body below a fixed word limit

Pass the following runtime fields:

- sender name
- sender email
- subject
- body
- matched category
- reply style instruction

Keep prompt versions numbered so future tuning is trackable.

## 18. Suggested Thresholds and Limits

Start conservative:

- `auto_reply` threshold: `0.75`
- `review` threshold: `0.40`
- `max_auto_replies_per_day`: `10`
- LLM timeout: short
- max reply length: `80` to `120` words

## 19. Local Deployment Plan

For the demo:

- run `n8n` and the Python service with Docker Compose
- use Groq as the hosted LLM provider
- keep one Gmail account
- keep one operator email for review notifications

Recommended local setup:

1. Start `n8n` and the Python service.
2. Create a Groq account.
3. Generate the environment-matched workflow export with `python3 scripts/sync_n8n_demo_assets.py`.
4. If the `mail_events` table already exists with only starter columns, stop `n8n` and run `python3 scripts/sync_n8n_demo_assets.py --sync-schema`.
3. Create an API key.
4. Put the key in `.env`.
5. Set the model to `openai/gpt-oss-20b`.

## 20. Backup Plan

If Groq does not suit you later:

- switch provider config to Gemini
- keep the same workflow and prompt contract
- do not change the overall architecture

## 21. Manual Validation

We are not building a full test suite right now. Manual validation is enough.

Required demo checks:

1. A standard scheduling email gets a contextual reply, not a fixed generic template.
2. Two different scheduling emails produce different reply bodies.
3. An unknown human email becomes `review`.
4. A `noreply@...` mail becomes `ignore`.
5. If the hosted LLM is unavailable, the workflow does not auto-send and instead marks the mail for review.
6. The same message is not replied to twice.
7. Every processed email creates or updates one row in `mail_events`.

## 22. Final Recommendation

For this pet project, the best practical build is:

- `n8n` for the workflow
- Python for safety and orchestration of the LLM call
- `Groq` with `openai/gpt-oss-20b` for free hosted drafting
- Gmail-specific reply nodes for thread-safe sending
- n8n Data Tables as the demo database

That gives you AI-generated contextual replies without a local model runtime and without introducing paid APIs.

## 23. References

- n8n Community Edition features: https://docs.n8n.io/hosting/community-edition-features/
- n8n Data Tables: https://docs.n8n.io/data/data-tables/
- n8n Gmail Trigger: https://docs.n8n.io/integrations/builtin/trigger-nodes/n8n-nodes-base.gmailtrigger/
- n8n Gmail node: https://docs.n8n.io/integrations/builtin/app-nodes/n8n-nodes-base.gmail/
- n8n Google OAuth single service: https://docs.n8n.io/integrations/builtin/credentials/google/oauth-single-service/
- n8n Send Email (SMTP): https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.sendemail/
- n8n Groq credentials: https://docs.n8n.io/integrations/builtin/credentials/groq/
- Groq overview and OpenAI compatibility: https://console.groq.com/docs/
- Groq rate limits: https://console.groq.com/docs/rate-limits
- Groq structured outputs: https://console.groq.com/docs/structured-outputs
- Groq model page for `openai/gpt-oss-20b`: https://console.groq.com/docs/model/openai/gpt-oss-20b
- Groq data handling: https://console.groq.com/docs/your-data
- Gemini pricing: https://ai.google.dev/gemini-api/docs/pricing
- Gemini rate limits: https://ai.google.dev/gemini-api/docs/quota
- Gemini structured output: https://ai.google.dev/gemini-api/docs/structured-output
- OpenRouter pricing: https://openrouter.ai/pricing
- OpenRouter privacy/logging: https://openrouter.ai/docs/guides/privacy/logging
- SambaNova rate limits: https://docs.sambanova.ai/docs/en/models/rate-limits
- Gmail threading guide: https://developers.google.com/workspace/gmail/api/guides/threads
- Gmail API usage limits: https://developers.google.com/workspace/gmail/api/reference/quota
