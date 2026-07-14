"""CLI for managing broadcast warmup campaigns.

Usage:
    python -m email_tools.warmup.broadcast_cli schedule 1 email_tools/templates/20260403-newsletter
    python -m email_tools.warmup.broadcast_cli status warmup-week1-20260403
    python -m email_tools.warmup.broadcast_cli send-pending
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .broadcast_service import CONTACT_REPLY_TO, BroadcastService, calculate_next_noon_et
from .sender import render_template


def format_timestamp(dt: datetime | None) -> str:
    """Format datetime for display."""
    if dt is None:
        return "N/A"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    et = dt.astimezone(ZoneInfo("America/New_York"))
    return et.strftime("%Y-%m-%d %I:%M %p ET")


def cmd_schedule(args: argparse.Namespace) -> None:
    """Schedule a 2-day broadcast campaign."""
    service = BroadcastService(args.database_url)
    
    test_mode = getattr(args, 'test', False)
    
    campaign = service.create_campaign(
        week_number=args.week_number,
        template_dir=args.template_dir,
        test_mode=test_mode,
    )
    
    print("✅ Broadcast campaign scheduled!")
    print()
    print(f"Campaign ID:    {campaign['campaign_id']}")
    print(f"Week Number:    {campaign['week_number']}")
    print(f"Template:       {campaign['template_dir']}")
    print()
    print(f"Day 1 Audience: {campaign['day1_audience_id']}")
    print(f"Day 1 Sends:    {format_timestamp(datetime.fromisoformat(campaign['day1_scheduled_at']))}")
    print()
    print(f"Day 2 Audience: {campaign['day2_audience_id']}")
    print(f"Day 2 Sends:    {format_timestamp(datetime.fromisoformat(campaign['day2_scheduled_at']))}")
    print()
    print("⏰ The Vercel cron job will automatically send at these times.")
    print(f"📊 Check status: python -m email_tools.warmup.broadcast_cli status {campaign['campaign_id']}")


def cmd_status(args: argparse.Namespace) -> None:
    """Get campaign status."""
    service = BroadcastService(args.database_url)
    
    try:
        status = service.get_campaign_status(args.campaign_id)
    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)
    
    print(f"Campaign: {status['campaign_id']}")
    print(f"Week:     {status['week_number']}")
    print(f"Status:   {status['status']}")
    print()
    
    for send in status['sends']:
        day = send['day_number']
        print(f"{'='*60}")
        print(f"Day {day}")
        print(f"{'='*60}")
        print(f"Send ID:    {send['send_id']}")
        print(f"Status:     {send['status']}")
        print(f"Scheduled:  {format_timestamp(datetime.fromisoformat(send['scheduled_at']) if send['scheduled_at'] else None)}")
        print(f"Completed:  {format_timestamp(datetime.fromisoformat(send['completed_at']) if send['completed_at'] else None)}")
        
        if send['events']:
            print()
            print("Events:")
            for event_type, count in send['events'].items():
                print(f"  {event_type:15} {count:>6,}")
        print()


def cmd_send_pending(args: argparse.Namespace) -> None:
    """Send all pending broadcasts."""
    service = BroadcastService(args.database_url)
    
    pending = service.get_pending_sends()
    
    if not pending:
        print("✅ No pending broadcasts to send")
        return
    
    print(f"Found {len(pending)} pending send(s)")
    print()
    
    from_email = os.environ.get("BROADCAST_FROM_EMAIL", "Acme Company <news@news.acme.example>")
    reply_to = CONTACT_REPLY_TO
    
    for send in pending:
        print(f"Sending: {send['send_id']}")
        
        if args.dry_run:
            print("  [DRY RUN] Would send to audience:", send['audience_id'])
            continue
        
        try:
            # Render template
            template_path = Path(send['template_dir'])
            if not template_path.is_absolute():
                base_path = Path(__file__).parent.parent
                template_path = base_path / send['template_dir']
            
            rendered = render_template(str(template_path), {})
            
            # Send broadcast
            result = service.send_broadcast(
                send_id=send['send_id'],
                subject=rendered.subject,
                html_body=rendered.html_body,
                from_email=from_email,
                reply_to=reply_to,
            )
            
            print(f"  ✅ Sent! Broadcast ID: {result.get('id')}")
        
        except Exception as e:
            print(f"  ❌ Failed: {e}")
    
    print()
    print("Done!")


def cmd_list_campaigns(args: argparse.Namespace) -> None:
    """List all campaigns."""
    import psycopg
    from psycopg.rows import dict_row
    
    with psycopg.connect(args.database_url, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 
                    bc.campaign_id,
                    bc.week_number,
                    bc.status,
                    bc.scheduled_day1_at,
                    bc.scheduled_day2_at,
                    COUNT(DISTINCT bs.send_id) as total_sends,
                    COUNT(DISTINCT CASE WHEN bs.status = 'sent' THEN bs.send_id END) as completed_sends
                FROM broadcast_campaigns bc
                LEFT JOIN broadcast_sends bs ON bc.campaign_id = bs.campaign_id
                GROUP BY bc.campaign_id, bc.week_number, bc.status, bc.scheduled_day1_at, bc.scheduled_day2_at
                ORDER BY bc.week_number
            """)
            campaigns = cur.fetchall()
    
    if not campaigns:
        print("No campaigns found")
        return
    
    print(f"{'Week':<6} {'Campaign ID':<35} {'Status':<12} {'Day 1':<20} {'Progress':<10}")
    print("=" * 95)
    
    for campaign in campaigns:
        progress = f"{campaign['completed_sends']}/{campaign['total_sends']}"
        day1 = format_timestamp(campaign['scheduled_day1_at'])
        print(f"{campaign['week_number']:<6} {campaign['campaign_id']:<35} {campaign['status']:<12} {day1:<20} {progress:<10}")


