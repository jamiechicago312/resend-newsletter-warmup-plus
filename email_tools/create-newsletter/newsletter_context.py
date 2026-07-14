#!/usr/bin/env python3
"""Helpers for computing newsletter generation context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


DATE_FORMAT = "%Y%m%d"
NEWSLETTER_SUFFIX = "-newsletter"


@dataclass(frozen=True)
class NewsletterContext:
    newsletter_date: str
    previous_newsletter_date: str
    previous_newsletter_path: Path
    current_date: str


def build_newsletter_context(
    newsletter_date: str,
    template_root: str | Path = "email_tools/templates",
    today: datetime | None = None,
) -> NewsletterContext:
    current_path, previous_path = find_neighboring_newsletters(newsletter_date, template_root)
    current_date = (today or datetime.now(timezone.utc)).strftime(DATE_FORMAT)
    return NewsletterContext(
        newsletter_date=current_path.name.removesuffix(NEWSLETTER_SUFFIX),
        previous_newsletter_date=previous_path.name.removesuffix(NEWSLETTER_SUFFIX),
        previous_newsletter_path=previous_path,
        current_date=current_date,
    )


def find_neighboring_newsletters(
    newsletter_date: str,
    template_root: str | Path = "email_tools/templates",
) -> tuple[Path, Path]:
    target_date = _parse_date(newsletter_date)
    root = Path(template_root)
    newsletters = sorted(
        path for path in root.glob(f"*{NEWSLETTER_SUFFIX}") if _is_dated_newsletter(path.name)
    )

    current_path = root / f"{newsletter_date}{NEWSLETTER_SUFFIX}"
    previous_path: Path | None = None

    for path in newsletters:
        path_date = _parse_date(path.name.removesuffix(NEWSLETTER_SUFFIX))
        if path_date < target_date:
            previous_path = path
        if path.name == current_path.name:
            current_path = path

    if previous_path is None:
        raise ValueError(f"No previous newsletter found before {newsletter_date}")

    return current_path, previous_path


def format_release_notes_context(context: NewsletterContext) -> str:
    return "\n".join(
        [
            "## Release Notes Requirements",
            f"- Previous newsletter date: {context.previous_newsletter_date}",
            f"- Release note window: {context.previous_newsletter_date} through {context.current_date}",
            "- You MUST include a `Release Notes` section immediately before the conclusion/sign-off in both `body.jinja2` and `draft.md`.",
            "- Review releases for the tracked product repositories within that date window.",
            "- If one or more repos released during the window, summarize the most important updates with links.",
            "- If none of the tracked repos released during the window, still include the section and say there were no major product releases since the last newsletter, with links to the release pages.",
        ]
    )


def _is_dated_newsletter(name: str) -> bool:
    if not name.endswith(NEWSLETTER_SUFFIX):
        return False

    stem = name.removesuffix(NEWSLETTER_SUFFIX)
    if len(stem) != 8 or not stem.isdigit():
        return False

    try:
        _parse_date(stem)
    except ValueError:
        return False

    return True


def _parse_date(value: str) -> datetime:
    return datetime.strptime(value, DATE_FORMAT)
