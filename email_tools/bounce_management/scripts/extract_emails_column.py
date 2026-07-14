#!/usr/bin/env python3
"""
Extract emails from column 1 of any CSV/spreadsheet.

Takes any CSV where emails are in the first column and creates a clean
CSV with just the emails for deletion.

Usage:
    python extract_emails_column.py --input my_filtered_list.csv --output emails_to_delete.csv
"""
import csv
import argparse
import re


def is_valid_email(email: str) -> bool:
    """Basic email validation."""
    if not email or not isinstance(email, str):
        return False
    # Basic regex for email validation
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email.strip()))


def extract_emails_from_column1(input_file: str, output_file: str) -> int:
    """
    Extract emails from first column of CSV.
    
    Args:
        input_file: Path to input CSV (emails in column 1)
        output_file: Path to output CSV (clean format for deletion)
    
    Returns:
        Number of valid emails extracted
    """
    emails = set()  # Use set to avoid duplicates
    skipped = []
    
    print(f"\n📧 Extracting emails from column 1...")
    print(f"   Input: {input_file}\n")
    
    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            
            # Skip header if it doesn't look like an email
            first_row = next(reader, None)
            if first_row:
                first_cell = first_row[0].strip() if first_row else ""
                if not is_valid_email(first_cell):
                    print(f"   Skipping header row: '{first_cell}'\n")
                else:
                    # It's an email, include it
                    if first_cell:
                        emails.add(first_cell.lower())
                        print(f"   ✓ {first_cell}")
            
            # Process remaining rows
            for row_num, row in enumerate(reader, start=2):
                if not row:  # Skip empty rows
                    continue
                
                email = row[0].strip() if row else ""
                
                if is_valid_email(email):
                    email_lower = email.lower()
                    if email_lower not in emails:
                        emails.add(email_lower)
                        print(f"   ✓ {email}")
                    else:
                        print(f"   ⊘ Duplicate: {email}")
                else:
                    if email:  # Only show non-empty invalid entries
                        skipped.append((row_num, email))
                        print(f"   ✗ Invalid (row {row_num}): {email}")
        
        # Write clean CSV with just emails
        if emails:
            with open(output_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=['email'])
                writer.writeheader()
                for email in sorted(emails):
                    writer.writerow({'email': email})
            
            print(f"\n{'─' * 70}")
            print(f"✅ Extraction complete!")
            print(f"   Valid emails:     {len(emails)}")
            print(f"   Skipped (invalid): {len(skipped)}")
            print(f"   Output file:      {output_file}")
            print(f"{'─' * 70}\n")
            
            if skipped:
                print(f"⚠️  Skipped {len(skipped)} invalid entries:")
                for row_num, invalid_entry in skipped[:10]:  # Show first 10
                    print(f"   Row {row_num}: {invalid_entry}")
                if len(skipped) > 10:
                    print(f"   ... and {len(skipped) - 10} more")
                print()
            
            print("📋 Next step:")
            print(f"   Delete these {len(emails)} emails permanently:")
            print(f"   python remove_emails_from_csv.py --csv {output_file} --no-dry-run\n")
            
            return len(emails)
        else:
            print(f"\n❌ No valid emails found in column 1!")
            print(f"   Check that your CSV has emails in the first column.\n")
            return 0
        
    except FileNotFoundError:
        print(f"❌ Error: File not found: {input_file}")
        return 0
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 0


def main():
    parser = argparse.ArgumentParser(
        description="Extract emails from column 1 of any CSV for deletion",
        epilog="Example: python extract_emails_column.py --input my_list.csv --output emails_to_delete.csv"
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Input CSV with emails in first column"
    )
    parser.add_argument(
        "--output", "-o",
        required=True,
        help="Output CSV (clean format for deletion)"
    )
    
    args = parser.parse_args()
    
    print("\n" + "=" * 70)
    print("EXTRACT EMAILS FROM COLUMN 1")
    print("=" * 70)
    
    count = extract_emails_from_column1(
        input_file=args.input,
        output_file=args.output
    )
    
    if count > 0:
        print(f"⚠️  REMINDER: Deletion is PERMANENT and removes contacts from your ENTIRE Resend account!")
        print(f"   Review {args.output} before running the deletion command.\n")
    
    exit(0 if count > 0 else 1)


if __name__ == "__main__":
    main()
