# Broadcast Warmup System

Complete guide for the 4-week email warmup campaign using Resend Broadcasts API.

---

## Overview

**Goal**: Warm up ~240K contacts over 4 weeks using Resend Broadcasts

**Strategy**:
- 2 broadcasts per week (Day 1 + Day 2, 24 hours apart)
- Each broadcast sends to a pre-created Resend Audience
- Automatic scheduling at 12pm ET
- Auto-discovers latest newsletter template from main branch
- Tracks bounces, unsubscribes, and complaints

**Architecture**:
```
GitHub Actions (manual trigger)
    ↓
Vercel API (/api/broadcast/schedule)
    ↓
Database (Neon - campaign scheduled)
    ↓
Vercel Cron (every 10 min checks for pending sends)
    ↓
Resend Broadcasts API (sends to audience at 12pm ET)
    ↓
Resend Webhooks (bounces, unsubscribes)
    ↓
Database (events tracked)
```

---

## Quick Start

### 1. One-Time Setup

#### Upload CSVs to Resend
1. Go to https://resend.com/audiences
2. Create 8 audiences by uploading your CSV files:
   - `week1-a.csv` → `Week 1 Day 1 Warmup` → Copy audience ID
   - `week1-b.csv` → `Week 1 Day 2 Warmup` → Copy audience ID
   - (repeat for weeks 2-4)

#### Set Environment Variables in Vercel
Go to **Vercel → Settings → Environment Variables** and add:

```bash
# Production audiences (required for weeks 1-4)
WEEK1_DAY1_ID=aud_xxxxx
WEEK1_DAY2_ID=aud_yyyyy
WEEK2_DAY1_ID=aud_zzzzz
WEEK2_DAY2_ID=aud_aaaaa
WEEK3_DAY1_ID=aud_bbbbb
WEEK3_DAY2_ID=aud_ccccc
WEEK4_DAY1_ID=aud_ddddd
WEEK4_DAY2_ID=aud_eeeee

# Test audiences (required for test mode)
TEST_DAY1_ID=aud_test1
TEST_DAY2_ID=aud_test2
```

#### Apply Database Migration
```bash
psql "$DATABASE_URL" -f email_tools/warmup/broadcast_migration.sql
```

#### Deploy to Vercel
```bash
vercel --prod
```

### 2. Run a Campaign

**Via GitHub Actions** (recommended):
1. Go to **Actions** → **Warmup Broadcast**
2. Click **Run workflow**
3. Select week: `test`, `1`, `2`, `3`, or `4`
4. Leave template_dir empty (auto-discovers latest newsletter)
5. Click **Run workflow**

The system will:
- Auto-discover the latest newsletter template from main branch
- Schedule Day 1 for next 12pm ET
- Schedule Day 2 for 24 hours after Day 1
- Vercel cron automatically sends at scheduled times

### 3. Monitor

```bash
# List all campaigns (easiest way to check status)
curl -H "Authorization: Bearer $CRON_SECRET" \
  "https://warmup-api.acme.example/api/broadcast/status"

# Get specific campaign details
curl -H "Authorization: Bearer $CRON_SECRET" \
  "https://warmup-api.acme.example/api/broadcast/status?campaign_id=warmup-test-20260407"

# Or via CLI
python -m email_tools.warmup.broadcast_cli list
python -m email_tools.warmup.broadcast_cli status warmup-test-20260407
```

### 4. Cancel (if needed)

**Via GitHub Actions** (recommended):
1. Go to **Actions** → **Warmup Broadcast Cancel**
2. Click **Run workflow**
3. Select `specific campaign` or `all pending`
4. If specific, enter the campaign_id
5. Click **Run workflow**

**Via API:**
```bash
# Cancel specific campaign
curl -X POST \
  -H "Authorization: Bearer $CRON_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"campaign_id": "warmup-test-20260407"}' \
  https://warmup-api.acme.example/api/broadcast/cancel

# Cancel ALL pending sends
curl -X POST \
  -H "Authorization: Bearer $CRON_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"all": true}' \
  https://warmup-api.acme.example/api/broadcast/cancel
```

---

## Scheduling Logic

