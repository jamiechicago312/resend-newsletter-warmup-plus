# AI-assisted newsletter generation

These scripts support a GitHub Actions workflow that turns a structured issue into a draft newsletter PR.

## Flow

1. validate the YAML request manifest
2. build prompt context from the previous newsletter
3. invoke the AI drafting script
4. validate the generated files
5. open a PR for human review

## Files

- `request_parser.py` — parse and normalize the issue manifest
- `validate_issue.py` — fail fast on bad or incomplete requests
- `extract_issue_data.py` — turn the issue into structured prompt input
- `newsletter_context.py` — derive previous-newsletter context and release-note window
- `newsletter_prompt.md` — instructions for the drafting agent
- `run_agent.py` — wrapper around the SDK-based drafting flow
- `validate_generated_newsletter.py` — structural validation before PR creation

## Required secrets for the workflow

- `GITHUB_TOKEN`
- `LLM_API_KEY`
- optional: `LLM_MODEL`, `LLM_BASE_URL`
