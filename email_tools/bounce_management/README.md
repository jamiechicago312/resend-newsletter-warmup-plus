# Bounce Management (Resend)

This folder contains bounce-management scripts and documentation for keeping our Resend contact lists clean.

## Folder layout

- `scripts/` – CLI scripts for filtering/exporting/deleting bounced contacts
- `csv/` – place to store bounce CSV exports locally (gitignored)
- `BROADCAST_BOUNCE_CLEANUP.md` – older quick-start guide (kept for reference)
- `WEBHOOK_AUTOMATION.md` – notes on automating bounce collection via Resend webhooks

## Recommended workflow: Dashboard export → filter → unsubscribe (safe)

From `growth-utils/email_tools/bounce_management/`:

```bash
# 1) Export bounces from the Resend dashboard (recommended)
#    - resend.com/emails → filter Status=bounced → Export → save into ./csv/

# 2) Keep ONLY permanent (hard) bounces
python scripts/filter_hard_bounces_only.py --input csv/all_bounces.csv --output csv/hard_bounces.csv

# 3) Keep ONLY newsletter bounces (exclude transactional like verify/welcome)
python scripts/filter_newsletter_bounces.py --input csv/hard_bounces.csv --output csv/newsletter_hard_bounces.csv

# 4) Unsubscribe them (dry-run by default)
#    This is reversible and avoids issues where external sync jobs re-add deleted contacts.
python scripts/unsubscribe_emails_from_csv.py \
  --csv csv/newsletter_hard_bounces.csv \
  --audience-id <AUDIENCE_ID>

# 5) If the dry-run looks correct, run the unsubscribe
python scripts/unsubscribe_emails_from_csv.py \
  --csv csv/newsletter_hard_bounces.csv \
  --audience-id <AUDIENCE_ID> \
  --no-dry-run


# Failures are written to not_unsubscribed.csv (email, reason)

```

### Optional: permanently delete (irreversible)

Hard bounces are usually safe to delete. However, if you have automation that re-adds
"missing" contacts back into Resend, deletion may be undone.

```bash
# Dry-run by default
python scripts/remove_emails_from_csv.py --csv csv/newsletter_hard_bounces.csv

# Actually delete globally (IRREVERSIBLE)
python scripts/remove_emails_from_csv.py --csv csv/newsletter_hard_bounces.csv --no-dry-run
```

### Bounce types (Resend export)

- **Permanent (hard bounce)**: safe to delete
- **Transient (soft bounce)**: do not delete (may succeed later)
- **Undetermined**: review manually

## If you already have a list of emails

If you have a CSV/spreadsheet where emails are in column 1:

```bash
python scripts/extract_emails_column.py --input csv/my_list.csv --output csv/emails.csv
```

Then either:

```bash
# Safer: unsubscribe (recommended)
python scripts/unsubscribe_emails_from_csv.py --csv csv/emails.csv --audience-id <AUDIENCE_ID> --no-dry-run

# Irreversible: delete globally
python scripts/remove_emails_from_csv.py --csv csv/emails.csv --no-dry-run
```

## Alternative: export bounces via API (limited)

If you cannot access the dashboard, you can export bounced emails by scanning recent emails via the Resend API.

Limitations:
- The API does **not** expose bounce type (hard/soft) or bounce reason.

```bash
python scripts/export_broadcast_bounces.py --output csv/bounced.csv --days 7

# Recommended: unsubscribe (safer)
python scripts/unsubscribe_emails_from_csv.py --csv csv/bounced.csv --audience-id <AUDIENCE_ID> --no-dry-run

# Optional: permanently delete
python scripts/remove_emails_from_csv.py --csv csv/bounced.csv --no-dry-run
```

## Compare two CSVs and remove duplicates

```bash
python scripts/compare_and_remove.py --first csv/verify_bounces.csv --second csv/newsletter_bounces.csv --output csv/newsletter_only.csv
```

## Deduplicate a CSV (one row per email)

If a CSV contains multiple rows for the same email address, you can dedupe it:

```bash
# Overwrite the input CSV
python scripts/dedupe_emails_csv.py --csv csv/newsletter_hard_bounces.csv

# Or write to a new file
python scripts/dedupe_emails_csv.py --csv csv/newsletter_hard_bounces.csv --output csv/newsletter_hard_bounces_deduped.csv
```

