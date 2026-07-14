#!/usr/bin/env python3
"""Extract newsletter issue data and format it for the agent."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from request_parser import format_for_agent, load_and_validate_issue_request  # noqa: E402


def read_issue_body() -> str:
    if len(sys.argv) >= 2:
        return sys.argv[1]

    issue_body = os.environ.get("ISSUE_BODY")
    if issue_body:
        return issue_body

    if not sys.stdin.isatty():
        return sys.stdin.read()

    print("Usage: extract_issue_data.py <issue_body>", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    issue_body = read_issue_body()

    try:
        fields, errors = load_and_validate_issue_request(issue_body)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    if errors:
        print("Missing or invalid fields:", file=sys.stderr)
        for field in errors:
            print(f"  - {field}", file=sys.stderr)
        sys.exit(1)

    output = {
        "newsletter_date": fields["newsletter_date"],
        "agent_prompt": format_for_agent(fields),
        "fields": fields,
    }
    print(json.dumps(output))


if __name__ == "__main__":
    main()
