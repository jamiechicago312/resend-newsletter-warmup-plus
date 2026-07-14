#!/usr/bin/env python3
"""
Compare two CSV files and remove emails from the second CSV that appear in the first.

This is useful for cleaning up CSVs - e.g., if you have a list of newsletter bounces
and verify bounces, you can remove the verify bounces from the newsletter list.

Usage:
    python compare_and_remove.py --first first.csv --second second.csv --output cleaned.csv
"""
import csv
import argparse
from typing import Set, Tuple


def compare_and_remove(
    first_file: str,
    second_file: str,
    output_file: str
) -> Tuple[int, int, int]:
    """
    Remove emails from second CSV that exist in first CSV.
    
    Args:
        first_file: Path to first CSV (emails to remove)
        second_file: Path to second CSV (emails to clean)
        output_file: Path to output CSV with removed duplicates
    
    Returns:
        Tuple of (emails_to_remove, remaining_emails, original_count)
    """
    emails_to_remove: Set[str] = set()
    original_count = 0
    
    print(f"\n📧 Loading emails to remove...")
    print(f"   First file: {first_file}")
    
    try:
        # Load emails from first CSV
        with open(first_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            
            # Find email column
            email_col = None
            for col in reader.fieldnames:
                if col.lower() == 'email':
                    email_col = col
                    break
            
            if not email_col:
                # Try to find any column that might contain email
                if reader.fieldnames:
                    email_col = reader.fieldnames[0]
                else:
                    print("❌ Error: First CSV has no columns")
                    return 0, 0, 0
            
            for row in reader:
                email = row.get(email_col, "").strip().lower()
                if email:
                    emails_to_remove.add(email)
        
        print(f"   Loaded {len(emails_to_remove)} emails to remove\n")
        
        # Now process second CSV
        print(f"📧 Processing second file...")
        print(f"   Second file: {second_file}")
        
        kept_emails = []
        
        with open(second_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            
            # Find email column
            email_col = None
            original_fieldnames = reader.fieldnames
            for col in reader.fieldnames:
                if col.lower() == 'email':
                    email_col = col
                    break
            
            if not email_col:
                # Try to find any column that might contain email
                if reader.fieldnames:
                    email_col = reader.fieldnames[0]
                else:
                    print("❌ Error: Second CSV has no columns")
                    return 0, 0, 0
            
            for row in reader:
                original_count += 1
                email = row.get(email_col, "").strip().lower()
                
                if email not in emails_to_remove:
                    kept_emails.append(row)
        
        # Write output CSV
        if kept_emails:
            with open(output_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['email'])
                for row in kept_emails:
                    writer.writerow([row.get(email_col, '')])
            
            removed_count = original_count - len(kept_emails)
            
            print(f"\n{'─' * 70}")
            print(f"✅ Comparison complete!")
            print(f"   Original emails:     {original_count}")
            print(f"   Emails to remove:    {removed_count}")
            print(f"   Remaining emails:    {len(kept_emails)}")
            print(f"   Output file:         {output_file}")
            print(f"{'─' * 70}\n")
        else:
            print(f"\n✅ All emails were removed!")
            print(f"   Original: {original_count}")
            print(f"   Removed: {original_count}")
            print(f"   Remaining: 0\n")
        
        return len(emails_to_remove), len(kept_emails), original_count
        
    except FileNotFoundError as e:
        print(f"❌ Error: File not found: {e.filename}")
        return 0, 0, 0
    except Exception as e:
        print(f"❌ Error: {e}")
        return 0, 0, 0


def main():
    parser = argparse.ArgumentParser(
        description="Compare two CSV files and remove emails from second that exist in first",
        epilog="Example: python compare_and_remove.py --first verify_bounces.csv --second newsletter_bounces.csv --output cleaned.csv"
    )
    parser.add_argument(
        "--first", "-f",
        required=True,
        help="First CSV file containing emails to remove"
    )
    parser.add_argument(
        "--second", "-s",
        required=True,
        help="Second CSV file to clean (emails will be removed if they exist in first)"
    )
    parser.add_argument(
        "--output", "-o",
        required=True,
        help="Output CSV file with duplicates removed"
    )
    
    args = parser.parse_args()
    
    print("\n" + "=" * 70)
    print("COMPARE AND REMOVE EMAILS")
    print("=" * 70)
    
    removed, remaining, original = compare_and_remove(
        first_file=args.first,
        second_file=args.second,
        output_file=args.output
    )
    
    exit(0 if remaining > 0 else 1)


if __name__ == "__main__":
    main()
