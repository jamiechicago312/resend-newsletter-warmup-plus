# Bounce Cleanup - Quick Start

This guide helps you clean up bounced emails after sending a newsletter/broadcast.

## Recommended (safe): Dashboard export → filter hard bounces → delete

Run these from `growth-utils/email_tools/bounce_management/`.

### Step 1: Export bounces from the Resend dashboard

1. Go to https://resend.com/emails
2. Filter by:
   - Status: `bounced`
   - Date range: whatever you need (e.g., last 15 days)
3. Click **Export**
4. Save the CSV into `./csv/` (example: `csv/all_bounces.csv`)

### Step 2: Keep ONLY permanent (hard) bounces

```bash
python scripts/filter_hard_bounces_only.py --input csv/all_bounces.csv --output csv/hard_bounces.csv
```

### Step 3: Keep ONLY newsletter bounces

```bash
python scripts/filter_newsletter_bounces.py --input csv/hard_bounces.csv --output csv/newsletter_hard_bounces.csv
```

### Step 4: Delete globally from Resend (dry-run first)

```bash
# Dry run (recommended)
python scripts/remove_emails_from_csv.py --csv csv/newsletter_hard_bounces.csv

# Irreversible delete
python scripts/remove_emails_from_csv.py --csv csv/newsletter_hard_bounces.csv --no-dry-run
```

## Alternative: export bounces via API (limited)

If you cannot access the dashboard, you can scan recent emails via the Resend API.

Limitations:
- The API does **not** expose bounce type (hard vs soft) or bounce reason.

```bash
python scripts/export_broadcast_bounces.py --output csv/bounced.csv --days 7
python scripts/remove_emails_from_csv.py --csv csv/bounced.csv --no-dry-run
```

## Important notes

- Deletion is **global** (removes contacts from *all* audiences) and **irreversible**.
- Only delete **hard** bounces. Soft bounces may resolve later.

## Need help?

See `README.md` in this folder for the full workflow and additional utilities.
