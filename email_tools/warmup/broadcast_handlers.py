"""Vercel serverless handler functions for broadcast workflow.

Handlers
--------
schedule_broadcast  POST  /api/broadcast/schedule  (GitHub Actions trigger)
send_broadcast      POST  /api/broadcast/send      (Vercel Cron)
broadcast_status    GET   /api/broadcast/status    (Status check)
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

from .broadcast_service import CONTACT_REPLY_TO, BroadcastService, discover_latest_newsletter
from .sender import render_template


def _build_response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload, sort_keys=True, default=str),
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


def _check_auth(headers: dict[str, str]) -> bool:
    """Check if request is authorized via CRON_SECRET."""
    cron_secret = os.environ.get("CRON_SECRET")
    if not cron_secret:
        return False
    
    auth_header = headers.get("authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        return token == cron_secret
    return False


# ---------------------------------------------------------------------------
# Handler: Schedule broadcast campaign
# ---------------------------------------------------------------------------

def schedule_broadcast_handler(request: dict[str, Any]) -> dict[str, Any]:
    """Schedule a 2-day broadcast campaign.
    
    POST /api/broadcast/schedule
    
    Body:
    {
        "week_number": 1,
        "template_dir": "email_tools/templates/20260403-newsletter",  // optional, auto-discovers latest if omitted
        "test_mode": false  // optional, or use week_number=0
    }
    
    Returns:
    {
        "campaign_id": "warmup-week1-20260403",
        "week_number": 1,
        "day1_scheduled_at": "2026-04-03T16:00:00Z",
        "day2_scheduled_at": "2026-04-04T16:00:00Z",
        "day1_audience_id": "aud_xxx",
        "day2_audience_id": "aud_yyy",
        "template_dir": "/path/to/20260403-newsletter",
        "auto_discovered": true  // indicates if template was auto-discovered
    }
    """
    # Check auth
    if not _check_auth(request["headers"]):
        return _build_response(401, {"error": "Unauthorized"})
    
    # Parse body
    try:
        if isinstance(request["body"], bytes):
            body = json.loads(request["body"].decode("utf-8"))
        else:
            body = json.loads(request["body"])
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _build_response(400, {"error": "Invalid JSON body"})
    
    week_number = body.get("week_number")
    template_dir = body.get("template_dir")
    test_mode = body.get("test_mode", False)
    auto_discovered = False
    
    if week_number is None:
        return _build_response(400, {
            "error": "Missing required field: week_number"
        })
    
    # Auto-discover latest newsletter if template_dir not provided
    if not template_dir:
        try:
            template_dir = discover_latest_newsletter()
            auto_discovered = True
        except ValueError as e:
            return _build_response(500, {
                "error": f"Failed to auto-discover newsletter template: {e}"
            })
    
    # Get database URL
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        return _build_response(500, {"error": "DATABASE_URL not configured"})
    
    # Create campaign
    try:
        service = BroadcastService(database_url)
        campaign = service.create_campaign(
            week_number=week_number,
            template_dir=template_dir,
            test_mode=test_mode,
        )
        # Add auto_discovered flag to response
        campaign["auto_discovered"] = auto_discovered
        return _build_response(200, campaign)
    except Exception as e:
        return _build_response(500, {"error": str(e)})


def schedule_broadcast_app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """WSGI wrapper for schedule_broadcast_handler."""
    request = _wsgi_request(environ)
    response = schedule_broadcast_handler(request)
    return _to_wsgi_response(start_response, response)


# ---------------------------------------------------------------------------
# Handler: Send pending broadcasts
# ---------------------------------------------------------------------------

def send_broadcast_handler(request: dict[str, Any]) -> dict[str, Any]:
    """Send all pending broadcasts that are due.
    
    POST /api/broadcast/send
    
    Called by Vercel cron every 10 minutes to check for pending sends.
    """
    # Check auth
    if not _check_auth(request["headers"]):
        return _build_response(401, {"error": "Unauthorized"})
    
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        return _build_response(500, {"error": "DATABASE_URL not configured"})
    
    from_email = os.environ.get("BROADCAST_FROM_EMAIL", "Acme Company <news@news.acme.example>")
    reply_to = CONTACT_REPLY_TO
    
    try:
        service = BroadcastService(database_url)
        pending_sends = service.get_pending_sends()
        
        if not pending_sends:
            return _build_response(200, {
                "status": "no_pending_sends",
                "message": "No broadcasts due to be sent"
            })
        
        results = []
        for send in pending_sends:
            try:
                # Render template
                template_path = Path(send["template_dir"])
                if not template_path.is_absolute():
                    # Resolve relative to email_tools directory
                    base_path = Path(__file__).parent.parent
                    template_path = base_path / send["template_dir"]
                
                rendered = render_template(str(template_path), {})
                
                # Send broadcast
                result = service.send_broadcast(
                    send_id=send["send_id"],
                    subject=rendered.subject,
                    html_body=rendered.html_body,
                    from_email=from_email,
                    reply_to=reply_to,
                )
                
                results.append({
                    "send_id": send["send_id"],
                    "status": "sent",
                    "broadcast_id": result.get("id"),
                })
            
            except Exception as e:
                results.append({
                    "send_id": send["send_id"],
                    "status": "failed",
                    "error": str(e),
                })
        
        return _build_response(200, {
            "status": "completed",
            "sent_count": len([r for r in results if r["status"] == "sent"]),
            "failed_count": len([r for r in results if r["status"] == "failed"]),
            "results": results,
        })
    
    except Exception as e:
        return _build_response(500, {"error": str(e)})


def send_broadcast_app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """WSGI wrapper for send_broadcast_handler."""
    request = _wsgi_request(environ)
    response = send_broadcast_handler(request)
    return _to_wsgi_response(start_response, response)


# ---------------------------------------------------------------------------
# Handler: Get campaign status
# ---------------------------------------------------------------------------

def broadcast_status_handler(request: dict[str, Any]) -> dict[str, Any]:
    """Get status of broadcast campaigns.
    
    GET /api/broadcast/status
        - Returns all campaigns (most recent first)
    
    GET /api/broadcast/status?campaign_id=warmup-week1-20260403
        - Returns specific campaign details
    """
    # Check auth
    if not _check_auth(request["headers"]):
        return _build_response(401, {"error": "Unauthorized"})
    
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        return _build_response(500, {"error": "DATABASE_URL not configured"})
    
    campaign_id = request["query"].get("campaign_id")
    
    try:
        service = BroadcastService(database_url)
        
        # If no campaign_id, list all campaigns
        if not campaign_id:
            campaigns = service.list_campaigns()
            return _build_response(200, {"campaigns": campaigns})
        
        # Otherwise get specific campaign
        status = service.get_campaign_status(campaign_id)
        return _build_response(200, status)
    except ValueError as e:
        return _build_response(404, {"error": str(e)})
    except Exception as e:
        return _build_response(500, {"error": str(e)})


def broadcast_status_app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """WSGI wrapper for broadcast_status_handler."""
    request = _wsgi_request(environ)
    response = broadcast_status_handler(request)
    return _to_wsgi_response(start_response, response)


# ---------------------------------------------------------------------------
# Handler: Cancel campaigns
# ---------------------------------------------------------------------------

def broadcast_cancel_handler(request: dict[str, Any]) -> dict[str, Any]:
    """Cancel broadcast campaigns.
    
    POST /api/broadcast/cancel
        - With body {"campaign_id": "xxx"} - cancels specific campaign
        - With body {"all": true} - cancels all pending sends
    """
    # Check auth
    if not _check_auth(request["headers"]):
        return _build_response(401, {"error": "Unauthorized"})
    
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        return _build_response(500, {"error": "DATABASE_URL not configured"})
    
    # Parse body
    try:
        if isinstance(request["body"], bytes):
            body = json.loads(request["body"].decode("utf-8"))
        else:
            body = json.loads(request["body"]) if request["body"] else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _build_response(400, {"error": "Invalid JSON body"})
    
    campaign_id = body.get("campaign_id")
    cancel_all = body.get("all", False)
    
    if not campaign_id and not cancel_all:
        return _build_response(400, {"error": "Must provide 'campaign_id' or 'all': true"})
    
    try:
        service = BroadcastService(database_url)
        
        if cancel_all:
            result = service.cancel_all_pending()
        else:
            result = service.cancel_campaign(campaign_id)
        
        return _build_response(200, result)
    except ValueError as e:
        return _build_response(404, {"error": str(e)})
    except Exception as e:
        return _build_response(500, {"error": str(e)})


def broadcast_cancel_app(environ: dict[str, Any], start_response: Callable[..., Any]) -> list[bytes]:
    """WSGI wrapper for broadcast_cancel_handler."""
    request = _wsgi_request(environ)
    response = broadcast_cancel_handler(request)
    return _to_wsgi_response(start_response, response)
