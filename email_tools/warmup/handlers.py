"""Vercel serverless handler functions for the warm-up workflow.

All real logic lives here so the thin stubs in api/warmup/ are trivially
deletable when the warm-up campaign is finished.

Handlers
--------
orchestrate   POST/GET  /api/warmup/orchestrate  (Vercel Cron, every 10 min)
status        GET       /api/warmup/status
webhook       POST      /api/warmup/webhook       (Resend events via Svix)
unsubscribe   GET/POST  /api/warmup/unsubscribe   (one-click List-Unsubscribe)
"""
from __future__ import annotations

import json
import os
import urllib.request
from http import HTTPStatus
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qsl

from .config import load_campaign_config
from .service import WarmupService
from .tokens import decode_unsubscribe_token

try:
    from svix.webhooks import Webhook, WebhookVerificationError
except ImportError:  # pragma: no cover
    Webhook = None
    WebhookVerificationError = Exception


# ---------------------------------------------------------------------------
# Shared request helpers
# ---------------------------------------------------------------------------

def _build_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload, sort_keys=True),
    }


def _wsgi_request(environ: dict[str, Any]) -> dict[str, Any]:
    content_length = int(environ.get("CONTENT_LENGTH") or 0)
    body = environ["wsgi.input"].read(content_length) if content_length > 0 else b""
    headers: dict[str, str] = {}
    for key, value in environ.items():
        if key.startswith("HTTP_"):
            header_name = key[5:].replace("_", "-").lower()
            headers[header_name] = str(value)
    if environ.get("CONTENT_TYPE"):
        headers["content-type"] = str(environ["CONTENT_TYPE"])
    if environ.get("CONTENT_LENGTH"):
        headers["content-length"] = str(environ["CONTENT_LENGTH"])
    return {
        "method": environ.get("REQUEST_METHOD", "GET"),
        "headers": headers,
        "query": dict(parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)),
        "body": body,
    }


def _to_wsgi_response(start_response: Callable[..., Any], response: dict[str, Any]) -> list[bytes]:
    status_code = int(response.get("statusCode", 200))
    try:
        reason = HTTPStatus(status_code).phrase
    except ValueError:
        reason = "OK"
    headers = [(str(key), str(value)) for key, value in response.get("headers", {}).items()]
    body = response.get("body", "")
    if isinstance(body, bytes):
        body_bytes = body
    else:
        body_bytes = str(body).encode("utf-8")
    start_response(f"{status_code} {reason}", headers)
    return [body_bytes]


def _as_wsgi_app(route_handler: Callable[[Any], dict[str, Any]]) -> Callable[..., list[bytes]]:
    def app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
        return _to_wsgi_response(start_response, route_handler(_wsgi_request(environ)))

    return app


def _html_response(status_code: int, html: str) -> dict[str, Any]:
    return {"statusCode": status_code, "headers": {"content-type": "text/html"}, "body": html}


def _method(request: Any) -> str:
    return getattr(request, "method", None) or request.get("method", "GET")


def _headers(request: Any) -> dict[str, str]:
    raw = getattr(request, "headers", None) or request.get("headers", {})
    return {str(k).lower(): str(v) for k, v in dict(raw).items()}


def _query(request: Any) -> dict[str, str]:
    params = getattr(request, "args", None)
    if params is not None:
        return {str(k): str(v) for k, v in dict(params).items()}
    return {str(k): str(v) for k, v in request.get("query", {}).items()}


def _body_text(request: Any) -> str:
    fn = getattr(request, "get_data", None)
    if callable(fn):
        return fn(as_text=True)
    raw = request.get("body", "")
    return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)


def _json_body(request: Any) -> dict[str, Any]:
    fn = getattr(request, "get_json", None)
    if callable(fn):
        return fn(silent=True) or {}
    text = _body_text(request)
    return json.loads(text) if text else {}


def _require_bearer(request: Any) -> str | None:
    """Return an error string when auth fails, None when valid.

    Fails closed: rejects all requests when neither CRON_SECRET nor
    WARMUP_API_TOKEN is configured.
    """
    expected = os.environ.get("CRON_SECRET") or os.environ.get("WARMUP_API_TOKEN")
    if not expected:
        return "Server authentication is not configured (set CRON_SECRET or WARMUP_API_TOKEN)"
    if _headers(request).get("authorization", "") == f"Bearer {expected}":
        return None
    return "Unauthorized"


def _parse_now(value: str | None) -> datetime | None:
    if not value:
        return None
    normalised = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalised)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _load_runtime() -> tuple[WarmupService, Any]:
    config_path = os.environ.get(
        "WARMUP_CONFIG_PATH",
        str(Path(__file__).parent / "example_campaign.json"),
    )
    database_url = os.environ.get("DATABASE_URL") or os.environ.get("NEON_DATABASE_URL")
    config = load_campaign_config(Path(config_path))
    service = WarmupService(database_url=database_url)
    return service, config


