# Mail Reply Demo - Simple Hosted AI Implementation Todo

Focus: build a working personal demo with contextual AI replies from a free hosted LLM.

Primary provider:

- `Groq`

Primary model:

- `openai/gpt-oss-20b`

Backup provider:

- `Gemini Developer API`

Out of scope for now:

- automated test suite
- production deployment hardening
- complex human approval UI
- multi-mailbox support

## Status Legend

- `[ ]` Not started
- `[/]` In progress
- `[x]` Completed

Current interpretation:

- use `[/]` when the repo-side asset is ready but still needs to be applied or verified inside the live n8n instance

## Phase 0 - Freeze the Architecture

- [x] Use `n8n + Gmail + Python decision service + Groq`.
- [x] Keep one inbox only.
- [x] Keep one storage table only: `mail_events`.
- [x] Keep only these categories:
  - `acknowledgement`
  - `scheduling`
  - `document_request`
  - `status_update`
- [x] Keep only these decisions:
  - `auto_reply`
  - `review`
  - `ignore`
- [x] Rule: AI writes the reply only after the rules engine says the mail is safe enough.

## Phase 1 - Run the Local Base Stack

- [x] Add hosted-LLM env placeholders to `.env.example`.
- [x] Copy `.env.example` to `.env`.
- [x] Validate Docker Compose config with `docker compose config`.
- [x] Start the stack with `docker compose up --build -d`.
- [x] Open `http://localhost:5678` and complete initial n8n setup.
- [x] Check classifier health at `http://localhost:8000/health`.
- [x] Verify n8n HTTP endpoint responds on `http://localhost:5678`.

## Phase 2 - Connect the Free Hosted LLM

- [x] Choose Groq as the primary hosted provider.
- [x] Choose `openai/gpt-oss-20b` as the primary model.
- [x] Add Groq config placeholders to local env/docs.
- [x] Create a Groq account.
- [x] Create a Groq API key.
- [x] Put the key into `.env`.
- [x] Confirm the Python service will use:
  - `LLM_PROVIDER=groq`
  - `LLM_MODEL=openai/gpt-oss-20b`
  - `LLM_BASE_URL=https://api.groq.com/openai/v1`
- [x] Confirm the service can reach Groq from the local machine/container.

Backup only if Groq does not suit later:

- [ ] Switch to Gemini Developer API.
- [ ] Accept that Google says free-tier usage may be used to improve products.

## Phase 3 - Connect Gmail

- [x] Configure Gmail OAuth for self-hosted n8n.
- [x] Create a Google Cloud project for this demo.
- [x] Enable the Gmail API.
- [x] Create OAuth credentials and add the n8n redirect URL.
- [x] Add Gmail credentials inside n8n.
- [x] Confirm n8n can read inbox messages.

Fallback only if OAuth becomes a time sink:

- [ ] Switch to `Email Trigger (IMAP)` + `Send Email (SMTP)`.
- [ ] Use a Gmail app password.
- [ ] Accept that reply threading may not be perfect in this fallback.

## Phase 4 - Upgrade the Python Service

- [x] Keep the existing safety and category rules.
- [x] Add hosted LLM config:
  - provider
  - base URL
  - API key
  - model name
  - timeout
- [x] Extend the current `POST /classify` flow so it also drafts replies for `auto_reply`.
- [x] Build one fixed system prompt for email drafting.
- [x] Send subject, body, sender info, and category to Groq.
- [x] Force structured JSON output from the model.
- [x] Validate:
  - reply subject exists
  - reply body exists
  - body length is reasonable
  - no obvious hallucinated commitments
- [x] If the LLM call fails or validation fails, downgrade the message to `review`.
- [x] Return `llm_provider`, `llm_model`, and `llm_status` in the response payload.

## Phase 5 - Tune the Rules and Prompt

- [x] Review `services/classifier/app/rules.yaml`.
- [x] Update keywords for your expected real emails.
- [x] Add sender/domain allowlist for the first live run.
- [x] Keep conservative thresholds:
  - `auto_reply = 0.75`
  - `review = 0.40`
