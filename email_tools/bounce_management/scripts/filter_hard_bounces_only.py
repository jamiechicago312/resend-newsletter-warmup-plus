#!/usr/bin/env python3
"""
Filter CSV to keep ONLY permanent (hard) bounces.

This script filters the Resend export to keep only emails with bounce_type = "Permanent"
and excludes soft bounces (Transient) and undetermined bounces.

Usage:
    python filter_hard_bounces_only.py --input all_bounces.csv --output hard_bounces_only.csv
"""
import csv
import argparse
from typing import Tuple


def filter_hard_bounces(
    input_file: str,
    output_file: str
) -> Tuple[int, int, int, int]:
    """
    Filter CSV to keep only permanent (hard) bounces.
    
    Args:
        input_file: Path to CSV from Resend export
        output_file: Path to output CSV with only hard bounces
    
    Returns:
        Tuple of (total, hard_bounces, soft_bounces, undetermined)
    """
    hard_bounces = []
    soft_bounces = []
    undetermined = []
    total = 0
    
    print(f"\n🔍 Filtering for HARD BOUNCES ONLY...")
    print(f"   Input: {input_file}\n")
    
    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            
            # Find the bounce type column (could be named differently)
            bounce_type_col = None
            bounce_subtype_col = None
            email_col = None
            subject_col = None
            
            for col in reader.fieldnames:
                col_lower = col.lower()
                if 'type' in col_lower and 'sub' not in col_lower:
                    bounce_type_col = col
                if 'subtype' in col_lower or 'sub_type' in col_lower:
                    bounce_subtype_col = col
                if col_lower in ['email', 'to']:
                    email_col = col
                if col_lower == 'subject':
                    subject_col = col
            
            if not bounce_type_col:
                print("⚠️  Warning: No 'type' or 'bounce_type' column found in CSV")
                print(f"   Available columns: {', '.join(reader.fieldnames)}")
                print(f"\n❌ Cannot determine bounce type - treating ALL as potential hard bounces")
                print(f"   This is RISKY. Please check your CSV format.\n")
                return 0, 0, 0, 0
            
            print(f"   Using column '{bounce_type_col}' for bounce type")
            if bounce_subtype_col:
                print(f"   Using column '{bounce_subtype_col}' for bounce subtype")
            print()
            
            # Filter rows
            for row in reader:
                total += 1
                bounce_type = row.get(bounce_type_col, "").strip()
                bounce_subtype = row.get(bounce_subtype_col, "").strip() if bounce_subtype_col else ""
                email = row.get(email_col, "") if email_col else ""
                subject = row.get(subject_col, "")[:50] if subject_col else ""
                
                # Categorize by bounce type
                if bounce_type.lower() == "permanent":
                    hard_bounces.append(row)
                    print(f"   ✓ HARD: {email[:40]:<40} | {subject}")
                elif bounce_type.lower() == "transient":
                    soft_bounces.append(row)
                    print(f"   ⚠ SOFT: {email[:40]:<40} | {subject} ({bounce_subtype})")
                else:
                    undetermined.append(row)
                    print(f"   ? UNK:  {email[:40]:<40} | {subject} (type={bounce_type})")
            
            # Write only hard bounces to output
            if hard_bounces:
                with open(output_file, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=reader.fieldnames)
                    writer.writeheader()
                    writer.writerows(hard_bounces)
        
        print(f"\n{'─' * 70}")
        print(f"📊 BOUNCE TYPE BREAKDOWN:")
        print(f"   Total bounces:           {total}")
        print(f"   ✓ Permanent (hard):      {len(hard_bounces)} → SAFE TO DELETE")
        print(f"   ⚠ Transient (soft):      {len(soft_bounces)} → DON'T DELETE (temporary)")
        print(f"   ? Undetermined:          {len(undetermined)} → REVIEW MANUALLY")
        print(f"{'─' * 70}\n")
        
        if len(hard_bounces) > 0:
            print(f"✅ Saved {len(hard_bounces)} HARD bounces to: {output_file}")
            print(f"\n⚠️  RECOMMENDATION:")
            print(f"   • Only delete HARD bounces (saved in {output_file})")
            print(f"   • Keep SOFT bounces - they might work later")
            print(f"   • Review UNDETERMINED manually before deleting\n")
        else:
            print(f"✅ No permanent hard bounces found!")
            print(f"   All bounces are soft/temporary - don't delete them.\n")
        
        return total, len(hard_bounces), len(soft_bounces), len(undetermined)
        
    except FileNotFoundError:
        print(f"❌ Error: File not found: {input_file}")
        return 0, 0, 0, 0
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return 0, 0, 0, 0


def main():
    parser = argparse.ArgumentParser(
        description="Filter CSV to keep ONLY permanent (hard) bounces - SAFE to delete",
        epilog="Example: python filter_hard_bounces_only.py --input all_bounces.csv --output hard_bounces.csv"
    )
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Input CSV from Resend export"
    )
    parser.add_argument(
        "--output", "-o",
        required=True,
        help="Output CSV with ONLY hard bounces"
    )
    
    args = parser.parse_args()
    
    print("\n" + "=" * 70)
    print("FILTER HARD BOUNCES ONLY (SAFE TO DELETE)")
    print("=" * 70)
    
    total, hard, soft, unk = filter_hard_bounces(
        input_file=args.input,
        output_file=args.output
    )
    
    if hard > 0:
        print("📋 Next steps:")
        print(f"   1. Review: {args.output}")
        print(f"   2. Filter for newsletters:")
        print(f"      python filter_newsletter_bounces.py --input {args.output} --output newsletter_hard_bounces.csv")
        print(f"   3. Delete permanently:")
        print(f"      python remove_emails_from_csv.py --csv newsletter_hard_bounces.csv --no-dry-run\n")
    
    exit(0 if hard > 0 else 1)


if __name__ == "__main__":
    main()
