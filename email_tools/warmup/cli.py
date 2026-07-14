from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import load_campaign_config
from .service import WarmupService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Warm up a new Resend sending domain with durable state")
    parser.add_argument(
        "--config",
        default=os.environ.get(
            "WARMUP_CONFIG_PATH",
            "/workspace/project/growth-utils/email_tools/warmup/example_campaign.json",
        ),
        help="Path to warm-up campaign config JSON",
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL") or os.environ.get("NEON_DATABASE_URL"),
        help="Database URL. Defaults to DATABASE_URL / NEON_DATABASE_URL or in-memory sqlite",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    import_csv = subparsers.add_parser("import-csv", help="Import and dedupe recipients from a CSV export")
    import_csv.add_argument("csv_path", help="Path to CSV exported from Resend segment or audience")
    import_csv.add_argument("--email-column", help="Optional email column override")

    dry_run_plan = subparsers.add_parser("dry-run-plan", help="Show the full warm-up plan without sending")
    dry_run_plan.add_argument("--now", help="Override current time in ISO-8601 format for testing")
    subparsers.add_parser("sync-assignments", help="Pre-assign recipients to each warm-up day")

    send_batch = subparsers.add_parser("send-batch", help="Send the next allowed micro-batch")
    send_batch.add_argument("--dry-run", action="store_true", help="Show what would send without sending")
    send_batch.add_argument("--max-batch-size", type=int, help="Optional maximum messages to send in this invocation")
    send_batch.add_argument("--now", help="Override current time in ISO-8601 format for testing")

    status = subparsers.add_parser("status", help="Show current campaign health and progress")
    status.add_argument("--now", help="Override current time in ISO-8601 format for testing")

    pause = subparsers.add_parser("pause", help="Pause sending immediately")
    pause.add_argument("--reason", required=True, help="Reason for pausing")

    subparsers.add_parser("resume", help="Resume a paused campaign")

    webhook = subparsers.add_parser("webhook-event", help="Record a webhook payload into the ledger")
    webhook.add_argument("payload", help="Inline JSON payload or path to a JSON file")
    webhook.add_argument("--received-at", help="Optional received-at timestamp in ISO-8601 format")

    return parser.parse_args()


def parse_now(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def load_payload(value: str) -> dict[str, Any]:
    candidate = Path(value)
    if candidate.exists():
        return json.loads(candidate.read_text())
    return json.loads(value)


def main() -> None:
    args = parse_args()
    config = load_campaign_config(args.config)
    service = WarmupService(database_url=args.database_url)
    try:
        if args.command == "import-csv":
            result = service.import_recipients(config, args.csv_path, email_column=args.email_column)
        elif args.command == "dry-run-plan":
            result = service.dry_run_plan(config, now=parse_now(args.now))
        elif args.command == "sync-assignments":
            result = service.sync_assignments(config)
        elif args.command == "send-batch":
            result = service.orchestrate(
                config,
                now=parse_now(args.now),
                max_batch_size=args.max_batch_size,
                dry_run=args.dry_run,
            )
        elif args.command == "status":
            result = service.status_report(config, now=parse_now(args.now))
        elif args.command == "pause":
            service.pause_run(config.run_id, args.reason)
            result = {"run_id": config.run_id, "status": "paused", "reason": args.reason}
        elif args.command == "resume":
            service.resume_run(config.run_id)
            result = {"run_id": config.run_id, "status": "running"}
        elif args.command == "webhook-event":
            result = service.handle_webhook_event(
                config,
                load_payload(args.payload),
                received_at=parse_now(args.received_at),
            )
        else:
            raise ValueError(f"Unsupported command: {args.command}")
        print(json.dumps(result, indent=2, sort_keys=True))
    finally:
        service.close()


if __name__ == "__main__":
    main()
