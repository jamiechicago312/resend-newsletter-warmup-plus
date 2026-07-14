# Email tools

This package contains the operational pieces used by the warm-up and broadcast systems.

## Subdirectories

- `warmup/` — transactional warm-up orchestration, database access, handlers, tests, and deployment docs
- `bounce_management/` — CSV-first bounce cleanup scripts
- `create-newsletter/` — AI-assisted content generation flow used by the GitHub Action
- `templates/` — the shared standard template plus one sanitized featured newsletter

## Common tasks

### Preview a scheduled warm-up

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  dry-run-plan
```

### Run one orchestrated send tick

```bash
python -m email_tools.warmup.cli \
  --config email_tools/warmup/example_campaign.json \
  --database-url "$DATABASE_URL" \
  send-batch --dry-run
```

### Validate the featured newsletter template

```bash
python email_tools/create-newsletter/validate_generated_newsletter.py --newsletter-date 20260601
```

### Create a direct broadcast manually

```bash
python email_tools/send_to_audience_direct.py \
  email_tools/templates/20260601-newsletter \
  --audience-id "aud_example" \
  --from-email "Acme Company <hello@acme.example>" \
  --test
```

## Notes

- all live credentials are expected from environment variables
- bounce-management CSVs should live under a gitignored `csv/` working directory
- the included newsletter template is intentionally sanitized for public portfolio use
