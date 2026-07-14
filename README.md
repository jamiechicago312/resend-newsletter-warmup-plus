# Resend Newsletter Warm-Up Plus

A standalone portfolio project that extracts and documents a production email deliverability system built around Resend, Python serverless handlers, GitHub Actions, and AI-assisted newsletter generation.

This repo showcases two linked systems:

1. a transactional warm-up pipeline that ramps a fresh sending domain from zero to the provider\s full daily warm-up ceiling, while handling bounces, complaints, and one-click unsubscribes through webhook-driven state updates
2. a segmented broadcast pipeline that schedules newsletter sends across paired audiences and scales the operation into a high-volume daily cadence

The code is intentionally close to production. I kept the real architecture, flow control, database migrations, handler boundaries, and operator workflows, then scrubbed sensitive and identifiable details:

- domains, sender addresses, audience IDs, and webhook URLs now use placeholders
- sample recipient data is synthetic
- the featured newsletter template was rebranded for `Acme Company`
- only one sample newsletter template is included

## What this project demonstrates

- exact warm-up schedule encoding as data, not hard-coded branching logic
- serverless orchestration with durable send state in Postgres
- webhook-driven bounce, complaint, and unsubscribe handling
- safety gates that pause sends when deliverability thresholds are breached
- a 4-week broadcast ramp driven by paired audience IDs
- GitHub Actions as the operator surface for scheduling, status checks, cancellation, and content generation
- AI-assisted newsletter generation with validation before opening a PR
- CSV-first bounce remediation utilities that are dry-run and idempotent by default

## Scale story

The transactional pipeline in this repo implements the provider\s published 17-day path to **57,000 emails/day** for a fresh domain. In production, that warm-up foundation fed a broader segmented broadcast operation that ultimately supported **75k+ daily contact volume** across newsletter audiences.

## Repository layout

```text
.
├── api/
│   ├── broadcast/              # serverless stubs for schedule/send/status/cancel
│   └── warmup/                 # serverless stubs for orchestrate/status/webhook/unsubscribe
├── docs/
│   ├── ARCHITECTURE.md         # deeper design notes for the warm-up state machine
│   ├── TIMELINE.md             # development timeline for the extracted system
│   ├── bounce-management.md    # bounce cleanup workflow and scripts
│   ├── broadcast-ramp.md       # audience-pair broadcast design
│   ├── warmup-pipeline.md      # warm-up and send orchestration notes
│   └── workflows.md            # GitHub Actions and issue-template automation
├── email_tools/
│   ├── bounce_management/      # 9 CSV-oriented cleanup scripts + docs
│   ├── create-newsletter/      # AI-assisted newsletter generation helpers
│   ├── templates/
│   │   ├── _standard-template/
│   │   └── 20260601-newsletter/
│   ├── warmup/                 # core warm-up + broadcast Python modules
│   ├── get_email_history.py
│   ├── newsletter_template.md
│   ├── requirements.txt
│   ├── sample_recipients.csv
│   └── send_to_audience_direct.py
├── .github/
│   ├── ISSUE_TEMPLATE/newsletter.yml
│   └── workflows/
└── requirements.txt
```

## Core architecture

### 1. Transactional warm-up

- `email_tools/warmup/config.py` encodes the full 17-day schedule
- `email_tools/warmup/service.py` owns assignment, throttling, safety gates, and orchestration
- `email_tools/warmup/db.py` persists runs, recipients, assignments, send logs, and suppressions
- `api/warmup/orchestrate.py` is the cron entrypoint
- `api/warmup/webhook.py` ingests bounce/complaint/delivery events
- `api/warmup/unsubscribe.py` handles one-click opt-out

### 2. Broadcast ramp

- `email_tools/warmup/broadcast_service.py` maps week numbers to paired audience IDs
- `api/broadcast/schedule.py` queues a 2-day campaign
- `api/broadcast/send.py` fires scheduled sends from cron
- `api/broadcast/status.py` exposes operator visibility
- `api/broadcast/cancel.py` is the panic button

### 3. AI-assisted newsletter generation

- a GitHub issue carries a YAML request manifest
- validation scripts reject malformed requests early
- `run_agent.py` invokes an AI agent to draft `subject.jinja2`, `body.jinja2`, and `draft.md`
- the workflow opens a PR only after generated content passes structural validation

## Featured template

Only one sanitized template is included in this public repo:

- `email_tools/templates/20260601-newsletter/`

It preserves the real production structure and layout patterns while removing private branding and operator-specific details.

## Environment variables

At minimum, the code expects the following for live usage:

| Variable | Purpose |
|---|---|
| `RESEND_API_KEY` | Resend API authentication |
| `DATABASE_URL` | Postgres connection string |
| `CRON_SECRET` | bearer token for operator-facing schedule/status/cancel endpoints |
| `RESEND_WEBHOOK_SECRET` | webhook signature verification |
| `WARMUP_BASE_URL` | public base URL used in unsubscribe links |
| `WEEK1_DAY1_ID` ... `WEEK4_DAY2_ID` | paired broadcast audience IDs |
| `TEST_DAY1_ID`, `TEST_DAY2_ID` | test-mode audiences |
| `BROADCAST_FROM_EMAIL` | sender identity for broadcast sends |
| `LLM_API_KEY` | AI model credential for newsletter generation |
| `LLM_MODEL` | optional model override for `run_agent.py` |
| `LLM_BASE_URL` | optional LLM endpoint override |

See the docs folder for detailed behavior.

## Local setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Quick validation commands:

```bash
python email_tools/create-newsletter/validate_generated_newsletter.py --newsletter-date 20260601
python -m compileall email_tools api
pytest email_tools/warmup/test_warmup.py email_tools/warmup/test_broadcast.py
```

## Privacy note

This repository is a portfolio extraction. Any credentials, live audience identifiers, real contact data, internal hostnames, and production-brand details have been removed or replaced with placeholders before publication.
