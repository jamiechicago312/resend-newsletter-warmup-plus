# GitHub workflows

GitHub Actions is the operator surface for this project.

## Included workflows

| Workflow | Purpose |
|---|---|
| `create-newsletter.yml` | validate a newsletter request, run the AI drafting flow, and open a PR |
| `warmup-broadcast.yml` | schedule a 2-day broadcast campaign |
| `warmup-broadcast-status.yml` | inspect queued or completed campaign state |
| `warmup-broadcast-cancel.yml` | cancel a specific or pending campaign |
