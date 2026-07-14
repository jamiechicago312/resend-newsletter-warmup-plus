"""Broadcast service for 4-week warmup campaign using Resend Broadcasts API.

This module handles:
- Scheduling broadcasts for next 12pm ET
- Creating 2-day broadcast campaigns
- Sending to Resend audience IDs
- Tracking sends and events in database
- Auto-discovery of latest newsletter template
"""
from __future__ import annotations

import os
import re
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None


EASTERN = ZoneInfo("America/New_York")
NEWSLETTER_DIR_PATTERN = re.compile(r"^(?P<stamp>\d{8})-newsletter$")
REQUIRED_TEMPLATE_FILES = ("subject.jinja2", "body.jinja2")
DEFAULT_TEMPLATE_ROOT = "email_tools/templates"
CONTACT_REPLY_TO = "hello@acme.example"


def discover_latest_newsletter(template_root: str | Path | None = None) -> str:
    """Discover the latest newsletter template directory.
    
    Scans the template root for directories matching YYYYMMDD-newsletter pattern
    and returns the path to the most recent one (by date in filename).
    
    Args:
        template_root: Root directory to scan. Defaults to email_tools/templates.
    
    Returns:
        Absolute path to the latest newsletter template directory.
    
    Raises:
        ValueError: If no valid newsletter templates are found.
    """
    if template_root is None:
        # Default to email_tools/templates relative to this file's location
        base_path = Path(__file__).parent.parent
        root = base_path / "templates"
    else:
        root = Path(template_root)
        if not root.is_absolute():
            base_path = Path(__file__).parent.parent
            root = base_path / template_root
    
    if not root.exists():
        raise ValueError(f"Template root does not exist: {root}")
    if not root.is_dir():
        raise ValueError(f"Template root is not a directory: {root}")
    
    discovered: list[tuple[str, str, Path]] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        match = NEWSLETTER_DIR_PATTERN.match(child.name)
        if not match:
            continue
        # Check for required template files
        if not all((child / filename).is_file() for filename in REQUIRED_TEMPLATE_FILES):
            continue
        discovered.append((match.group("stamp"), child.name, child.resolve()))
    
    if not discovered:
        raise ValueError(f"No valid newsletter templates found under {root}")
    
    # Sort by date stamp (YYYYMMDD) and return the latest
    discovered.sort(key=lambda x: x[0], reverse=True)
    latest_stamp, latest_name, latest_path = discovered[0]
    return str(latest_path)


def calculate_next_noon_et(from_time: datetime | None = None) -> datetime:
    """Calculate next 12pm ET from given time (or now).
    
    Rules:
    - If before 12pm ET today -> return 12pm ET today
    - If after 12pm ET today -> return 12pm ET tomorrow
    
    Returns timezone-aware datetime in UTC.
    """
    if from_time is None:
        from_time = datetime.now(EASTERN)
    elif from_time.tzinfo is None:
        # Assume UTC if no timezone
        from_time = from_time.replace(tzinfo=ZoneInfo("UTC")).astimezone(EASTERN)
    else:
        from_time = from_time.astimezone(EASTERN)
    
    # Get today at 12pm ET
    noon_today = from_time.replace(hour=12, minute=0, second=0, microsecond=0)
    
    if from_time < noon_today:
        # Before noon, send today
        return noon_today.astimezone(ZoneInfo("UTC"))
    else:
        # After noon, send tomorrow
        noon_tomorrow = noon_today + timedelta(days=1)
        return noon_tomorrow.astimezone(ZoneInfo("UTC"))