def cmd_events_summary(args: argparse.Namespace) -> None:
    """Show event summary across all campaigns."""
    import psycopg
    from psycopg.rows import dict_row
    
    with psycopg.connect(args.database_url, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 
                    bs.campaign_id,
                    bs.day_number,
                    be.event_type,
                    be.bounce_type,
                    COUNT(*) as count
                FROM broadcast_events be
                LEFT JOIN broadcast_sends bs ON be.send_id = bs.send_id
                GROUP BY bs.campaign_id, bs.day_number, be.event_type, be.bounce_type
                ORDER BY bs.campaign_id, bs.day_number, be.event_type
            """)
            events = cur.fetchall()
    
    if not events:
        print("No events recorded yet")
        return
    
    print(f"{'Campaign':<35} {'Day':<5} {'Event':<15} {'Type':<10} {'Count':<10}")
    print("=" * 85)
    
    for event in events:
        campaign = event['campaign_id'] or "unknown"
        day = str(event['day_number']) if event['day_number'] else "?"
        event_type = event['event_type'] or "unknown"
        bounce_type = event['bounce_type'] or "-"
        count = event['count']
        print(f"{campaign:<35} {day:<5} {event_type:<15} {bounce_type:<10} {count:<10,}")


def cmd_next_noon(args: argparse.Namespace) -> None:
    """Show when next 12pm ET occurs."""
    from_time = None
    if args.from_time:
        from_time = datetime.fromisoformat(args.from_time.replace("Z", "+00:00"))
    
    next_noon = calculate_next_noon_et(from_time)
    
    current = from_time or datetime.now(ZoneInfo("America/New_York"))
    print(f"Current time:  {format_timestamp(current)}")
    print(f"Next 12pm ET:  {format_timestamp(next_noon)}")
    print()
    print(f"UTC:           {next_noon.isoformat()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage broadcast warmup campaigns")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="Database URL (defaults to DATABASE_URL env var)",
    )
    
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # Schedule command
    schedule = subparsers.add_parser("schedule", help="Schedule a 2-day broadcast campaign")
    schedule.add_argument("week_number", type=int, choices=[0, 1, 2, 3, 4], help="Week number (0=test, 1-4=production)")
    schedule.add_argument("template_dir", help="Template directory path")
    schedule.add_argument("--test", action="store_true", help="Use test audiences (TEST_DAY1_ID, TEST_DAY2_ID)")
    schedule.set_defaults(func=cmd_schedule)
    
    # Status command
    status = subparsers.add_parser("status", help="Get campaign status")
    status.add_argument("campaign_id", help="Campaign ID")
    status.set_defaults(func=cmd_status)
    
    # Send pending command
    send = subparsers.add_parser("send-pending", help="Send all pending broadcasts")
    send.add_argument("--dry-run", action="store_true", help="Show what would be sent")
    send.set_defaults(func=cmd_send_pending)
    
    # List campaigns command
    list_cmd = subparsers.add_parser("list", help="List all campaigns")
    list_cmd.set_defaults(func=cmd_list_campaigns)
    
    # Events summary command
    events = subparsers.add_parser("events", help="Show event summary")
    events.set_defaults(func=cmd_events_summary)
    
    # Next noon command
    next_noon = subparsers.add_parser("next-noon", help="Calculate next 12pm ET")
    next_noon.add_argument("--from-time", help="Calculate from this time (ISO-8601)")
    next_noon.set_defaults(func=cmd_next_noon)
    
    args = parser.parse_args()
    
    if not args.database_url:
        print("Error: DATABASE_URL not set", file=sys.stderr)
        sys.exit(1)
    
    args.func(args)


if __name__ == "__main__":
    main()
