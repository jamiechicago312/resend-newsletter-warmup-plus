#!/usr/bin/env python3
"""Deduplicate a CSV so there's only one row per email address.

- Keeps the FIRST occurrence of each email (case-insensitive).
- By default overwrites the input CSV in-place.

Examples:
  python dedupe_emails_csv.py --csv csv/newsletter_hard_bounces.csv
  python dedupe_emails_csv.py --csv input.csv --output deduped.csv
  python dedupe_emails_csv.py --csv input.csv --email-column email
"""

from __future__ import annotations

import argparse
import csv
import os
import tempfile
from typing import Iterable, List, Optional


def detect_email_column(fieldnames: Optional[Iterable[str]]) -> str:
    if not fieldnames:
        return "email"

    lowered = {c.lower(): c for c in fieldnames}
    if "email" in lowered:
        return lowered["email"]
    if "to" in lowered:
        return lowered["to"]

    return next(iter(fieldnames))


def dedupe_csv_in_place(csv_path: str, output_path: Optional[str], email_column: Optional[str]) -> dict:
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("CSV appears to have no header row")

        resolved_email_col = email_column or detect_email_column(reader.fieldnames)
        if resolved_email_col not in reader.fieldnames:
            raise ValueError(
                f"Email column '{resolved_email_col}' not found. Available columns: {', '.join(reader.fieldnames)}"
            )

        seen = set()
        kept_rows: List[dict] = []
        total = 0

        for row in reader:
            total += 1
            raw = (row.get(resolved_email_col) or "").strip()
            key = raw.lower()
            if not key:
                continue
            if key in seen:
                continue
            seen.add(key)
            kept_rows.append(row)

    final_output_path = output_path or csv_path

    out_dir = os.path.dirname(os.path.abspath(final_output_path)) or "."
    os.makedirs(out_dir, exist_ok=True)

    fd, tmp_path = tempfile.mkstemp(prefix="deduped_", suffix=".csv", dir=out_dir)
    os.close(fd)

    try:
        with open(tmp_path, "w", encoding="utf-8", newline="") as out_f:
            writer = csv.DictWriter(out_f, fieldnames=reader.fieldnames)
            writer.writeheader()
            writer.writerows(kept_rows)

        os.replace(tmp_path, final_output_path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise

    return {
        "input": csv_path,
        "output": final_output_path,
        "total_rows": total,
        "unique_emails": len(kept_rows),
        "email_column": resolved_email_col,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove duplicate email addresses from a CSV")
    parser.add_argument("--csv", required=True, help="Path to CSV file")
    parser.add_argument(
        "--output",
        help="Optional output CSV. If omitted, overwrites input CSV.",
    )
    parser.add_argument(
        "--email-column",
        help="Column name containing email addresses (default: auto-detect).",
    )

    args = parser.parse_args()

    result = dedupe_csv_in_place(args.csv, args.output, args.email_column)

    print("\n" + "=" * 70)
    print("DEDUPLICATE EMAILS IN CSV")
    print("=" * 70)
    print(f"Input:        {result['input']}")
    print(f"Output:       {result['output']}")
    print(f"Email column: {result['email_column']}")
    print(f"Rows read:    {result['total_rows']}")
    print(f"Rows kept:    {result['unique_emails']} (unique emails)")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    main()