class BroadcastService:
    """Service for managing broadcast campaigns."""
    
    def __init__(self, database_url: str, resend_api_key: str | None = None):
        self.database_url = database_url
        self.resend_api_key = resend_api_key or os.environ.get("RESEND_API_KEY")
        if not self.resend_api_key:
            raise ValueError("RESEND_API_KEY is required")
    
    def get_connection(self):
        """Get database connection."""
        if psycopg is None:
            raise ImportError("psycopg is required for broadcast service")
        return psycopg.connect(self.database_url, row_factory=dict_row)
    
    def create_campaign(
        self,
        week_number: int,
        template_dir: str,
        trigger_time: datetime | None = None,
        test_mode: bool = False,
    ) -> dict[str, Any]:
        """Create a 2-day broadcast campaign.
        
        Args:
            week_number: Week number (1-4, or 0 for test)
            template_dir: Path to newsletter template directory
            trigger_time: When the campaign was triggered (defaults to now)
            test_mode: If True, use TEST_DAY1_ID and TEST_DAY2_ID env vars
        
        Returns:
            Campaign data including campaign_id and scheduled times
        """
        # Test mode: week 0 or test_mode flag
        if test_mode or week_number == 0:
            day1_audience_id = os.environ.get("TEST_DAY1_ID")
            day2_audience_id = os.environ.get("TEST_DAY2_ID")
            week_label = "test"
            
            if not day1_audience_id or not day2_audience_id:
                raise ValueError(
                    "Missing test audience IDs. Set TEST_DAY1_ID and TEST_DAY2_ID"
                )
        else:
            if week_number not in [1, 2, 3, 4]:
                raise ValueError(f"Invalid week_number: {week_number}. Must be 0 (test) or 1-4")
            
            # Get audience IDs from env vars
            day1_audience_id = os.environ.get(f"WEEK{week_number}_DAY1_ID")
            day2_audience_id = os.environ.get(f"WEEK{week_number}_DAY2_ID")
            week_label = f"week{week_number}"
            
            if not day1_audience_id or not day2_audience_id:
                raise ValueError(
                    f"Missing audience IDs for week {week_number}. "
                    f"Set WEEK{week_number}_DAY1_ID and WEEK{week_number}_DAY2_ID"
                )
        
        # Calculate schedule times
        day1_time = calculate_next_noon_et(trigger_time)
        day2_time = day1_time + timedelta(days=1)
        
        campaign_id = f"warmup-{week_label}-{day1_time.strftime('%Y%m%d')}"
        
        # Check if campaign already exists with active sends
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*) as active_count
                    FROM broadcast_sends
                    WHERE campaign_id = %s
                      AND status IN ('pending', 'sending', 'sent')
                    """,
                    (campaign_id,),
                )
                result = cur.fetchone()
                
                if result and result["active_count"] > 0:
                    raise ValueError(
                        f"Campaign {campaign_id} already exists with {result['active_count']} active send(s). "
                        f"Cannot create duplicate campaign. Cancel the existing campaign first."
                    )
        
        # Store in database - will update if exists (cancelled campaign) or insert if new
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                # Delete any old cancelled/failed sends for this campaign before recreating
                cur.execute(
                    "DELETE FROM broadcast_sends WHERE campaign_id = %s",
                    (campaign_id,),
                )
                
                cur.execute(
                    """
                    INSERT INTO broadcast_campaigns (
                        campaign_id, week_number, status,
                        scheduled_day1_at, scheduled_day2_at,
                        day1_audience_id, day2_audience_id,
                        template_dir, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
                    ON CONFLICT (campaign_id) DO UPDATE SET
                        week_number = EXCLUDED.week_number,
                        status = EXCLUDED.status,
                        scheduled_day1_at = EXCLUDED.scheduled_day1_at,
                        scheduled_day2_at = EXCLUDED.scheduled_day2_at,
                        day1_audience_id = EXCLUDED.day1_audience_id,
                        day2_audience_id = EXCLUDED.day2_audience_id,
                        template_dir = EXCLUDED.template_dir,
                        updated_at = NOW()
                    RETURNING *
                    """,
                    (
                        campaign_id,
                        week_number,
                        "scheduled",
                        day1_time,
                        day2_time,
                        day1_audience_id,
                        day2_audience_id,
                        template_dir,
                    ),
                )
                campaign = cur.fetchone()
                conn.commit()
        
        # Create send records for both days
        for day_num, audience_id, scheduled_at in [
            (1, day1_audience_id, day1_time),
            (2, day2_audience_id, day2_time),
        ]:
            send_id = f"{campaign_id}-day{day_num}"
            with self.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO broadcast_sends (
                            send_id, campaign_id, day_number, audience_id,
                            template_dir, status, scheduled_at,
                            created_at, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
                        ON CONFLICT (send_id) DO UPDATE SET
                            status = EXCLUDED.status,
                            updated_at = NOW()
                        """,
                        (
                            send_id,
                            campaign_id,
                            day_num,
                            audience_id,
                            template_dir,
                            "pending",
                            scheduled_at,
                        ),
                    )
                    conn.commit()
        
        return {
            "campaign_id": campaign_id,
            "week_number": week_number,
            "day1_scheduled_at": day1_time.isoformat(),
            "day2_scheduled_at": day2_time.isoformat(),
            "day1_audience_id": day1_audience_id,
            "day2_audience_id": day2_audience_id,
            "template_dir": template_dir,
        }
    
    def send_broadcast(
        self,
        send_id: str,
        subject: str,
        html_body: str,
        from_email: str,
        reply_to: str,
    ) -> dict[str, Any]:
        """Send a broadcast via Resend Broadcasts API.

        Warmup broadcasts always use the shared contact inbox for replies.
        
        Args:
            send_id: Broadcast send ID
            subject: Email subject
            html_body: HTML email body
            from_email: Sender email address
            reply_to: Ignored for warmup broadcasts; replies go to hello@acme.example.
        
        Returns:
            Resend API response with broadcast_id
        """
        # Get send details from database
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM broadcast_sends WHERE send_id = %s",
                    (send_id,),
                )
                send = cur.fetchone()
        
        if not send:
            raise ValueError(f"Send not found: {send_id}")
        
        # Update status to sending
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE broadcast_sends
                    SET status = 'sending', started_at = NOW(), subject = %s, updated_at = NOW()
                    WHERE send_id = %s
                    """,
                    (subject, send_id),
                )
                conn.commit()
        
        reply_to = CONTACT_REPLY_TO

        # Send via Resend Broadcasts API
        # https://resend.com/docs/api-reference/broadcasts/send-broadcast
        payload = {
            "audience_id": send["audience_id"],
            "from": from_email,
            "subject": subject,
            "html": html_body,
            "reply_to": [reply_to],
            "tags": [
                {"name": "campaign_type", "value": "warmup"},
                {"name": "send_id", "value": send_id},
                {"name": "campaign_id", "value": send["campaign_id"]},
            ],
        }
        
        try:
            # Step 1: Create the broadcast
            create_response = requests.post(
                "https://api.resend.com/broadcasts",
                headers={
                    "Authorization": f"Bearer {self.resend_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=30,
            )
            create_response.raise_for_status()
            result = create_response.json()
            broadcast_id = result.get("id")
            
            if not broadcast_id:
                raise ValueError(f"No broadcast ID returned from Resend API: {result}")
            
            # Step 2: Send the broadcast
            send_response = requests.post(
                f"https://api.resend.com/broadcasts/{broadcast_id}/send",
                headers={
                    "Authorization": f"Bearer {self.resend_api_key}",
                    "Content-Type": "application/json",
                },
                timeout=30,
            )
            send_response.raise_for_status()
            
            # Update status to sent
            with self.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE broadcast_sends
                        SET status = 'sent',
                            completed_at = NOW(),
                            resend_broadcast_id = %s,
                            updated_at = NOW()
                        WHERE send_id = %s
                        """,
                        (broadcast_id, send_id),
                    )
                    conn.commit()
            
            return result
        
        except Exception as e:
            # Update status to failed
            with self.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE broadcast_sends
                        SET status = 'failed',
                            error_message = %s,
                            updated_at = NOW()
                        WHERE send_id = %s
                        """,
                        (str(e), send_id),
                    )
                    conn.commit()
            raise
    
    def get_pending_sends(self, now: datetime | None = None) -> list[dict[str, Any]]:
        """Get all pending sends that are due to be sent.
        
        Args:
            now: Current time (defaults to now in UTC)
        
        Returns:
            List of send records ready to be sent
        """
        if now is None:
            now = datetime.now(ZoneInfo("UTC"))
        elif now.tzinfo is None:
            now = now.replace(tzinfo=ZoneInfo("UTC"))
        
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM broadcast_sends
                    WHERE status = 'pending'
                      AND scheduled_at <= %s
                    ORDER BY scheduled_at ASC
                    """,
                    (now,),
                )
                return cur.fetchall()
    
    def record_event(
        self,
        event_type: str,
        recipient_email: str,
        payload: dict[str, Any],
        send_id: str | None = None,
        resend_email_id: str | None = None,
        occurred_at: datetime | None = None,
    ) -> None:
        """Record a broadcast event (bounce, unsubscribe, etc).
        
        Args:
            event_type: Type of event (bounced, complained, unsubscribed, etc)
            recipient_email: Email address that triggered the event
            payload: Full webhook payload
            send_id: Broadcast send ID (if known)
            resend_email_id: Resend email ID
            occurred_at: When the event occurred (defaults to now)
        """
        if occurred_at is None:
            occurred_at = datetime.now(ZoneInfo("UTC"))
        elif occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=ZoneInfo("UTC"))
        
        # Extract bounce type if present
        bounce_type = None
        if event_type == "bounced" and "bounce" in payload.get("data", {}):
            bounce_data = payload["data"]["bounce"]
            if bounce_data.get("bounceType") == "Permanent":
                bounce_type = "hard"
            elif bounce_data.get("bounceType") == "Transient":
                bounce_type = "soft"
        
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO broadcast_events (
                        send_id, event_type, resend_email_id,
                        recipient_email, bounce_type,
                        occurred_at, payload_json, recorded_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                    """,
                    (
                        send_id,
                        event_type,
                        resend_email_id,
                        recipient_email,
                        bounce_type,
                        occurred_at,
                        json.dumps(payload),
                    ),
                )
                conn.commit()
    
    def get_campaign_status(self, campaign_id: str) -> dict[str, Any]:
        """Get status of a broadcast campaign.
        
        Args:
            campaign_id: Campaign ID
        
        Returns:
            Campaign status with send details and event counts
        """
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                # Get campaign
                cur.execute(
                    "SELECT * FROM broadcast_campaigns WHERE campaign_id = %s",
                    (campaign_id,),
                )
                campaign = cur.fetchone()
                
                if not campaign:
                    raise ValueError(f"Campaign not found: {campaign_id}")
                
                # Get sends
                cur.execute(
                    "SELECT * FROM broadcast_sends WHERE campaign_id = %s ORDER BY day_number",
                    (campaign_id,),
                )
                sends = cur.fetchall()
                
                # Get event counts per send
                send_stats = []
                for send in sends:
                    cur.execute(
                        """
                        SELECT event_type, COUNT(*) as count
                        FROM broadcast_events
                        WHERE send_id = %s
                        GROUP BY event_type
                        """,
                        (send["send_id"],),
                    )
                    events = {row["event_type"]: row["count"] for row in cur.fetchall()}
                    
                    send_stats.append({
                        "send_id": send["send_id"],
                        "day_number": send["day_number"],
                        "status": send["status"],
                        "scheduled_at": send["scheduled_at"].isoformat() if send["scheduled_at"] else None,
                        "completed_at": send["completed_at"].isoformat() if send["completed_at"] else None,
                        "events": events,
                    })
                
                return {
                    "campaign_id": campaign["campaign_id"],
                    "week_number": campaign["week_number"],
                    "status": campaign["status"],
                    "sends": send_stats,
                }
    
    def list_campaigns(self, limit: int = 20) -> list[dict[str, Any]]:
        """List all broadcast campaigns with their send status.
        
        Args:
            limit: Maximum number of campaigns to return (default 20)
        
        Returns:
            List of campaigns with basic status info, most recent first
        """
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT 
                        bc.campaign_id,
                        bc.week_number,
                        bc.status,
                        bc.scheduled_day1_at,
                        bc.scheduled_day2_at,
                        bc.template_dir,
                        bc.created_at,
                        (SELECT status FROM broadcast_sends 
                         WHERE campaign_id = bc.campaign_id AND day_number = 1) as day1_status,
                        (SELECT status FROM broadcast_sends 
                         WHERE campaign_id = bc.campaign_id AND day_number = 2) as day2_status
                    FROM broadcast_campaigns bc
                    ORDER BY bc.created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                rows = cur.fetchall()
                
                return [
                    {
                        "campaign_id": row["campaign_id"],
                        "week_number": row["week_number"],
                        "status": row["status"],
                        "day1_scheduled_at": row["scheduled_day1_at"].isoformat() if row["scheduled_day1_at"] else None,
                        "day2_scheduled_at": row["scheduled_day2_at"].isoformat() if row["scheduled_day2_at"] else None,
                        "day1_status": row["day1_status"],
                        "day2_status": row["day2_status"],
                        "template_dir": row["template_dir"],
                        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
                    }
                    for row in rows
                ]
    
    def cancel_campaign(self, campaign_id: str) -> dict[str, Any]:
        """Cancel a broadcast campaign and all its pending sends.
        
        Args:
            campaign_id: Campaign ID to cancel
        
        Returns:
            Summary of what was cancelled
        """
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                # Check campaign exists
                cur.execute(
                    "SELECT campaign_id, status FROM broadcast_campaigns WHERE campaign_id = %s",
                    (campaign_id,),
                )
                campaign = cur.fetchone()
                
                if not campaign:
                    raise ValueError(f"Campaign not found: {campaign_id}")
                
                # Cancel pending sends
                cur.execute(
                    """
                    UPDATE broadcast_sends 
                    SET status = 'cancelled'
                    WHERE campaign_id = %s AND status = 'pending'
                    RETURNING send_id
                    """,
                    (campaign_id,),
                )
                cancelled_sends = [row["send_id"] for row in cur.fetchall()]
                
                # Update campaign status
                cur.execute(
                    """
                    UPDATE broadcast_campaigns 
                    SET status = 'cancelled'
                    WHERE campaign_id = %s
                    """,
                    (campaign_id,),
                )
                
                conn.commit()
                
                return {
                    "campaign_id": campaign_id,
                    "cancelled_sends": cancelled_sends,
                    "message": f"Cancelled campaign and {len(cancelled_sends)} pending send(s)"
                }
    
    def cancel_all_pending(self) -> dict[str, Any]:
        """Cancel all pending sends across all campaigns.
        
        Returns:
            Summary of what was cancelled
        """
        with self.get_connection() as conn:
            with conn.cursor() as cur:
                # Get all pending sends
                cur.execute(
                    """
                    SELECT send_id, campaign_id FROM broadcast_sends 
                    WHERE status = 'pending'
                    """
                )
                pending = cur.fetchall()
                
                if not pending:
                    return {
                        "cancelled_campaigns": [],
                        "cancelled_sends": [],
                        "message": "No pending sends to cancel"
                    }
                
                # Cancel all pending sends
                cur.execute(
                    """
                    UPDATE broadcast_sends 
                    SET status = 'cancelled'
                    WHERE status = 'pending'
                    RETURNING send_id
                    """,
                )
                cancelled_sends = [row["send_id"] for row in cur.fetchall()]
                
                # Get affected campaign IDs
                campaign_ids = list(set(row["campaign_id"] for row in pending))
                
                # Update affected campaigns to cancelled
                cur.execute(
                    """
                    UPDATE broadcast_campaigns 
                    SET status = 'cancelled'
                    WHERE campaign_id = ANY(%s)
                    AND NOT EXISTS (
                        SELECT 1 FROM broadcast_sends 
                        WHERE campaign_id = broadcast_campaigns.campaign_id 
                        AND status NOT IN ('cancelled', 'completed')
                    )
                    RETURNING campaign_id
                    """,
                    (campaign_ids,),
                )
                cancelled_campaigns = [row["campaign_id"] for row in cur.fetchall()]
                
                conn.commit()
                
                return {
                    "cancelled_campaigns": cancelled_campaigns,
                    "cancelled_sends": cancelled_sends,
                    "message": f"Cancelled {len(cancelled_sends)} send(s) across {len(cancelled_campaigns)} campaign(s)"
                }
