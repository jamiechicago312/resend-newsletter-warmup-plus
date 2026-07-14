# Warm-up pipeline

The warm-up side of this project is a stateful sending system built for serverless execution.

## Responsibilities

- pace a fresh domain through a 17-day provider warm-up schedule
- assign recipients without same-day duplicates
- transition from first-touch sends to safe reuse when the fresh pool is exhausted
- record every planned and completed send in Postgres
- pause automatically when bounce or complaint thresholds drift outside guardrails
- process delivery, bounce, complaint, and unsubscribe feedback in near real time

## Main modules

| Module | Purpose |
|---|---|
| `email_tools/warmup/config.py` | campaign model + exact 17-day schedule |
| `email_tools/warmup/service.py` | orchestration, assignment, gating, send loop |
| `email_tools/warmup/db.py` | schema access layer for recipients, runs, logs, suppressions |
| `email_tools/warmup/sender.py` | Resend transactional email client + Jinja rendering |
| `email_tools/warmup/handlers.py` | HTTP handlers for cron, status, webhook, unsubscribe |
| `email_tools/warmup/tokens.py` | signed one-click unsubscribe tokens |

## Runtime flow

1. a cron request hits `/api/warmup/orchestrate`
2. the service determines the current warm-up day and remaining daily capacity
3. recipients are selected from the fresh pool first, then from the reuse pool when needed
4. each send is rendered from a newsletter template and sent through Resend
5. send state is logged for idempotency and reporting
6. webhooks update send outcomes so the next orchestration pass uses current deliverability data

## Guardrails

The pipeline is intentionally conservative.

- bounce-rate ceiling: 4%
- complaint-rate ceiling: 0.08%
- hourly throttling kicks in when the schedule defines an hourly cap
- unsubscribed or suppressed recipients are skipped on all later passes
