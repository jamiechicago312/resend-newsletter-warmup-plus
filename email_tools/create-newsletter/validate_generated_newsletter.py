#!/usr/bin/env python3
"""Validate generated newsletter structure before opening a PR."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


BODY_RELEASE_MARKERS = (
    '<p class="section-heading">Release Notes</p>',
    '<p class="section-heading">Recent Updates</p>',
)
DRAFT_RELEASE_MARKERS = (
    '## Release Notes',
    '## Recent Updates',
)
BODY_CONCLUSION_MARKERS = (
    '<div class="signature">',
    )
DRAFT_CONCLUSION_MARKERS = (
    '\nBest,',
    '\nThanks,',
    '\nRegards,',
)


def validate_generated_newsletter(
    newsletter_date: str,
    template_root: str | Path = 'email_tools/templates',
) -> list[str]:
    newsletter_dir = Path(template_root) / f'{newsletter_date}-newsletter'
    body_path = newsletter_dir / 'body.jinja2'
    draft_path = newsletter_dir / 'draft.md'
    subject_path = newsletter_dir / 'subject.jinja2'

    errors: list[str] = []
    for path in (subject_path, body_path, draft_path):
        if not path.exists():
            errors.append(f'Missing required file: {path}')

    if errors:
        return errors

    body = body_path.read_text()
    draft = draft_path.read_text()

    body_release_index = _find_first_index(body, BODY_RELEASE_MARKERS)
    if body_release_index == -1:
        errors.append('body.jinja2 is missing a Release Notes/Recent Updates section.')
    else:
        body_conclusion_index = _find_first_index(body, BODY_CONCLUSION_MARKERS)
        if body_conclusion_index != -1 and body_release_index > body_conclusion_index:
            errors.append('body.jinja2 places Release Notes after the conclusion/sign-off.')

    draft_release_index = _find_first_index(draft, DRAFT_RELEASE_MARKERS)
    if draft_release_index == -1:
        errors.append('draft.md is missing a Release Notes/Recent Updates section.')
    else:
        draft_conclusion_index = _find_first_index(draft, DRAFT_CONCLUSION_MARKERS)
        if draft_conclusion_index != -1 and draft_release_index > draft_conclusion_index:
            errors.append('draft.md places Release Notes after the conclusion/sign-off.')

    return errors


def _find_first_index(text: str, markers: tuple[str, ...]) -> int:
    indexes = [text.find(marker) for marker in markers if text.find(marker) != -1]
    return min(indexes) if indexes else -1


def main() -> None:
    parser = argparse.ArgumentParser(description='Validate generated newsletter structure')
    parser.add_argument('--newsletter-date', required=True, help='Newsletter date in YYYYMMDD format')
    parser.add_argument(
        '--template-root',
        default='email_tools/templates',
        help='Root directory containing newsletter templates',
    )
    args = parser.parse_args()

    errors = validate_generated_newsletter(args.newsletter_date, args.template_root)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        sys.exit(1)

    print('Generated newsletter passed validation.')


if __name__ == '__main__':
    main()
