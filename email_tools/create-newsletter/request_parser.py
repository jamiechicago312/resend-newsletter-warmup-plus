#!/usr/bin/env python3
"""Utilities for parsing and validating newsletter issue requests."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import yaml


YAML_BLOCK_PATTERN = re.compile(
    r"```(?:yaml|yml)?\s*\n(.*?)\n```",
    re.IGNORECASE | re.DOTALL,
)


def extract_manifest_text(issue_body: str) -> str:
    """Extract the newsletter manifest from a fenced YAML block or the full body."""
    body = issue_body.strip()
    if not body:
        raise ValueError("Issue body is empty.")

    matches = YAML_BLOCK_PATTERN.findall(issue_body)
    for match in matches:
        manifest = match.strip()
        if manifest:
            return manifest

    return body


def parse_issue_request(issue_body: str) -> dict[str, Any]:
    """Parse the YAML manifest from the issue body."""
    manifest_text = extract_manifest_text(issue_body)

    try:
        data = yaml.safe_load(manifest_text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML manifest: {exc}") from exc

    if data is None:
        raise ValueError("Newsletter request manifest is empty.")
    if not isinstance(data, dict):
        raise ValueError("Newsletter request manifest must be a YAML mapping/object.")

    return data


def validate_request(data: dict[str, Any]) -> list[str]:
    """Validate the parsed newsletter request."""
    errors: list[str] = []

    newsletter_date = str(data.get("newsletter_date", "")).strip()
    if not newsletter_date:
        errors.append("newsletter_date")
    elif not re.fullmatch(r"\d{8}", newsletter_date):
        errors.append("newsletter_date (must be YYYYMMDD)")

    from_email = str(data.get("from_email", "")).strip()
    if not from_email:
        errors.append("from_email")

    posts = data.get("posts")
    if not isinstance(posts, list) or not posts:
        errors.append("posts (must be a non-empty list of {url, image} entries)")
    else:
        for index, post in enumerate(posts, start=1):
            prefix = f"posts[{index}]"
            if not isinstance(post, dict):
                errors.append(f"{prefix} (must be an object with url and image)")
                continue

            url = str(post.get("url", "")).strip()
            image = str(post.get("image", "")).strip()

            if not url:
                errors.append(f"{prefix}.url")
            elif not _is_http_url(url):
                errors.append(f"{prefix}.url (must be a valid http/https URL)")

            if not image:
                errors.append(f"{prefix}.image")

    for field in ("introduction", "conclusion"):
        value = data.get(field)
        if value is not None and not isinstance(value, str):
            errors.append(f"{field} (must be a string)")

    other_content = data.get("other_content")
    if other_content is not None and not isinstance(other_content, (str, list, dict)):
        errors.append("other_content (must be a string, object, or list)")
    elif isinstance(other_content, list):
        for index, item in enumerate(other_content, start=1):
            prefix = f"other_content[{index}]"
            if isinstance(item, str):
                continue
            if not isinstance(item, dict):
                errors.append(f"{prefix} (must be a string or object)")
                continue
            content = str(item.get("content", "")).strip()
            if not content:
                errors.append(f"{prefix}.content")

    return errors


def normalize_request(data: dict[str, Any]) -> dict[str, Any]:
    """Normalize the request so downstream steps can consume consistent shapes."""
    normalized_posts = []
    for post in data.get("posts", []):
        if not isinstance(post, dict):
            continue

        normalized_post = {
            "url": str(post.get("url", "")).strip(),
            "image": str(post.get("image", "")).strip(),
        }
        for optional_field in ("title_hint", "summary_hint"):
            value = post.get(optional_field)
            if value is not None:
                cleaned = str(value).strip()
                if cleaned:
                    normalized_post[optional_field] = cleaned
        normalized_posts.append(normalized_post)

    return {
        "newsletter_date": str(data.get("newsletter_date", "")).strip(),
        "from_email": str(data.get("from_email", "")).strip(),
        "posts": normalized_posts,
        "introduction": _clean_optional_text(data.get("introduction")),
        "conclusion": _clean_optional_text(data.get("conclusion")),
        "other_content": _normalize_other_content(data.get("other_content")),
    }


def format_for_agent(data: dict[str, Any]) -> str:
    """Format a validated request into a prompt fragment for the agent."""
    prompt = ["# Newsletter Information", ""]
    prompt.append(f"**Newsletter Date**: {data['newsletter_date']}")
    prompt.append("")
    prompt.append(f"**From Email Name**: {data['from_email']}")
    prompt.append("")
    prompt.append("## Blog Posts to Feature")

    for index, post in enumerate(data["posts"], start=1):
        prompt.append(f"{index}. URL: {post['url']}")
        prompt.append(f"   Image: {post['image']}")
        if post.get("title_hint"):
            prompt.append(f"   Title Hint: {post['title_hint']}")
        if post.get("summary_hint"):
            prompt.append(f"   Summary Hint: {post['summary_hint']}")

    prompt.append("")

    if data["introduction"]:
        prompt.append("## Introduction Content")
        prompt.append(data["introduction"])
        prompt.append("")

    if data["conclusion"]:
        prompt.append("## Conclusion Content")
        prompt.append(data["conclusion"])
        prompt.append("")

    if data["other_content"]:
        prompt.append("## Other Special Content")
        for index, item in enumerate(data["other_content"], start=1):
            if item["placement"]:
                prompt.append(f"{index}. Placement: {item['placement']}")
                prompt.append(f"   Content: {item['content']}")
            else:
                prompt.append(f"{index}. {item['content']}")
        prompt.append("")

    prompt.append("---")
    prompt.append("")
    prompt.append(
        "Please create the newsletter files according to the instructions in newsletter_prompt.md"
    )

    return "\n".join(prompt)


def load_and_validate_issue_request(issue_body: str) -> tuple[dict[str, Any], list[str]]:
    """Parse, validate, and normalize a newsletter request."""
    parsed = parse_issue_request(issue_body)
    errors = validate_request(parsed)
    if errors:
        return parsed, errors
    return normalize_request(parsed), []


def _clean_optional_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _normalize_other_content(value: Any) -> list[dict[str, str]]:
    if value is None:
        return []

    raw_items = value if isinstance(value, list) else [value]
    normalized_items: list[dict[str, str]] = []

    for item in raw_items:
        if isinstance(item, dict):
            content = str(item.get("content", "")).strip()
            placement = str(item.get("placement", "")).strip()
        else:
            content = str(item).strip()
            placement = ""

        if content:
            normalized_items.append({"placement": placement, "content": content})

    return normalized_items


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