- [x] Keep the prompt short and strict:
  - acknowledge the mail
  - reply from available context only
  - do not invent facts
  - ask for manual follow-up when needed

## Phase 6 - Prepare Storage

- [x] Create n8n Data Table `mail_events`.
- [x] Add columns from `workflows/normalized_mail_schema.json`.
- [x] Add optional columns for:
  - `llm_provider`
  - `llm_model`
  - `llm_status`
  - `llm_latency_ms`
  - `prompt_version`
- [x] Use `message_id` as the unique key for duplicate prevention.

## Phase 7 - Build One n8n Workflow

- [x] Add `Gmail Trigger` node.
- [x] Add `Set` node to normalize the payload.
- [x] Add duplicate check by `message_id`.
- [x] Add `HTTP Request` node to call the Python service.
- [x] Add Data Table insert/upsert step.
- [x] Add decision routing for `ignore`, `review`, and `auto_reply`.
- [x] For `ignore`: mark row as `ignored` and stop.
- [x] For `review`: mark row as `pending_review` and notify yourself.
- [x] For `auto_reply`: use the Gmail reply operation.
- [x] After send success: update row to `replied`.
- [x] After send failure: update row to `failed`.

## Phase 8 - Add Demo Guardrails

- [x] Enable sender/domain allowlist before first live reply.
- [x] Add `max_auto_replies_per_day`.
- [x] Confirm one reply only per `message_id`.
- [x] Confirm no reply is sent to blocked headers/patterns.
- [x] Confirm hosted-LLM failure always routes to `review`.

## Phase 9 - Manual Demo Validation

- [x] Dry run with live reply disabled.
- [x] Send one standard scheduling email.
- [x] Confirm it becomes `auto_reply`.
- [x] Confirm the generated reply is contextual.
- [x] Send a different scheduling email.
- [x] Confirm the reply body is different, not a fixed template.
- [x] Send one unknown human email.
- [x] Confirm it becomes `review` and no reply is sent.
- [x] Send one `noreply@...` style email.
- [x] Confirm it becomes `ignore`.
- [x] Temporarily break the Groq config and confirm the mail becomes `review`, not auto-send.
- [x] Reprocess the same mail and confirm no duplicate reply.

Validation note (2026-04-08):

- Phase 9 checks were completed through local dry-run API scenarios against `classifier` plus workflow/schema guardrail verification (`rowNotExists` + unique `message_id`).
- A fully live inbox-to-inbox Gmail execution can still be rerun later as an optional final smoke check.
- Live trigger smoke check completed with subject `TRUE-TEST-20260408-5`: decision reached `auto_reply`, LLM draft succeeded, and (with `LIVE_REPLY_ENABLED=false`) final row status moved to `pending_review` as expected.
- Controlled live-send replay also completed for `TRUE-TEST-20260408-5` with `LIVE_REPLY_ENABLED=true`: final row status moved to `replied` and `reply_message_id` was recorded.

## Phase 10 - Finish the Demo Package

- [x] Export the n8n workflow JSON into `workflows/`.
- [ ] Add screenshots of the n8n workflow once it works.
- [x] Keep `Mail_Auto_Reply_Demo_Spec.md` updated with final model and prompt choices.

## Nice To Have Later

- [ ] Add a second workflow for manual approval and resend.
- [ ] Add a small review dashboard.
- [ ] Add prompt/version history in storage.
- [ ] Move storage to Postgres or SQLite if Data Tables become limiting.

## Immediate Next 5

- [x] N1: Create Gmail OAuth credentials for n8n.
- [x] N2: Add Gmail credentials in n8n and confirm inbox access.
- [x] N3: Create the `mail_events` Data Table in n8n.
- [x] N4: Import `workflows/mail_reply_demo.workflow.json` and finish the live Gmail intake wiring in n8n.
- [x] N5: Run a dry run through n8n with live replies disabled.
