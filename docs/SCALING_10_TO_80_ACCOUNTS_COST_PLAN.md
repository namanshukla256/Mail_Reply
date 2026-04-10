# Scale Plan: 10 to 80 Gmail Accounts (Updated April 2026)

## 1) Executive Summary

For this project size, AWS is not strictly required.

- A low-cost stack (Hetzner + Neon Postgres + Upstash Redis + Cloudflare R2) can run 10 to 80 accounts reliably.
- Note: Hetzner raised prices ~30–37% on April 1, 2026; updated figures used throughout.
- AWS expert-configured (EC2 + RDS + ElastiCache) replaces the old Lightsail estimate with accurate 2026 line items.
- n8n Community Edition (self-hosted) is free; no licensing cost for this project.
- Gemini API pricing is confirmed unchanged as of April 2026.

## 2) What Was Researched (April 2026)

- Gmail API quotas and per-method unit costs.
- Gemini API model pricing (2.5 Flash-Lite, 2.5 Flash) — confirmed current.
- n8n Cloud and self-hosted plans — March 2026 changes noted.
- Hetzner Cloud pricing post April 1, 2026 increase.
- DigitalOcean Droplet pricing (per-second billing since Jan 2026).
- Neon Serverless Postgres — new compute and storage rates.
- Upstash Redis — new fixed plan structure.
- Cloudflare R2 / Backblaze B2 — current rates.
- AWS EC2 t4g, RDS db.t4g, ElastiCache t4g — current on-demand rates.

Reference links are in Section 12.

## 3) Constraints That Drive Architecture

### Gmail limits that affect design

- Max messages/day/user (paid Workspace): 2,000.
- Recipients/message via Gmail API: 500.
- Total recipients/day/user: 10,000.
- External recipients/day/user: 3,000.
- Gmail API project quota: 1,200,000 units/min.
- Gmail API per-user quota: 15,000 units/min/user.
- `messages.send` and `drafts.send` each cost 100 quota units.
- Gmail API usage itself incurs no additional charge.

Implication: for 10 to 80 accounts, normal support/reply volumes hit business policy limits before API quota limits.

### n8n scaling constraints

- Queue mode requires Redis + Postgres-backed execution state.
- n8n requires Postgres 13+ for queue mode (SQLite cannot run distributed queue).
- Worker concurrency defaults to 10; n8n recommends >= 5 per worker to avoid inefficient scaling.
- Queue mode requires S3-compatible external object storage (no persistent local binary filesystem).
- n8n Community Edition (self-hosted) is free with unlimited executions and unlimited active workflows.
- As of March 2026, n8n Cloud also removed active workflow limits across all plans.

## 4) Baseline Volume Assumptions

These are planning assumptions, not hard limits.

- Processed inbound emails per account per day: 40.
- Monthly processed emails per account: 40 × 30 = 1,200.
- Total monthly processed emails:
  - 10 accounts: 12,000
  - 20 accounts: 24,000
  - 40 accounts: 48,000
  - 80 accounts: 96,000
- LLM token budget per processed email (classifier + draft + guardrails):
  - Input: 2,000 tokens
  - Output: 350 tokens

If inbox traffic is 2× these assumptions, AI cost scales almost linearly.

## 5) AI Cost Model (Gemini — confirmed April 2026)

Current Gemini Developer API rates (unchanged from prior research):

| Model | Input ($/1M) | Output ($/1M) | Batch Input | Batch Output |
| --- | ---: | ---: | ---: | ---: |
| Gemini 2.5 Flash-Lite | $0.10 | $0.40 | $0.05 | $0.20 |
| Gemini 2.5 Flash | $0.30 | $2.50 | $0.15 | $1.25 |

Context caching: Flash-Lite at $0.01/1M cached tokens (cuts cost up to 90% for repeated system prompts).

Per-email cost with assumptions above:

- Flash-Lite: ~$0.00034 per email
- Flash: ~$0.001475 per email

Monthly AI spend:

| Accounts | Emails/Month | Flash-Lite | Flash |
| --- | ---: | ---: | ---: |
| 10 | 12,000 | $4.08 | $17.70 |
| 20 | 24,000 | $8.16 | $35.40 |
| 40 | 48,000 | $16.32 | $70.80 |
| 80 | 96,000 | $32.64 | $141.60 |

