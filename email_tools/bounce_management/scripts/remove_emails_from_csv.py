#!/usr/bin/env python3
"""
Permanently delete email addresses GLOBALLY from your Resend account using a CSV file.

This script reads a CSV file containing email addresses (e.g., bounced emails exported
by export_bounced_emails.py) and permanently removes them from your ENTIRE Resend account,
not just from a specific audience. This is the recommended approach for hard bounces.

⚠️  WARNING: This action is IRREVERSIBLE. Deleted contacts cannot be recovered.
             Contacts will be removed from ALL audiences and deleted entirely.
             Always run in dry-run mode first to preview what will be deleted.

Usage:
  1. Preview deletion (dry-run): python remove_emails_from_csv.py --csv bounced.csv
  2. Actually delete: python remove_emails_from_csv.py --csv bounced.csv --no-dry-run
"""
import os
import csv
import argparse
import requests
import time
from typing import List, Dict, Tuple

def remove_contact_globally(
    email: str
) -> Tuple[bool, str]:
    """
    Permanently delete a contact from your entire Resend account.
    
    This removes the contact from ALL audiences and deletes them entirely.
    This is the recommended approach for permanently bounced emails.
    
    Args:
        email: Email address to remove
    
    Returns:
        Tuple of (success: bool, reason: str)
    """
    api_key = os.environ.get("RESEND_API_KEY")
    if not api_key:
        raise ValueError("RESEND_API_KEY environment variable is required")
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    try:
        # Delete contact globally by email (removes from all audiences)
        delete_response = requests.delete(
            f"https://api.resend.com/contacts/{email}",
            headers=headers
        )
        
        if delete_response.status_code in [200, 204]:
            print(f"  ✓ Deleted globally: {email}")
            return True, "Success"
        elif delete_response.status_code == 404:
            print(f"  ℹ Contact not found: {email}")
            return False, "Contact not found (404)"
        else:
            reason = f"HTTP {delete_response.status_code}: {delete_response.text}"
            print(f"  ✗ Failed to delete {email}: {reason}")
            return False, reason
            
    except Exception as e:
        reason = f"Exception: {str(e)}"
        print(f"  ✗ Error deleting {email}: {str(e)}")
        return False, reason

def read_emails_from_csv(csv_file: str, email_column: str = "email") -> List[str]:
    """
    Read email addresses from a CSV file.
    
    Args:
        csv_file: Path to CSV file
        email_column: Name of the column containing email addresses
    
    Returns:
        List of unique email addresses
    """
    emails = set()
    
    try:
        with open(csv_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            
            # Check if email column exists
            if reader.fieldnames and email_column not in reader.fieldnames:
                print(f"Error: Column '{email_column}' not found in CSV")
                print(f"Available columns: {', '.join(reader.fieldnames)}")
                return []
            
            for row in reader:
                email = row.get(email_column, "").strip()
                if email and "@" in email:  # Basic email validation
                    emails.add(email.lower())  # Normalize to lowercase
                    
    except FileNotFoundError:
        print(f"Error: CSV file not found: {csv_file}")
        return []
    except Exception as e:
        print(f"Error reading CSV file: {str(e)}")
        return []
    
    return sorted(list(emails))

def write_failed_emails_to_csv(failed_emails: List[Dict[str, str]], output_file: str = "not_removed.csv") -> None:
    """
    Write failed email removals to a CSV file.
    
    Args:
        failed_emails: List of dictionaries with 'email' and 'reason' keys
        output_file: Path to output CSV file (default: not_removed.csv)
    """
    if not failed_emails:
        return
    
    try:
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['email', 'reason'])
            writer.writeheader()
            writer.writerows(failed_emails)
        
        print(f"\n📄 Failed emails written to: {output_file}")
    except Exception as e:
        print(f"\n✗ Error writing failed emails to CSV: {str(e)}")

