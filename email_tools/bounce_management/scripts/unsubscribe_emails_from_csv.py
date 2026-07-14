#!/usr/bin/env python3
"""Unsubscribe email addresses from Resend Broadcasts using a CSV file.

This script is a safer alternative to permanently deleting bounced contacts.
Instead of removing contacts from Resend (which is irreversible and can also
be undone by external sync jobs that re-add "missing" contacts), it marks each
contact as unsubscribed.

In Resend, setting `unsubscribed=true` means the contact will be skipped for
future Broadcast sends.

Usage:
  1. Preview (dry-run):
     python scripts/unsubscribe_emails_from_csv.py --csv bounced.csv --audience-id <AUDIENCE_ID>

  2. Actually unsubscribe:
     python scripts/unsubscribe_emails_from_csv.py --csv bounced.csv --audience-id <AUDIENCE_ID> --no-dry-run

Notes:
  - Requires RESEND_API_KEY in the environment.
  - This script attempts an audience-scoped update first:
      PATCH /audiences/:audience_id/contacts/:email
    If that endpoint is unavailable, it falls back to the global contacts update:
      PATCH /contacts/:email
"""

import argparse
import csv
import os
import time
from typing import Dict, List, Tuple

import requests



class RateLimiter:
    def __init__(self, max_rps: float):
        if max_rps <= 0:
            raise ValueError('max_rps must be > 0')
        self._min_interval = 1.0 / max_rps
        self._last_request_at = 0.0

    def wait(self) -> None:
        now = time.monotonic()
        sleep_for = self._min_interval - (now - self._last_request_at)
        if sleep_for > 0:
            time.sleep(sleep_for)
        self._last_request_at = time.monotonic()


def _get_headers() -> Dict[str, str]:
    api_key = os.environ.get('RESEND_API_KEY')
    if not api_key:
        raise ValueError('RESEND_API_KEY environment variable is required')

    return {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
    }


def _patch_with_rate_limit(
    *,
    url: str,
    headers: Dict[str, str],
    payload: Dict[str, object],
    rate_limiter: RateLimiter,
) -> requests.Response:
    rate_limiter.wait()
    return requests.patch(url, headers=headers, json=payload)


def unsubscribe_contact(
    *,
    email: str,
    audience_id: str,
    rate_limiter: RateLimiter,
) -> Tuple[bool, str]:
    """Mark a contact as unsubscribed.

    Returns:
        (success, reason)
    """
    headers = _get_headers()
    payload: Dict[str, object] = {'unsubscribed': True}

    audience_url = f'https://api.resend.com/audiences/{audience_id}/contacts/{email}'
    global_url = f'https://api.resend.com/contacts/{email}'

    try:
        resp = _patch_with_rate_limit(
            url=audience_url,
            headers=headers,
            payload=payload,
            rate_limiter=rate_limiter,
        )
        if resp.status_code in (200, 201, 204):
            print(f'  ✓ Unsubscribed (audience): {email}')
            return True, 'Success (audience)'

        # If Resend doesn't support the audience-scoped endpoint (or it doesn't exist), fall back.
        if resp.status_code in (404, 405):
            resp2 = _patch_with_rate_limit(
                url=global_url,
                headers=headers,
                payload=payload,
                rate_limiter=rate_limiter,
            )
            if resp2.status_code in (200, 201, 204):
                print(f'  ✓ Unsubscribed (global): {email}')
                return True, 'Success (global)'

            if resp2.status_code == 404:
                print(f'  ℹ Contact not found: {email}')
                return False, 'Contact not found (404)'

            reason = f'HTTP {resp2.status_code}: {resp2.text}'
            print(f'  ✗ Failed to unsubscribe {email}: {reason}')
            return False, reason

        reason = f'HTTP {resp.status_code}: {resp.text}'
        print(f'  ✗ Failed to unsubscribe {email}: {reason}')
        return False, reason

    except Exception as e:
        reason = f'Exception: {e}'
        print(f'  ✗ Error unsubscribing {email}: {reason}')
        return False, reason


def read_emails_from_csv(csv_file: str, email_column: str = 'email') -> List[str]:
    emails = set()

    try:
        with open(csv_file, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)

            if reader.fieldnames and email_column not in reader.fieldnames:
                print(f"Error: Column '{email_column}' not found in CSV")
                print(f"Available columns: {', '.join(reader.fieldnames)}")
                return []

            for row in reader:
                email = (row.get(email_column) or '').strip()
                if email and '@' in email:
                    emails.add(email.lower())

    except FileNotFoundError:
        print(f'Error: CSV file not found: {csv_file}')
        return []
    except Exception as e:
        print(f'Error reading CSV file: {e}')
        return []

    return sorted(emails)


def write_failed_emails_to_csv(
    failed_emails: List[Dict[str, str]],
    output_file: str = 'not_unsubscribed.csv',
) -> None:
    if not failed_emails:
        return

    try:
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['email', 'reason'])
            writer.writeheader()
            writer.writerows(failed_emails)
        print(f'\n📄 Failed emails written to: {output_file}')
    except Exception as e:
        print(f'\n✗ Error writing failed emails to CSV: {e}')


