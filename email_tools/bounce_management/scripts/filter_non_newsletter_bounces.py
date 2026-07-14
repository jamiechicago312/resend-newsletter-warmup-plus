#!/usr/bin/env python3
"""
Filter bounced emails CSV to keep only welcome and verify bounces (transactional emails).

This is the opposite of filter_newsletter_bounces.py - it keeps only
transactional email bounces (verify, welcome) and excludes newsletters.

Usage:
    python filter_non_newsletter_bounces.py --input all_bounces.csv --output non_newsletter_bounces.csv
"""
import csv
import argparse
from typing import List, Tuple


def filter_non_newsletter_bounces(
    input_file: str,
    output_file: str,
    include_keywords: List[str] = None
) -> Tuple[int, int, int]:
    """
    Filter CSV to keep only verify/welcome bounces (exclude newsletter emails).
    
    Args:
        input_file: Path to input CSV from Resend export
        output_file: Path to output CSV with filtered results
        include_keywords: List of keywords to keep from subject (case-insensitive)
    
    Returns:
        Tuple of (total, kept, excluded)
    """
    if include_keywords is None:
        include_keywords = ["verify", "welcome"]
    
    # Convert to lowercase for case-insensitive matching
    include_keywords = [kw.lower() for kw in include_keywords]
    
    kept_emails = []
    excluded_emails = []
    total = 0
    seen_emails = set()  # Track unique emails to remove duplicates
    
    print(f"\n📧 Filtering bounced emails...")
    print(f"   Input: {input_file}")
    print(f"   Keeping subjects with: {', '.join(include_keywords)}\n")
    
    try:
        # Read input CSV
        with open(input_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            
            # Check if required columns exist
            if reader.fieldnames and 'subject' not in [col.lower() for col in reader.fieldnames]:
                print("❌ Error: CSV doesn't have a 'subject' column")
                print(f"   Available columns: {', '.join(reader.fieldnames)}")
                return 0, 0, 0
            
            # Find the actual column name (could be 'subject', 'Subject', etc.)
            subject_col = None
            email_col = None
            for col in reader.fieldnames:
                if col.lower() == 'subject':
                    subject_col = col
                if col.lower() == 'email' or col.lower() == 'to':
                    email_col = col
            
            if not subject_col:
                print("❌ Error: No 'subject' column found")
                return 0, 0, 0
            
            if not email_col:
                print("❌ Error: No 'email' or 'to' column found")
                return 0, 0, 0
            
            # Filter rows
            for row in reader:
                total += 1
                subject = row.get(subject_col, "").lower()
                email = row.get(email_col, "")
                
                # Check if subject contains any of the keywords to keep (verify, welcome)
                should_keep = any(kw in subject for kw in include_keywords)
                
                if should_keep:
                    # Only add if not already seen (remove duplicates)
                    if email not in seen_emails:
                        seen_emails.add(email)
                        kept_emails.append(row)
                else:
                    excluded_emails.append(row)
                    print(f"   ✗ Excluding: {email[:40]:<40} | {row.get(subject_col, '')[:50]}")
        
        # Write filtered results to output CSV with 'email' column
        if kept_emails:
            with open(output_file, 'w', newline='', encoding='utf-8') as f:
                # Write CSV with 'email' as the column name
                writer = csv.writer(f)
                writer.writerow(['email'])
                for row in kept_emails:
                    writer.writerow([row.get(email_col, '')])
            
            print(f"\n{'─' * 70}")
            print(f"✅ Filtering complete!")
            print(f"   Total bounces:       {total}")
            print(f"   Excluded (newsletters): {len(excluded_emails)}")
            print(f"   Kept (verify/welcome): {len(kept_emails)} (unique: {len(seen_emails)})")
            print(f"   Output file:         {output_file}")
            print(f"{'─' * 70}\n")
            
            if len(kept_emails) > 0:
                print("📋 Next step:")
                print(f"   Delete these {len(seen_emails)} unique verify/welcome bounces:")
                print(f"   python remove_emails_from_csv.py --csv {output_file} --no-dry-run\n")
        else:
            print(f"\n✅ No verify/welcome bounces found after filtering!")
            print(f"   All {total} bounces were newsletters.\n")
        
        return total, len(kept_emails), len(excluded_emails)
        
    except FileNotFoundError:
        print(f"❌ Error: File not found: {input_file}")
        return 0, 0, 0
    except Exception as e:
        print(f"❌ Error: {e}")
        return 0, 0, 0


def main():
    parser = argparse.ArgumentParser(
        description="Filter bounced emails CSV to keep only verify/welcome bounces",
        epilog="Example: python filter_non_newsletter_bounces.py --input all_bounces.csv --output non_newsletter_bounces.csv"
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Input CSV file from Resend export"
    )
    parser.add_argument(
        "--output", "-o",
        required=True,
        help="Output CSV file for filtered verify/welcome bounces"
    )
    parser.add_argument(
        "--include",
        help="Comma-separated keywords to keep (default: verify,welcome)",
        default="verify,welcome"
    )
    
    args = parser.parse_args()
    
    # Parse include keywords
    include_keywords = [kw.strip() for kw in args.include.split(",") if kw.strip()]
    
    print("\n" + "=" * 70)
    print("FILTER VERIFY/WELCOME BOUNCES")
    print("=" * 70)
    
    total, kept, excluded = filter_non_newsletter_bounces(
        input_file=args.input,
        output_file=args.output,
        include_keywords=include_keywords
    )
    
    exit(0 if kept > 0 else 1)


if __name__ == "__main__":
    main()
