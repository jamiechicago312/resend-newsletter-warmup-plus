# Repository notes

## Purpose
Standalone portfolio extraction of a Resend warm-up + broadcast system.

## Layout
- `email_tools/warmup/`: warm-up and broadcast Python logic
- `email_tools/bounce_management/`: CSV cleanup scripts
- `email_tools/create-newsletter/`: AI-assisted content generation
- `api/`: serverless entrypoints
- `.github/workflows/`: operator-facing GitHub Actions
- `docs/`: architecture and workflow notes

## Validation commands
- `python -m compileall email_tools api`
- `python email_tools/create-newsletter/validate_generated_newsletter.py --newsletter-date 20260601`
- `pytest email_tools/warmup/test_warmup.py email_tools/warmup/test_broadcast.py`

## Sanitization rules applied
- real domains, emails, audience IDs, and webhook URLs replaced with placeholders
- only one sample newsletter retained
- template content rebranded to Acme Company
