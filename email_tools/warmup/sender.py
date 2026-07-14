from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import requests
from jinja2 import Environment, FileSystemLoader


class EmailSender:
    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        from_email: str,
        reply_to: str,
        list_unsubscribe_url: str | None = None,
        tags: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError


class ResendEmailSender(EmailSender):
    api_base_url = "https://api.resend.com"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("RESEND_API_KEY")
        if not self.api_key:
            raise ValueError("RESEND_API_KEY environment variable is required")

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        from_email: str,
        reply_to: str,
        list_unsubscribe_url: str | None = None,
        tags: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "from": from_email,
            "to": [to_email],
            "subject": subject,
            "html": html_body,
            "reply_to": [reply_to],
            "tags": tags or [],
        }
        if list_unsubscribe_url:
            # RFC 2369 / RFC 8058: add one-click unsubscribe headers so that
            # Gmail and Apple Mail surface an unsubscribe button automatically.
            payload["headers"] = {
                "List-Unsubscribe": f"<{list_unsubscribe_url}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            }
        response = requests.post(
            f"{self.api_base_url}/emails",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=30,
        )
        response.raise_for_status()
        return response.json()


@dataclass(frozen=True)
class RenderedTemplate:
    subject: str
    html_body: str


def render_template(template_dir: str, context: dict[str, Any]) -> RenderedTemplate:
    env = Environment(loader=FileSystemLoader(template_dir), autoescape=True)
    subject_template = env.get_template("subject.jinja2")
    body_template = env.get_template("body.jinja2")
    return RenderedTemplate(
        subject=subject_template.render(**context).strip(),
        html_body=body_template.render(**context),
    )