def unsubscribe_emails(
    *,
    csv_file: str,
    audience_id: str,
    dry_run: bool = True,
    email_column: str = 'email',
    max_rps: float = 1.8,
    failed_output_csv: str = 'not_unsubscribed.csv',
) -> Dict[str, int]:
    print(f'Reading emails from: {csv_file}\n')
    emails = read_emails_from_csv(csv_file, email_column)

    if not emails:
        print('\n✗ No valid email addresses found in CSV!')
        return {'total': 0, 'unsubscribed': 0, 'failed': 0}

    print('=' * 70)
    print(f'Found {len(emails)} unique email addresses in CSV')
    print(f'Audience ID: {audience_id}')
    print('=' * 70 + '\n')

    if dry_run:
        print('DRY RUN MODE - No contacts will be changed\n')
        print('These contacts will be marked as unsubscribed (skipped for Broadcasts):\n')
        for i, email in enumerate(emails, 1):
            print(f'  {i}. {email}')
        print('\n💡 To actually unsubscribe these emails, run again with --no-dry-run')
        return {'total': len(emails), 'unsubscribed': 0, 'failed': 0}

    print(f'Unsubscribing {len(emails)} contacts...\n')

    rate_limiter = RateLimiter(max_rps=max_rps)

    unsubscribed = 0
    failed = 0
    failed_emails: List[Dict[str, str]] = []
    start_time = time.time()

    for i, email in enumerate(emails, 1):
        progress_pct = (i / len(emails)) * 100
        elapsed = time.time() - start_time
        if i > 1:
            avg = elapsed / (i - 1)
            remaining = len(emails) - i
            eta_minutes = (remaining * avg) / 60
            print(
                f'[{i}/{len(emails)} - {progress_pct:.1f}% - ETA: {eta_minutes:.1f}m]',
                end=' ',
            )
        else:
            print(f'[{i}/{len(emails)} - {progress_pct:.1f}%]', end=' ')

        success, reason = unsubscribe_contact(
            email=email,
            audience_id=audience_id,
            rate_limiter=rate_limiter,
        )
        if success:
            unsubscribed += 1
        else:
            failed += 1
            failed_emails.append({'email': email, 'reason': reason})

    print('\n' + '=' * 70)
    print('Summary:')
    print(f'  Total in CSV: {len(emails)}')
    print(f'  Successfully unsubscribed: {unsubscribed}')
    print(f'  Failed to unsubscribe: {failed}')
    print('=' * 70 + '\n')

    if failed_emails:
        write_failed_emails_to_csv(failed_emails, output_file=failed_output_csv)

    return {'total': len(emails), 'unsubscribed': unsubscribed, 'failed': failed}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Unsubscribe contacts from Resend Broadcasts using a CSV file',
        epilog='Example: python unsubscribe_emails_from_csv.py --csv bounced.csv --audience-id <ID> --no-dry-run',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--csv', required=True, help='Path to CSV file containing email addresses')
    parser.add_argument(
        '--audience-id',
        required=True,
        help='Resend audience ID (script tries audience-scoped update then falls back to global update)',
    )
    parser.add_argument(
        '--email-column',
        default='email',
        help='Name of the CSV column containing email addresses (default: "email")',
    )
    parser.add_argument(
        '--no-dry-run',
        action='store_true',
        help='Actually unsubscribe the emails (default is dry-run mode)',
    )
    parser.add_argument(
        '--max-rps',
        type=float,
        default=1.8,
        help='Max requests/second (default: 1.8; keep <= 2.0 to respect Resend limits)',
    )
    parser.add_argument(
        '--failed-output-csv',
        default='not_unsubscribed.csv',
        help='Where to write failures (columns: email, reason) (default: not_unsubscribed.csv)',
    )

    args = parser.parse_args()

    if args.no_dry_run:
        print('\n' + '=' * 70)
        print('WARNING: UNSUBSCRIBE (REVERSIBLE, NON-DESTRUCTIVE)')
        print('=' * 70)
        print('This will mark contacts as unsubscribed so they are skipped for Broadcasts.')
        print('This does NOT delete contacts from Resend.')
        print('')
        print(f'CSV file: {args.csv}')
        print(f'Audience ID: {args.audience_id}')
        print('=' * 70)
        response = input("\nType 'YES' in ALL CAPS to continue: ")
        if response != 'YES':
            print('Operation cancelled.')
            raise SystemExit(0)
        print()

    result = unsubscribe_emails(
        csv_file=args.csv,
        audience_id=args.audience_id,
        dry_run=not args.no_dry_run,
        email_column=args.email_column,
        max_rps=args.max_rps,
        failed_output_csv=args.failed_output_csv,
    )

    if result['total'] == 0:
        raise SystemExit(0)
    if result['failed'] > 0:
        raise SystemExit(1)

    raise SystemExit(0)