**Smart 12pm ET Scheduling:**
- Trigger **before noon ET** → Day 1 sends **same day at 12pm ET**
- Trigger **after noon ET** → Day 1 sends **next day at 12pm ET**
- Day 2 always sends **24 hours after Day 1**

| Trigger Time | Day 1 Send | Day 2 Send |
|--------------|------------|------------|
| Mon 11am ET  | Mon 12pm ET | Tue 12pm ET |
| Mon 2pm ET   | Tue 12pm ET | Wed 12pm ET |

---

## Test Mode

**Always test before production sends!**

### Setup Test Audiences

Create a small CSV with test recipients:
```csv
email,first_name,last_name
you@company.com,Your,Name
teammate@company.com,Team,Member
```

Upload to Resend twice:
1. Create `TEST - Broadcast Day 1` → Set as `TEST_DAY1_ID`
2. Create `TEST - Broadcast Day 2` → Set as `TEST_DAY2_ID`

### Run Test Campaign

Use **Warmup Broadcast** workflow and select **test** from the dropdown, or:

```bash
# Via CLI
python -m email_tools.warmup.broadcast_cli schedule 0 email_tools/templates/20260406-newsletter

# Via API
curl -X POST \
  -H "Authorization: Bearer $CRON_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"week_number": 0, "test_mode": true}' \
  https://warmup-api.acme.example/api/broadcast/schedule
```

### Test Checklist

- [ ] Campaign schedules correctly (check database)
- [ ] Day 1 sends at next 12pm ET
- [ ] Test email arrives in inbox
- [ ] Template renders correctly
- [ ] Day 2 sends 24 hours later
- [ ] Webhook events tracked in `broadcast_events` table

---

## API Reference

### POST /api/broadcast/schedule

Schedule a 2-day broadcast campaign.

**Headers:**
```
Authorization: Bearer {CRON_SECRET}
Content-Type: application/json
```

**Body:**
```json
{
  "week_number": 1,
  "template_dir": "email_tools/templates/20260403-newsletter",  // optional - auto-discovers if omitted
  "test_mode": false  // optional
}
```

**Response:**
```json
{
  "campaign_id": "warmup-week1-20260403",
  "week_number": 1,
  "day1_scheduled_at": "2026-04-03T16:00:00Z",
  "day2_scheduled_at": "2026-04-04T16:00:00Z",
  "day1_audience_id": "aud_xxxxx",
  "day2_audience_id": "aud_yyyyy",
  "template_dir": "/path/to/20260403-newsletter",
  "auto_discovered": true
}
```

### POST /api/broadcast/send

Send all pending broadcasts (called by Vercel cron every 10 minutes).

### GET /api/broadcast/status

List all campaigns (most recent first):

```bash
curl -H "Authorization: Bearer $CRON_SECRET" \
  "https://warmup-api.acme.example/api/broadcast/status"
```

**Response:**
```json
{
  "campaigns": [
    {
      "campaign_id": "warmup-test-20260407",
      "week_number": 0,
      "status": "scheduled",
      "day1_scheduled_at": "2026-04-07T16:00:00+00:00",
      "day2_scheduled_at": "2026-04-08T16:00:00+00:00",
      "day1_status": "pending",
      "day2_status": "pending",
      "template_dir": "/path/to/template",
      "created_at": "2026-04-06T..."
    }
  ]
}
```

### GET /api/broadcast/status?campaign_id=xxx

Get specific campaign details with event counts.

### POST /api/broadcast/cancel

Cancel pending broadcasts.

**Cancel specific campaign:**
```json
{"campaign_id": "warmup-test-20260407"}
```

**Cancel all pending:**
```json
{"all": true}
```

**Response:**
```json
{
  "campaign_id": "warmup-test-20260407",
  "cancelled_sends": ["warmup-test-20260407-day1", "warmup-test-20260407-day2"],
  "message": "Cancelled campaign and 2 pending send(s)"
}
```

---

## CLI Reference