def remove_emails_globally(
    csv_file: str,
    dry_run: bool = True,
    email_column: str = "email"
) -> Dict:
    """
    Permanently delete email addresses from your entire Resend account based on a CSV file.
    
    This removes contacts from ALL audiences and deletes them entirely.
    Recommended for permanently bounced emails.
    
    Args:
        csv_file: Path to CSV file containing emails to remove
        dry_run: If True, only show what would be removed without actually removing
        email_column: Name of the CSV column containing email addresses
    
    Returns:
        Dictionary with statistics about the operation
    """
    # Read emails from CSV
    print(f"Reading emails from: {csv_file}\n")
    emails_to_remove = read_emails_from_csv(csv_file, email_column)
    
    if not emails_to_remove:
        print("\n✗ No valid email addresses found in CSV!")
        return {"total": 0, "removed": 0, "failed": 0}
    
    print(f"\n{'='*70}")
    print(f"Found {len(emails_to_remove)} unique email addresses in CSV")
    print(f"{'='*70}\n")
    
    if dry_run:
        print("DRY RUN MODE - No emails will be deleted\n")
        print("⚠️  These contacts will be PERMANENTLY DELETED from your entire Resend account:")
        print("   (removed from ALL audiences and deleted globally)\n")
        for i, email in enumerate(emails_to_remove, 1):
            print(f"  {i}. {email}")
        print(f"\n💡 To actually delete these emails, run again with --no-dry-run")
        print(f"   This will remove them from ALL audiences and delete them permanently.")
        return {"total": len(emails_to_remove), "removed": 0, "failed": 0}
    
    # Actually remove the emails
    print(f"Permanently deleting {len(emails_to_remove)} contacts from your Resend account...\n")
    print(f"⚠️  Contacts will be removed from ALL audiences and deleted globally.\n")
    removed = 0
    failed = 0
    failed_emails = []
    start_time = time.time()
    
    for i, email_addr in enumerate(emails_to_remove, 1):
        # Calculate progress and ETA
        progress_pct = (i / len(emails_to_remove)) * 100
        elapsed = time.time() - start_time
        if i > 1:
            avg_time_per_email = elapsed / (i - 1)
            remaining_emails = len(emails_to_remove) - i
            eta_seconds = remaining_emails * avg_time_per_email
            eta_minutes = eta_seconds / 60
            print(f"[{i}/{len(emails_to_remove)} - {progress_pct:.1f}% - ETA: {eta_minutes:.1f}m]", end=" ")
        else:
            print(f"[{i}/{len(emails_to_remove)} - {progress_pct:.1f}%]", end=" ")
        
        success, reason = remove_contact_globally(email_addr)
        if success:
            removed += 1
        else:
            failed += 1
            failed_emails.append({
                'email': email_addr,
                'reason': reason
            })
        
        # Rate limiting (1 request per second to be safe)
        time.sleep(1.0)
    
    print(f"\n{'='*70}")
    print(f"Summary:")
    print(f"  Total in CSV: {len(emails_to_remove)}")
    print(f"  Successfully deleted: {removed}")
    print(f"  Failed to delete: {failed}")
    print(f"{'='*70}\n")
    
    # Write failed emails to CSV if any
    if failed_emails:
        write_failed_emails_to_csv(failed_emails)
    
    return {
        "total": len(emails_to_remove),
        "removed": removed,
        "failed": failed
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description='Permanently delete email addresses GLOBALLY from your Resend account using a CSV file',
        epilog='Example: python remove_emails_from_csv.py --csv bounced_emails.csv --no-dry-run',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        '--csv',
        required=True,
        help='Path to CSV file containing email addresses to delete'
    )
    parser.add_argument(
        '--email-column',
        default='email',
        help='Name of the CSV column containing email addresses (default: "email")'
    )
    parser.add_argument(
        '--no-dry-run',
        action='store_true',
        help='Actually delete the emails globally (default is dry-run mode)'
    )
    
    args = parser.parse_args()
    
    # Warn user about what will happen
    if args.no_dry_run:
        print("\n" + "="*70)
        print("⚠️  CRITICAL WARNING: GLOBAL DELETION")
        print("="*70)
        print("This will PERMANENTLY DELETE contacts from your ENTIRE Resend account!")
        print("")
        print("What will happen:")
        print("  • Contacts will be removed from ALL audiences")
        print("  • Contacts will be deleted entirely from your Resend account")
        print("  • This action is IRREVERSIBLE")
        print("")
        print(f"CSV file: {args.csv}")
        print("")
        print("💡 Best practice: These should be permanently bounced emails only")
        print("="*70)
        response = input("\nType 'YES' in ALL CAPS to continue: ")
        if response != "YES":
            print("Operation cancelled.")
            exit(0)
        print()
    
    result = remove_emails_globally(
        csv_file=args.csv,
        dry_run=not args.no_dry_run,
        email_column=args.email_column
    )
    
    if result["total"] == 0:
        exit(0)
    elif result["failed"] > 0:
        exit(1)
    else:
        exit(0)
