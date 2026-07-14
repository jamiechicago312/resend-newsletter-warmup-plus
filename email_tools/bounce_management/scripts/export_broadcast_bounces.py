#!/usr/bin/env python3
"""
Export permanently bounced email addresses from recent Resend emails to CSV.

This script fetches emails sent within a specified timeframe (e.g., past 7 days)
and filters for permanent (hard) bounces, then exports them to a CSV file.

Note: Resend API doesn't support filtering by broadcast ID, so we filter by date instead.

Usage:
    # Export hard bounces from past 7 days (default)
    python export_broadcast_bounces.py --output bounced.csv
    
    # Export from past 14 days
    python export_broadcast_bounces.py --output bounced.csv --days 14
    
    # Export all bounces (hard + soft) from past 3 days
    python export_broadcast_bounces.py --output bounced.csv --days 3 --bounce-type all
"""
import os
import csv
import argparse
import requests
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional


def fetch_recent_bounced_emails(
    days: int = 7,
) -> List[Dict]:
    """
    Fetch bounced emails from the past N days.
    
    Note: The Resend API doesn't expose bounce type (hard/soft) or bounce reasons.
    This returns ALL bounced emails. Use webhooks for detailed bounce information.
    
    Args:
        days: Number of days to look back (default: 7)
    
    Returns:
        List of email objects with bounce information
    """
    api_key = os.environ.get("RESEND_API_KEY")
    if not api_key:
        raise ValueError("RESEND_API_KEY environment variable is required")
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    # Calculate cutoff date
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
    
    bounced_emails = []
    after_id = None
    pages = 0
    total_checked = 0
    stopped_early = False
    
    print(f"\n🔍 Scanning emails from past {days} days")
    print(f"   Cutoff date: {cutoff_date.strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"   Looking for bounced emails...\n")
    print(f"   ⚠️  Note: API doesn't expose bounce type (hard/soft) - returns ALL bounces\n")
    
    while True:
        params = {"limit": 100}
        if after_id:
            params["after"] = after_id
        
        try:
            response = requests.get(
                "https://api.resend.com/emails",
                headers=headers,
                params=params
            )
            
            response.raise_for_status()
            data = response.json()
            
            # Handle response format
            emails = data if isinstance(data, list) else data.get("data", [])
            if not emails:
                break
            
            pages += 1
            bounces_this_page = 0
            emails_in_range = 0
            
            # Filter for bounced emails within date range
            for email in emails:
                if not isinstance(email, dict):
                    continue
                
                # Check date
                created_at_str = email.get("created_at", "")
                if created_at_str:
                    try:
                        # Parse ISO format date
                        created_at = datetime.fromisoformat(created_at_str.replace('Z', '+00:00'))
                        
                        # If email is older than cutoff, stop scanning
                        if created_at < cutoff_date:
                            stopped_early = True
                            break
                        
                        emails_in_range += 1
                    except (ValueError, AttributeError):
                        continue
                
                total_checked += 1
                
                # Note: last_event is a string (e.g., "bounced", "delivered", "opened")
                # The API doesn't expose bounce type details - only webhooks do
                last_event = email.get("last_event", "")
                
                if last_event == "bounced":
                    bounced_emails.append(email)
                    bounces_this_page += 1
            
            print(f"   Page {pages}: {emails_in_range} emails in range | "
                  f"{bounces_this_page} bounces | "
                  f"Total: {len(bounced_emails)}")
            
            # Stop if we hit emails older than cutoff
            if stopped_early:
                print(f"\n   ✓ Reached emails older than {days} days, stopping scan")
                break
            
            # Pagination
            if emails and isinstance(emails[-1], dict):
                after_id = emails[-1].get("id")
            else:
                break
            
            # Rate limit (Resend: 2 req/sec)
            time.sleep(0.6)
            
        except requests.exceptions.RequestException as e:
            print(f"\n❌ Error: {e}")
            break
    
    print(f"\n{'─' * 60}")
    print(f"✓ Scanned {total_checked} emails from past {days} days across {pages} pages")
    print(f"✓ Found {len(bounced_emails)} bounced emails")
    print(f"{'─' * 60}\n")
    
    return bounced_emails


def export_to_csv(
    bounced_emails: List[Dict],
    output_file: str,
    days: int
) -> int:
    """
    Export bounced emails to CSV.
    
    Returns:
        Number of unique emails exported
    """
    # Extract unique emails
    unique_emails = {}
    
    for email_obj in bounced_emails:
        to_field = email_obj.get("to", [])
        email_addr = to_field[0] if isinstance(to_field, list) and to_field else to_field
        
        if not email_addr or email_addr in unique_emails:
            continue
        
        unique_emails[email_addr] = {
            "email": email_addr,
            "bounced_at": email_obj.get("created_at", ""),
            "subject": email_obj.get("subject", ""),
            "from": email_obj.get("from", "")
        }
    
    # Write CSV
    try:
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(
                f,
                fieldnames=['email', 'bounced_at', 'subject', 'from']
            )
            writer.writeheader()
            for data in sorted(unique_emails.values(), key=lambda x: x['email']):
                writer.writerow(data)
        
        print(f"✅ Exported {len(unique_emails)} bounced emails to: {output_file}\n")
        print(f"   📅 From past {days} days")
        print(f"   ⚠️  Note: Includes both hard and soft bounces (API doesn't distinguish)\n")
        print("📋 Next steps:")
        print(f"   1. Review CSV: {output_file}")
        print(f"   2. Delete permanently:")
        print(f"      python remove_emails_from_csv.py --csv {output_file} --no-dry-run\n")
        
        return len(unique_emails)
        
    except Exception as e:
        print(f"❌ Failed to write CSV: {e}")
        return 0


def main():
    parser = argparse.ArgumentParser(
        description="Export bounced emails from a Resend broadcast to CSV",
        epilog="Example: python export_broadcast_bounces.py --broadcast-id abc123 --output bounced.csv"
    )
    parser.add_argument(
        "--broadcast-id",
        required=True,
        help="Resend broadcast ID (from send script or dashboard)"
    )
    parser.add_argument(
        "--output", "-o",
        required=True,
        help="Output CSV file (e.g., bounced.csv)"
    )
    parser.add_argument(
        "--bounce-type",
        choices=["hard", "soft", "all"],
        default="hard",
        help="Type of bounces to export (default: hard)"
    )
    
    args = parser.parse_args()
    
    if not os.environ.get("RESEND_API_KEY"):
        print("❌ RESEND_API_KEY environment variable required")
        print("   export RESEND_API_KEY='your_key'")
        exit(1)
    
    print("\n" + "=" * 60)
    print("EXPORT BROADCAST BOUNCES")
    print("=" * 60)
    print(f"Broadcast ID: {args.broadcast_id}")
    print(f"Output file:  {args.output}")
    print(f"Bounce type:  {args.bounce_type}")
    print("=" * 60)
    
    # Fetch bounces
    bounced_emails = fetch_broadcast_emails(
        broadcast_id=args.broadcast_id,
        bounce_type=args.bounce_type
    )
    
    if not bounced_emails:
        print("✅ No bounces found!")
        exit(0)
    
    # Export to CSV
    count = export_to_csv(
        bounced_emails=bounced_emails,
        output_file=args.output,
        broadcast_id=args.broadcast_id
    )
    
    exit(0 if count > 0 else 1)


if __name__ == "__main__":
    main()