```bash
# Schedule a campaign
python -m email_tools.warmup.broadcast_cli schedule 1 email_tools/templates/20260403-newsletter

# Check campaign status
python -m email_tools.warmup.broadcast_cli status warmup-week1-20260403

# List all campaigns
python -m email_tools.warmup.broadcast_cli list

# View event summary
python -m email_tools.warmup.broadcast_cli events

# Calculate next 12pm ET
python -m email_tools.warmup.broadcast_cli next-noon

# Manually send pending broadcasts
python -m email_tools.warmup.broadcast_cli send-pending
```

---

## Database Schema

### broadcast_campaigns
Tracks each 2-day campaign:
```sql
SELECT campaign_id, week_number, status, scheduled_day1_at, scheduled_day2_at
FROM broadcast_campaigns ORDER BY week_number;
```

### broadcast_sends
Tracks individual sends (day 1, day 2):
```sql
SELECT send_id, day_number, status, scheduled_at, completed_at
FROM broadcast_sends WHERE campaign_id = 'warmup-week1-20260403';
```

### broadcast_events
Tracks webhook events:
```sql
SELECT event_type, bounce_type, COUNT(*) 
FROM broadcast_events 
GROUP BY event_type, bounce_type;
```

---

## Environment Variables

**Required:**
| Variable | Description |
|----------|-------------|
| `WEEK1_DAY1_ID` - `WEEK4_DAY2_ID` | Resend audience IDs (8 total) |
| `TEST_DAY1_ID`, `TEST_DAY2_ID` | Test audience IDs |
| `DATABASE_URL` | Neon database connection |
| `RESEND_API_KEY` | Resend API key |
| `CRON_SECRET` | API authentication |
| `RESEND_WEBHOOK_SECRET` | Webhook verification |

**Optional:**
| Variable | Default |
|----------|---------|
| `BROADCAST_FROM_EMAIL` | `Acme Company <news@news.acme.example>` |

Warmup broadcasts always use `hello@acme.example` as the reply-to address.

---

## Troubleshooting

### Campaign Not Scheduling

```bash
# Check env vars
vercel env ls | grep -E "(WEEK|TEST)"

# Check Vercel logs
vercel logs --follow
```

### Broadcast Not Sending

```bash
# Check pending sends in database
psql "$DATABASE_URL" -c "SELECT * FROM broadcast_sends WHERE status = 'pending';"

# Manually trigger send
curl -X POST -H "Authorization: Bearer $CRON_SECRET" \
  https://warmup-api.acme.example/api/broadcast/send
```

### Webhook Events Not Tracked

1. Verify webhook is configured in Resend dashboard
2. Check `RESEND_WEBHOOK_SECRET` is set
3. Check webhook logs:
   ```bash
   vercel logs https://warmup-api.acme.example/api/warmup/webhook
   ```

### Template Not Found

The system auto-discovers templates from `email_tools/templates/`. Ensure:
- Directory matches pattern `YYYYMMDD-newsletter`
- Contains `subject.jinja2` and `body.jinja2`

---

## Weekly Schedule

| Week | Action | Contacts |
|------|--------|----------|
| 1 | Trigger workflow, select week 1 | ~60K |
| 2 | Trigger workflow, select week 2 | ~60K |
| 3 | Trigger workflow, select week 3 | ~60K |
| 4 | Trigger workflow, select week 4 | ~60K |

**Total**: 8 broadcasts, ~240K contacts

---

## After Warmup Completes

1. **Export bounces for cleanup:**
   ```sql
   SELECT DISTINCT recipient_email
   FROM broadcast_events
   WHERE event_type = 'bounced' AND bounce_type = 'hard';
   ```

2. **Review metrics:**
   ```sql
   SELECT event_type, COUNT(*) FROM broadcast_events GROUP BY event_type;
   ```

3. **Disable broadcast cron** (optional) by removing from `vercel.json`

---

## Files

| File | Purpose |
|------|---------|
| `broadcast_service.py` | Core service + template auto-discovery |
| `broadcast_handlers.py` | Vercel API handlers |
| `broadcast_cli.py` | CLI tool |
| `broadcast_migration.sql` | Database schema |
| `api/broadcast/*.py` | API endpoints (schedule, send, status, cancel) |
| `.github/workflows/warmup-broadcast.yml` | Schedule workflow |
| `.github/workflows/warmup-broadcast-cancel.yml` | Cancel workflow |
