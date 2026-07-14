# Warm-up Deployment Guide

This guide walks through standing up the hosted warm-up workflow from scratch:
Neon for durable state, Vercel for the cron and webhook endpoints, and Resend
for actual email delivery.

---

## Prerequisites

- Access to the **Vercel** team dashboard (make sure you have access before deployment)
- Access to **Neon** (create a free account at https://neon.tech if needed)
- Access to **Resend** (https://resend.com) with an API key that can send from
  `no-reply@news.acme.example`
- This repository checked out and the Vercel CLI installed (`npm i -g vercel`)


If you're running the CLI locally from WSL or another distro-managed Python
installation, create a virtualenv before installing dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Load .env
```bash
 set -a
 source <(sed 's/\r$//' .env)
 set +a
```

---

## 1. Create the Neon database

1. Log into https://console.neon.tech and create a new **Project** named
   something like `acme-warmup`.
2. Neon creates a default branch (`main`) and a default database (`neondb`).
   Keep these defaults.
3. From the **Connection Details** panel, copy the **pooled connection string**.
   It looks like:
   ```
   postgresql://username:password@ep-xxx.us-east-2.aws.neon.tech/neondb?sslmode=require
   ```
   Save this — you'll add it to Vercel as `DATABASE_URL`.
4. Run the schema migration. In the Neon SQL editor (or any Postgres client),
   paste and run:
   ```
   email_tools/warmup/migration.sql
   ```
   This creates the four warm-up tables. The Python app also auto-migrates on
   first connect, so this step is optional but recommended to verify the schema
   looks right before deploying.

---

## 2. Link the repository to Vercel

1. In the Vercel dashboard, click **Add New → Project** and import the
   `your-repository` repository.
2. Set the **Framework Preset** to **Other** (this is a Python serverless
   project, not a Next.js app).
3. Leave the build settings empty for now — Vercel auto-detects Python
   functions in `api/`.
4. Click **Deploy** once to create the project record. The first deploy will
   likely fail because env vars are not set yet. That is expected.

---

## 3. Set required environment variables

Go to **Vercel Dashboard → growth-utils project → Settings →
Environment Variables** and add every variable below.

All variables should be set for **Production**, **Preview**, and
**Development** unless noted.

| Variable | Where to get it | Notes |
|---|---|---|
| `DATABASE_URL` | Neon → Connection Details (pooled string) | Must include `?sslmode=require` |
| `RESEND_API_KEY` | Resend → API Keys | Must be able to send from `news.acme.example` |
| `CRON_SECRET` | `openssl rand -hex 32` | Protects `/api/warmup/orchestrate` and `/api/warmup/status`. **Required — endpoints reject all requests when absent.** |
| `RESEND_WEBHOOK_SECRET` | Set after step 5 below | Protects `/api/warmup/webhook`. **Required — endpoint rejects all requests when absent.** |
| `RESEND_AUDIENCE_ID` | Resend → Audiences → your audience ID | Used by the unsubscribe handler to mark contacts as unsubscribed in Resend. Optional but strongly recommended for compliance. |
| `WARMUP_BASE_URL` | Your Vercel production URL, e.g. `https://warmup-api.acme.example` | Used to build per-recipient signed unsubscribe links. Required for working unsubscribe in warm-up emails. |
| `WARMUP_UNSUBSCRIBE_SECRET` | `openssl rand -hex 32` | Signs the unsubscribe tokens so they can't be forged. Required for working unsubscribe in warm-up emails. |
| `WARMUP_CONFIG_PATH` | Optional — defaults to `example_campaign.json` in the warmup folder | Override only if you move the config file elsewhere. |

> **Tip:** You can also set variables with the CLI:
> ```bash
> vercel env add CRON_SECRET
> ```

---

## 4. Deploy

```bash
vercel --prod
```

After deploy, confirm the functions exist:

```bash
# Should return 401 (auth working, not 404)
curl https://warmup-api.acme.example/api/warmup/status

# Should return 400 "Invalid or expired unsubscribe link" (not 404)
curl https://warmup-api.acme.example/api/warmup/unsubscribe
```

---

## 5. Configure the Resend webhook

The webhook endpoint receives bounce and complaint events from Resend so the
kill switch can fire automatically.

1. Log into Resend → **Webhooks** → **Add endpoint**.
2. Set the URL to:
   ```
   https://warmup-api.acme.example/api/warmup/webhook
   ```
3. Select the events you want to receive. At minimum enable:
   - `email.bounced`
   - `email.complained`
   - `email.delivery_delayed` (optional, useful for monitoring)
4. After saving, Resend shows a **Signing Secret** (a `whsec_...` string).
   Copy it.
5. Go back to Vercel → Environment Variables and add:
   ```
   RESEND_WEBHOOK_SECRET = whsec_...
   ```
6. Redeploy for the env var to take effect:
   ```bash
   vercel --prod
   ```

---

## 6. Import recipients

Export your recipient list from Resend as a CSV. The file must have at minimum
an `email` column. Include an `engagement` column with values `clicked`,
`opened`, or `delivered` so recipients are assigned in quality order (clicked
first → opened → delivered → unknown).

Example CSV header:
```
email,name,engagement,unsubscribed
```

Run the import locally (or from any machine with database access):

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  import-csv /path/to/your-export.csv
```

The command deduplicates by email, skips rows marked `unsubscribed`/`bounced`,
and reports insert/update/skip counts. It is safe to rerun.

---

## 7. Preview the full plan

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  dry-run-plan
```

This previews the entire warm-up schedule from the effective start date through
the day the run reaches the configured target daily cap. In the example config,
that is Resend's exact 17-day path to 57,000/day, including the published
hourly caps. If the run has not started yet, the preview assumes the start date
is today; once you trigger the first live send, that date is locked into the
run state. No email is sent.

Review that:
- The right template key appears for each campaign day, especially after a newer dated newsletter folder is added under `template_root`
- The projected daily totals match your recipient pool size and timeline
- The final preview day reaches the intended target daily cap

---

## 8. Verify the Vercel cron is firing

After deploying, go to **Vercel Dashboard → your project → Cron Jobs**.
You should see the `*/10 * * * *` job listed for `/api/warmup/orchestrate`.

To trigger it manually before the campaign starts:

```bash
curl -X POST \
  -H "Authorization: Bearer $CRON_SECRET" \
  "https://warmup-api.acme.example/api/warmup/orchestrate?dry_run=true"
```

Expected response: a JSON object with `"status": "dry_run"` showing what
*would* be sent.

When you are ready to send for real, remove the `dry_run=true` query parameter:

```bash
curl -X POST \
  -H "Authorization: Bearer $CRON_SECRET" \
  https://warmup-api.acme.example/api/warmup/orchestrate
```

That triggers one live orchestrator tick immediately using the same logic as the
Vercel cron job. If you prefer to run it locally instead of over HTTP, use:

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  send-batch
```

---

## 9. Check status

```bash
curl -H "Authorization: Bearer $CRON_SECRET" \
  https://warmup-api.acme.example/api/warmup/status
```

Or locally:

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  status
```

The status output shows:
- `status`: `running` or `paused`
- `schedule_start_date`: the locked-in start date for this run
- `schedule_end_date`: the day the configured ramp reaches its target daily cap
- `recipient_counts`: total / suppressed / available
- `sent_total`: emails sent so far
- `next_pending_date`: next date with unsent assignments
- `health`: current bounce rate, complaint rate, and whether thresholds are
  breached

---

## 10. Pause and resume

**Pause manually** (e.g., before investigating a bounce spike):

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  pause --reason "Investigating bounce rate"
```

Or via HTTP:

```bash
# There is no HTTP pause endpoint — use the CLI or connect to the DB directly.
```

**Resume:**

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  resume
```

The orchestrator will also auto-pause if:
- Bounce rate exceeds **4%** over the rolling 72-hour window
- Complaint/spam rate exceeds **0.08%** over the same window

When auto-paused, the `status` command shows the breach reason in
`pause_reason`.

---

## 11. Engagement-based recipient ordering

The import command reads an `engagement` column (or `last_engagement`,
`activity`, etc.) and assigns a tier to each recipient:

| Value | Tier | Meaning |
|---|---|---|
| `clicked` | 1 (best) | Previously clicked a link |
| `opened` | 2 | Opened but did not click |
| `delivered` | 3 | Received but did not open |
| anything else | 4 | No prior data |

Recipients are assigned to warm-up days in tier order (tier 1 first). This
means the very first days of the warm-up — when your domain reputation is most
fragile — only go to your most engaged contacts. Later days naturally absorb
lower-tier recipients as the pool grows.

**Mixing within a day is fine.** Once all tier-1 contacts are assigned, day N
might contain a mix of tier-2 and tier-3 recipients. This is expected and
actually better than leaving gaps in the schedule.

---

## Environment variable quick reference

```
DATABASE_URL                  Neon pooled connection string (postgresql://...)
RESEND_API_KEY                Resend API key for sending from news.acme.example
CRON_SECRET                   Random secret for orchestrate/status auth
RESEND_WEBHOOK_SECRET         whsec_... string from Resend webhook settings
RESEND_AUDIENCE_ID            Resend audience ID for unsubscribe sync (recommended)
WARMUP_BASE_URL               https://warmup-api.acme.example (for unsubscribe URLs)
WARMUP_UNSUBSCRIBE_SECRET     Random secret for signing unsubscribe tokens
WARMUP_CONFIG_PATH            Optional - auto-resolves to example_campaign.json
```

`CRON_SECRET` and `RESEND_WEBHOOK_SECRET` are required; their endpoints reject
all requests when absent. `WARMUP_BASE_URL` and `WARMUP_UNSUBSCRIBE_SECRET` are
required for working per-recipient unsubscribe links in warm-up emails.

---

## Troubleshooting

**401 on status/orchestrate endpoint**
→ Check that `CRON_SECRET` is set in Vercel and that your `Authorization:
Bearer <secret>` header matches exactly.

**"Webhook verification is not configured" error**
-> Set `RESEND_WEBHOOK_SECRET` in Vercel and redeploy.

**"No template found" or FileNotFoundError during send**
-> Confirm `template_root` in `example_campaign.json` points to the newsletter
template directory (currently `../templates` relative to the config file), and
that it contains at least one dated folder matching `YYYYMMDD-newsletter/` with
both `subject.jinja2` and `body.jinja2` present. The warm-up loader will pick
the newest dated newsletter available for each campaign day.

**Campaign stays paused after fixing an issue**
→ Run `resume` (see section 10) to restart sending.

**Want to test a single send without the Vercel cron**
→ Use `send-batch --dry-run` locally to verify what would fire, then drop
`--dry-run` to send one real batch.

**Clear the database**
If this DB is only for warm-up and you want to wipe the test run completely, do this in Postgres/Neon:

```
DELETE FROM warmup_assignments;
DELETE FROM warmup_events;
DELETE FROM warmup_runs;
DELETE FROM warmup_recipients;
```