Recommendation: keep Flash-Lite as default; route only low-confidence or complex emails to Flash.

## 6) n8n Pricing (April 2026)

### Self-hosted (recommended for this project)

| Tier | Monthly Cost | Executions | Active Workflows |
| --- | ---: | --- | --- |
| Community Edition | Free | Unlimited | Unlimited |
| Self-Hosted Business | Custom | Unlimited | Unlimited + SSO/Git |

Community Edition is the correct choice for 10–80 accounts. You pay only for infrastructure.

### n8n Cloud (reference only)

| Plan | Monthly Price | Executions/Month | Active Workflows |
| --- | ---: | ---: | --- |
| Starter | €24 (~$26) | 2,500 | Unlimited |
| Pro | €60 (~$65) | 10,000 | Unlimited |
| Business | €800 (~$870) | 40,000 | Unlimited |

Cloud is not recommended here — at 80 accounts × 12 emails/day you would exceed the Pro execution cap. Self-hosted Community Edition eliminates this ceiling entirely.

## 7) n8n vs LangGraph Decision

### Use n8n only when

- Agent flow is mostly linear: classify → draft → send → human-fallback.
- You want fast iteration with a visual workflow editor.
- Ops overhead must stay low.
- Multi-agent logic is simple enough to express as chained sub-workflows.

### Add LangGraph when

- You need deep multi-agent loops: e.g., draft → critique → revise → re-evaluate → send.
- Deterministic state transitions and checkpoint/resume matter (e.g., long-running research agents).
- Agent branching logic becomes too complex for n8n's JSON-based condition nodes.

### Practical rule for this project

Start with n8n only. Introduce a LangGraph microservice only if a specific agent flow (e.g., escalation research) requires iterative multi-hop reasoning that breaks down in n8n's sequential node model. At 10–80 accounts, n8n can handle classifier + draft + human-review entirely without LangGraph.

## 8) Architecture Recommendation by Scale Tier

### 10 accounts

- Single Hetzner CX33 (n8n main + classifier service).
- Neon Free tier Postgres or Launch (minimal usage).
- Upstash Redis PAYG (very low request volume).
- Cloudflare R2 for attachment storage.
- Human review queue for low-confidence cases.

### 20–40 accounts

- Move to n8n queue mode.
- Hetzner CX33 (main) + CX23 (worker), or one CX43 for both roles.
- Neon Launch plan for managed Postgres.
- Upstash Redis fixed $10/month plan.
- Add retry policy and dead-letter/error workflow.

### 80 accounts

- n8n queue mode: Hetzner CX43 (main) + 2× CX33 (workers).
- Neon Scale plan for Postgres.
- Upstash Redis $10/month plan.
- Load balancer in front of webhook path.
- Per-account throttling and burst control.

## 9) Infrastructure Price Reference (April 2026 Actuals)

### Hetzner Cloud (post April 1, 2026 increase — ~30–37% higher than 2025)

| Instance | vCPU | RAM | Storage | Monthly |
| --- | ---: | ---: | ---: | ---: |
| CX23 | 2 | 4 GB | 40 GB SSD | €3.99 (~$4.35) |
| CX33 | 4 | 8 GB | 80 GB SSD | €6.49 (~$7.10) |
| CX43 | 8 | 16 GB | 160 GB SSD | €11.99 (~$13.10) |
| CAX11 (ARM) | 2 | 4 GB | 40 GB SSD | €4.49 (~$4.90) |
| CAX21 (ARM) | 4 | 8 GB | 80 GB SSD | €7.99 (~$8.70) |

All include 20 TB/month outbound traffic (Germany/Finland region).

### DigitalOcean Basic Droplets (2026, per-second billing since Jan 2026)

| Config | Monthly |
| --- | ---: |
| 1 vCPU / 1 GB | $6 |
| 1 vCPU / 2 GB | $12 |
| Premium Intel 2 GB | $18 |

### Neon Serverless Postgres (2026 rates)

| Plan | Compute | Storage | Notes |
| --- | --- | ---: | --- |
| Free | 100 CU-hr/month | 0.5 GB | Scale-to-zero |
| Launch | $0.106/CU-hr | $0.35/GB-month | Scale-to-zero |
| Scale | $0.222/CU-hr | $0.35/GB-month | Fixed config available |

Snapshot storage: $0.09/GB-month from May 2026.
100 GB public transfer included; $0.10/GB after.