# ---------------------------------------------------------------------------
# /api/warmup/orchestrate
# ---------------------------------------------------------------------------

def orchestrate(request: Any) -> dict[str, Any]:
    if _method(request) not in {"GET", "POST"}:
        return _build_response(405, {"error": "Method not allowed"})
    err = _require_bearer(request)
    if err:
        return _build_response(401, {"error": err})
    service, config = _load_runtime()
    try:
        params = _query(request)
        result = service.orchestrate(
            config,
            now=_parse_now(params.get("now")),
            max_batch_size=int(params["max_batch_size"]) if params.get("max_batch_size") else None,
            dry_run=params.get("dry_run", "false").lower() == "true",
        )
        return _build_response(200, result)
    finally:
        service.close()


# ---------------------------------------------------------------------------
# /api/warmup/status
# ---------------------------------------------------------------------------

def status(request: Any) -> dict[str, Any]:
    if _method(request) != "GET":
        return _build_response(405, {"error": "Method not allowed"})
    err = _require_bearer(request)
    if err:
        return _build_response(401, {"error": err})
    service, config = _load_runtime()
    try:
        params = _query(request)
        return _build_response(200, service.status_report(config, now=_parse_now(params.get("now"))))
    finally:
        service.close()


# ---------------------------------------------------------------------------
# /api/warmup/webhook
# ---------------------------------------------------------------------------

def _verify_webhook(raw_body: str, headers: dict[str, str]) -> tuple[bool, str | None]:
    """Verify Svix signature.  Fails closed when RESEND_WEBHOOK_SECRET is absent."""
    secret = os.environ.get("RESEND_WEBHOOK_SECRET")
    if not secret:
        return False, "Webhook verification is not configured (set RESEND_WEBHOOK_SECRET)"
    if Webhook is None:
        return False, "svix must be installed to verify webhook signatures"
    try:
        Webhook(secret).verify(
            raw_body,
            {
                "svix-id": headers.get("svix-id", ""),
                "svix-timestamp": headers.get("svix-timestamp", ""),
                "svix-signature": headers.get("svix-signature", ""),
            },
        )
        return True, None
    except WebhookVerificationError:
        return False, "Invalid webhook signature"


def webhook(request: Any) -> dict[str, Any]:
    if _method(request) != "POST":
        return _build_response(405, {"error": "Method not allowed"})
    headers = _headers(request)
    raw_body = _body_text(request)
    valid, err = _verify_webhook(raw_body, headers)
    if not valid:
        return _build_response(400, {"error": err})
    payload = json.loads(raw_body) if raw_body else _json_body(request)
    service, config = _load_runtime()
    try:
        return _build_response(200, service.handle_webhook_event(config, payload))
    finally:
        service.close()


# ---------------------------------------------------------------------------
# /api/warmup/unsubscribe
# ---------------------------------------------------------------------------

def _resend_unsubscribe(email: str) -> None:
    """Best-effort call to mark the contact unsubscribed in the Resend audience."""
    audience_id = os.environ.get("RESEND_AUDIENCE_ID")
    api_key = os.environ.get("RESEND_API_KEY")
    if not audience_id or not api_key:
        return
    try:
        req = urllib.request.Request(
            f"https://api.resend.com/audiences/{audience_id}/contacts/{email}",
            data=json.dumps({"unsubscribed": True}).encode(),
            method="PATCH",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass  # Suppress locally regardless; Resend update is best-effort.


def unsubscribe(request: Any) -> dict[str, Any]:
    method = _method(request)
    if method not in {"GET", "POST"}:
        return _build_response(405, {"error": "Method not allowed"})

    params = _query(request)
    email = decode_unsubscribe_token(params.get("e", ""), params.get("sig", ""))
    if not email:
        return _build_response(400, {"error": "Invalid or expired unsubscribe link"})

    # Suppress in Resend audience (best-effort) and in local DB.
    _resend_unsubscribe(email)
    service, config = _load_runtime()
    try:
        service.database.suppress_recipient(email, "unsubscribed")
    finally:
        service.close()

    if method == "GET":
        return _html_response(
            200,
            f"<html><body style='font-family:sans-serif;padding:2rem'>"
            f"<p>You have been unsubscribed from further emails sent to <strong>{email}</strong>.</p>"
            f"</body></html>",
        )
    # POST path: one-click List-Unsubscribe-Post (RFC 8058)
    return _build_response(200, {"unsubscribed": True, "email": email})


orchestrate_app = _as_wsgi_app(orchestrate)
status_app = _as_wsgi_app(status)
webhook_app = _as_wsgi_app(webhook)
unsubscribe_app = _as_wsgi_app(unsubscribe)

