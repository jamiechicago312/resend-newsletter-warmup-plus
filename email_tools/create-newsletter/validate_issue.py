#!/usr/bin/env python3
"""Validate that a newsletter issue contains a usable YAML manifest."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from request_parser import load_and_validate_issue_request  # noqa: E402


def read_issue_body() -> str:
    if len(sys.argv) >= 2:
        return sys.argv[1]

    issue_body = os.environ.get("ISSUE_BODY")
    if issue_body:
        return issue_body

    if not sys.stdin.isatty():
        return sys.stdin.read()

    print("Usage: validate_issue.py <issue_body>", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    issue_body = read_issue_body()

    try:
        _, errors = load_and_validate_issue_request(issue_body)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)

    if errors:
        print("Missing or invalid fields:", file=sys.stderr)
        for field in errors:
            print(f"  - {field}", file=sys.stderr)
        sys.exit(1)

    print("Issue template is valid")


if __name__ == "__main__":
    main()