### Upstash Redis (2026)

| Plan | Monthly | Size |
| --- | ---: | --- |
| Pay-as-you-go | $0.20/100K requests + $0.25/GB storage | Any |
| Fixed (smallest) | $10 | 250 MB |
| Fixed (1 GB) | ~$20 | 1 GB |

### Cloudflare R2 / Backblaze B2 (2026)

| Service | Storage | Egress |
| --- | ---: | --- |
| Cloudflare R2 | $0.015/GB-month | Free |
| Backblaze B2 | $0.006/GB-month | Free via Cloudflare |

### AWS EC2 / RDS (us-east-1, on-demand, April 2026)

| Resource | Hourly | Monthly |
| --- | ---: | ---: |
| EC2 t4g.small | $0.0168 | ~$12.26 |
| EC2 t4g.medium | $0.0336 | ~$24.53 |
| RDS db.t4g.micro (Postgres) | $0.030 | ~$21.90 |
| RDS db.t4g.small (Postgres) | $0.070 | ~$51.10 |
| ElastiCache t4g.micro (Redis) | ~$0.020 | ~$14–18 (est.) |

## 10) Cost Summary: 10 to 80 Accounts

All costs are estimated monthly operating costs, excluding one-time setup.

### A) Low-cost stack (Hetzner + Neon + Upstash + R2) — recommended default

| Accounts | Infra Estimate | AI (Flash-Lite) | Total |
| --- | ---: | ---: | ---: |
| 10 | $8–16 | $4–5 | $12–21 |
| 20 | $32–40 | $8–10 | $40–50 |
| 40 | $42–58 | $16–20 | $58–78 |
| 80 | $65–92 | $33–40 | $98–132 |

Infra breakdown by tier:

**10 accounts:** Hetzner CX33 (~$7) + Neon free/minimal (~$0–5) + Upstash PAYG (~$1–3) + R2 (<$1).

**20 accounts:** CX33 + CX23 (~$11.50) + Neon Launch ~$10–15 + Upstash $10 + R2 ~$1.

**40 accounts:** CX33 × 2 or CX43 + CX23 (~$18–21) + Neon Launch ~$15–25 + Upstash $10 + R2 ~$2.

**80 accounts:** CX43 + 2×CX33 (~$27) + Neon Scale ~$30–50 + Upstash $10 + R2 ~$3–5.

Note: Hetzner prices are 30–37% higher than the 2025 figures in the previous version of this document.

### B) AWS expert-configured (EC2 + RDS + ElastiCache)

This replaces the old Lightsail-centered estimate with actual service-level line items.

| Accounts | Infra Estimate | AI (Flash-Lite) | Total |
| --- | ---: | ---: | ---: |
| 10 | $50–60 | $4–5 | $54–65 |
| 20 | $95–115 | $8–10 | $103–125 |
| 40 | $120–160 | $16–20 | $136–180 |
| 80 | $155–200 | $33–40 | $188–240 |

AWS infra breakdown by tier:

**10 accounts:** EC2 t4g.small $12.26 + RDS db.t4g.micro $21.90 + ElastiCache t4g.micro ~$15 + S3 ~$2 = ~$51.

**20 accounts:** EC2 t4g.medium $24.53 + t4g.small $12.26 + RDS db.t4g.micro $21.90 + ElastiCache ~$15 + S3 ~$3 = ~$77–100 (add NAT/LB as needed).

**40 accounts:** EC2 t4g.medium + t4g.medium + RDS db.t4g.small $51.10 + ElastiCache ~$18 + S3/LB = ~$125–155.

**80 accounts:** EC2 t4g.medium + 2×t4g.small + RDS db.t4g.small $51.10 + ElastiCache ~$20 + LB ~$20 + S3 ~$5 = ~$160–200.

Notes:

- AWS pricing spread is narrower here because it uses exact instance rates rather than bundled Lightsail bundles.
- Data transfer and CloudWatch/observability costs can add $10–20/month at higher account counts.
- Reserved Instances (1-year) reduce EC2 costs by ~30%; use on-demand until load patterns are proven.

## 11) Optional Mailbox License Cost Layer

If mailbox licenses are part of your budget, add this separately:

- Monthly mailbox cost = accounts × local per-user Google Workspace price.

Example at $6/user-month:

| Accounts | License Add-on |
| --- | ---: |
| 10 | $60 |
| 20 | $120 |
| 40 | $240 |
| 80 | $480 |

Use your country-specific Google Workspace pricing for final procurement.

## 12) Should You Use AWS?

### Use low-cost stack when

- Target is 10–80 accounts.
- Cost-sensitive; team is comfortable with Docker + Postgres + Redis operations.
- No enterprise compliance mandate.

### Prefer AWS when

- Strict enterprise controls required (IAM, VPC, private networking, audit-heavy).
- Formalized DR/HA posture with AWS-managed building blocks.
- Procurement or security policy mandates AWS.

## 13) Practical Rollout Plan

### Phase 1: 10 accounts

- Deploy single Hetzner CX33 with n8n Community Edition.
- Neon Free or Launch Postgres; Upstash PAYG Redis.
- Set confidence threshold with mandatory human review fallback.
- Track send rate, error rate, and review rate.

### Phase 2: 20–40 accounts

- Move to n8n queue mode; add CX23 worker node.
- Upgrade Neon to Launch plan; Upstash to $10 fixed plan.
- Introduce per-account throttles and retry/backoff.
- Add dashboards for queue lag, execution latency, and failure class.
- Evaluate whether any agent flow needs LangGraph; default answer is no.

### Phase 3: 80 accounts

- Add second worker (CX33); upgrade main to CX43.
- Upgrade Neon to Scale plan.
- Add load-balanced webhook processors.
- Add change windows and runbook for account suspension/unusual Gmail errors.
- Periodically tune LLM routing to keep Flash usage controlled.
- Add LangGraph microservice only if iterative multi-hop agent logic is proven necessary.

## 14) Reference URLs

- Gmail API usage limits: https://developers.google.com/workspace/gmail/api/reference/quota
- Gmail sending limits (Workspace): https://knowledge.workspace.google.com/admin/gmail/gmail-sending-limits-in-google-workspace
- n8n queue mode docs: https://docs.n8n.io/hosting/scaling/queue-mode/
- n8n performance page: https://docs.n8n.io/hosting/scaling/performance-benchmarking/
- n8n pricing: https://n8n.io/pricing/
- Gemini API pricing: https://ai.google.dev/gemini-api/docs/pricing
- AWS EC2 on-demand pricing: https://aws.amazon.com/ec2/pricing/on-demand/
- AWS RDS pricing: https://aws.amazon.com/rds/postgresql/pricing/
- AWS ElastiCache pricing: https://aws.amazon.com/elasticache/pricing/
- EC2 instance pricing reference: https://www.economize.cloud/resources/aws/pricing/ec2/t4g.small/
- RDS db.t4g.micro pricing reference: https://www.economize.cloud/resources/aws/pricing/rds/db.t4g.micro/
- DigitalOcean Droplet pricing: https://www.digitalocean.com/pricing/droplets
- Hetzner Cloud pricing (post-April 2026): https://costgoat.com/pricing/hetzner
- Hetzner price increase notice: https://www.hetzner.com/pressroom/statement-price-adjustment/
- Neon pricing: https://neon.com/pricing
- Upstash Redis pricing: https://upstash.com/pricing/redis
- Cloudflare R2 pricing: https://developers.cloudflare.com/r2/pricing/
- Backblaze B2 pricing: https://www.backblaze.com/cloud-storage/pricing

## 15) Final Recommendation

For this specific 10–80 account target, start with the Hetzner + Neon + Upstash low-cost stack:

- n8n Community Edition (self-hosted, free) — no n8n licensing cost.
- Queue-ready architecture by account 20.
- Neon Launch/Scale for managed Postgres; Upstash fixed $10 plan for Redis.
- Flash-Lite-first AI routing with policy-based escalation to Flash.
- No LangGraph needed unless a specific multi-hop agent flow proves unworkable in n8n.

Updated total cost envelope (infra + AI, excluding mailbox licenses):

| Accounts | Hetzner stack | AWS stack |
| --- | --- | --- |
| 10 | $12–21/month | $54–65/month |
| 20 | $40–50/month | $103–125/month |
| 40 | $58–78/month | $136–180/month |
| 80 | $98–132/month | $188–240/month |

The Hetzner stack is meaningfully cheaper even after the April 2026 price increases. Switch to AWS only when compliance or enterprise constraints require it.
