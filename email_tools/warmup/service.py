from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import WarmupCampaignConfig, WarmupDayPlan, load_campaign_config, parse_date
from .db import WarmupDatabase, hour_window, utcnow
from .sender import EmailSender, ResendEmailSender, render_template
from .tokens import make_unsubscribe_url

SUPPRESSION_STATUSES = {
    "bounced",
    "bounce",
    "complained",
    "complaint",
    "spam",
    "unsubscribed",
    "unsubscribe",
    "suppressed",
}
TRUE_VALUES = {"1", "true", "yes", "y", "t"}

# Engagement tier: 1=clicked (best), 2=opened, 3=delivered, 4=unknown.
# Lower tiers are assigned first so the earliest warm-up days reach the most
# engaged recipients, which protects domain reputation during ramp-up.
ENGAGEMENT_TIER_MAP = {
    "clicked": 1,
    "click": 1,
    "opened": 2,
    "open": 2,
    "delivered": 3,
    "deliver": 3,
}
ENGAGEMENT_COLUMN_CANDIDATES = (
    "engagement",
    "last_engagement",
    "activity",
    "last_activity",
    "engagement_status",
)


@dataclass(frozen=True)
class HealthMetrics:
    total_sent: int
    bounce_count: int
    complaint_count: int
    bounce_rate: float
    complaint_rate: float
    healthy: bool
    breached_reasons: list[str]
    window_start: datetime
    window_end: datetime


class WarmupService:
    def __init__(self, database_url: str | None = None, sender: EmailSender | None = None) -> None:
        self.database = WarmupDatabase(database_url)
        self.sender = sender

    @classmethod
    def from_config_path(
        cls,
        config_path: str | Path,
        *,
        database_url: str | None = None,
        sender: EmailSender | None = None,
    ) -> tuple["WarmupService", WarmupCampaignConfig]:
        config = load_campaign_config(config_path)
        return cls(database_url=database_url, sender=sender), config

    def close(self) -> None:
        self.database.close()

    def ensure_run(self, config: WarmupCampaignConfig) -> None:
        existing = self.database.get_run(config.run_id)
        status = existing["status"] if existing else "running"
        pause_reason = existing.get("pause_reason") if existing else None
        self.database.upsert_run(
            run_id=config.run_id,
            sender_email=config.sender_email,
            reply_to=config.reply_to,
            config_json=json.dumps(config.to_dict(), sort_keys=True),
            status=status,
            pause_reason=pause_reason,
            schedule_start_date=config.start_date,
        )

    def _stored_schedule_start_date(self, config: WarmupCampaignConfig) -> date | None:
        if config.start_date is not None:
            return config.start_date
        run = self.database.get_run(config.run_id) or {}
        value = run.get("schedule_start_date")
        return parse_date(str(value)) if value else None

    def _resolve_schedule_start_date(
        self,
        config: WarmupCampaignConfig,
        *,
        now: datetime | None = None,
        establish: bool = False,
    ) -> date:
        stored = self._stored_schedule_start_date(config)
        if stored is not None:
            return stored
        current_date = (now or utcnow()).date()
        if establish:
            self.database.set_run_schedule_start_date(config.run_id, current_date)
        return current_date

    def _build_schedule(
        self,
        config: WarmupCampaignConfig,
        *,
        now: datetime | None = None,
        establish: bool = False,
    ) -> tuple[date, list[WarmupDayPlan], bool]:
        stored_start_date = self._stored_schedule_start_date(config)
        has_started = stored_start_date is not None
        schedule_start_date = stored_start_date or self._resolve_schedule_start_date(config, now=now, establish=establish)
        if establish:
            has_started = True
        return schedule_start_date, config.build_schedule(start_date=schedule_start_date), has_started

    def _empty_sync_summary(self, config: WarmupCampaignConfig, schedule_start_date: date, schedule_started: bool) -> dict[str, Any]:
        schedule = config.build_schedule(start_date=schedule_start_date)
        return {
            "run_id": config.run_id,
            "assignments_created": 0,
            "assignments_updated": 0,
            "assignment_counts_by_date": self.database.get_assignment_counts_by_date(config.run_id),
            "recipient_counts": self.database.get_recipient_counts(),
            "schedule_start_date": schedule_start_date.isoformat(),
            "schedule_end_date": schedule[-1].date.isoformat(),
            "schedule_started": schedule_started,
        }


    def import_recipients(
        self,
        config: WarmupCampaignConfig,
        csv_path: str | Path,
        *,
        email_column: str | None = None,
    ) -> dict[str, Any]:
        self.ensure_run(config)
        csv_file = Path(csv_path)
        with csv_file.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise ValueError("CSV appears to have no header row")
            resolved_email_column = email_column or self._detect_email_column(reader.fieldnames)
            if resolved_email_column not in reader.fieldnames:
                raise ValueError(
                    f"Email column '{resolved_email_column}' not found. Available columns: {', '.join(reader.fieldnames)}"
                )

            inserted = 0
            updated = 0
            skipped_blank = 0
            local_duplicates = 0
            suppressed = 0
            seen: set[str] = set()

            for index, row in enumerate(reader, start=1):
                email = (row.get(resolved_email_column) or "").strip().lower()
                if not email:
                    skipped_blank += 1
                    continue
                if email in seen:
                    local_duplicates += 1
                    continue
                seen.add(email)
                is_suppressed, suppression_reason = self._suppression_state(row)
                if is_suppressed:
                    suppressed += 1
                action, _recipient_id = self.database.upsert_recipient(
                    email=email,
                    name=(row.get("name") or "").strip() or None,
                    company=(row.get("company") or "").strip() or None,
                    source_json=json.dumps(row, sort_keys=True),
                    source_order=index,
                    engagement_tier=self._engagement_tier(row),
                    suppressed=is_suppressed,
                    suppression_reason=suppression_reason,
                )
                if action == "inserted":
                    inserted += 1
                else:
                    updated += 1

        return {
            "csv_path": str(csv_file),
            "email_column": resolved_email_column,
            "inserted": inserted,
            "updated": updated,
            "local_duplicates": local_duplicates,
            "skipped_blank": skipped_blank,
            "suppressed_rows": suppressed,
            "recipient_counts": self.database.get_recipient_counts(),
        }

    def dry_run_plan(self, config: WarmupCampaignConfig, *, now: datetime | None = None) -> dict[str, Any]:
        self.ensure_run(config)
        schedule_start_date, schedule, schedule_started = self._build_schedule(config, now=now, establish=False)
        recipient_counts = self.database.get_recipient_counts()
        available_remaining = recipient_counts["available"]
        plan_rows = []
        for day in schedule:
            projected_sends = min(day.daily_cap, available_remaining)
            available_remaining = max(available_remaining - projected_sends, 0)
            plan_rows.append(
                {
                    "date": day.date.isoformat(),
                    "day_number": day.day_number,
                    "daily_cap": day.daily_cap,
                    "hourly_cap": day.hourly_cap,
                    "template_key": day.template_key,
                    "template_dir": day.template_dir,
                    "projected_sends": projected_sends,
                    "remaining_after_day": available_remaining,
                }
            )
        return {
            "run_id": config.run_id,
            "sender_email": config.sender_email,
            "reply_to": config.reply_to,
            "recipient_counts": recipient_counts,
            "thresholds": asdict(config.thresholds),
            "schedule_start_date": schedule_start_date.isoformat(),
            "schedule_end_date": schedule[-1].date.isoformat(),
            "schedule_started": schedule_started,
            "target_daily_cap": config.target_daily_cap,
            "days": plan_rows,
        }

    def sync_assignments(
        self,
        config: WarmupCampaignConfig,
        *,
        schedule_start_date: date | None = None,
    ) -> dict[str, Any]:
        self.ensure_run(config)
        resolved_start_date = schedule_start_date or self._stored_schedule_start_date(config)
        if resolved_start_date is None:
            return self._empty_sync_summary(config, utcnow().date(), False)

        schedule = config.build_schedule(start_date=resolved_start_date)
        counts_by_date = self.database.get_assignment_counts_by_date(config.run_id)
        assignments_created = 0
        assignments_updated = 0
        remaining_recipients_cache: list[dict[str, Any]] = []

        def next_recipient() -> dict[str, Any] | None:
            nonlocal remaining_recipients_cache
            if not remaining_recipients_cache:
                remaining_recipients_cache = self.database.get_unassigned_recipients(config.run_id, limit=500)
            if not remaining_recipients_cache:
                return None
            return remaining_recipients_cache.pop(0)

        for day in schedule:
            assignments_updated += self.database.update_pending_assignment_templates(
                run_id=config.run_id,
                planned_date=day.date.isoformat(),
                template_key=day.template_key,
                template_dir=day.template_dir,
            )
            existing_count = counts_by_date.get(day.date.isoformat(), 0)
            needed = max(day.daily_cap - existing_count, 0)
            for _ in range(needed):
                recipient = next_recipient()
                if recipient is None:
                    break
                self.database.create_assignment(
                    run_id=config.run_id,
                    recipient_id=int(recipient["id"]),
                    planned_date=day.date.isoformat(),
                    day_number=day.day_number,
                    template_key=day.template_key,
                    template_dir=day.template_dir,
                )
                assignments_created += 1
        return {
            "run_id": config.run_id,
            "assignments_created": assignments_created,
            "assignments_updated": assignments_updated,
            "assignment_counts_by_date": self.database.get_assignment_counts_by_date(config.run_id),
            "recipient_counts": self.database.get_recipient_counts(),
            "schedule_start_date": resolved_start_date.isoformat(),
            "schedule_end_date": schedule[-1].date.isoformat(),
            "schedule_started": True,
        }

    def compute_health_metrics(self, config: WarmupCampaignConfig, *, now: datetime | None = None) -> HealthMetrics:
        current_time = now or utcnow()
        since = current_time - timedelta(hours=config.thresholds.rolling_window_hours)
        total_sent = self.database.get_total_sent_count_since(config.run_id, since)
        bounce_count = len(self.database.list_events(config.run_id, ["email.bounced"], since))
        complaint_count = len(self.database.list_events(config.run_id, ["email.complained"], since))
        bounce_rate = bounce_count / total_sent if total_sent else 0.0
        complaint_rate = complaint_count / total_sent if total_sent else 0.0
        breached_reasons = []
        if total_sent and bounce_rate > config.thresholds.bounce_rate:
            breached_reasons.append(f"Bounce rate {bounce_rate:.2%} exceeded threshold {config.thresholds.bounce_rate:.2%}")
        if total_sent and complaint_rate > config.thresholds.complaint_rate:
            breached_reasons.append(f"Complaint rate {complaint_rate:.2%} exceeded threshold {config.thresholds.complaint_rate:.2%}")
        return HealthMetrics(
            total_sent=total_sent,
            bounce_count=bounce_count,
            complaint_count=complaint_count,
            bounce_rate=bounce_rate,
            complaint_rate=complaint_rate,
            healthy=not breached_reasons,
            breached_reasons=breached_reasons,
            window_start=since,
            window_end=current_time,
        )

    def orchestrate(
        self,
        config: WarmupCampaignConfig,
        *,
        now: datetime | None = None,
        max_batch_size: int | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        current_time = now or utcnow()
        self.ensure_run(config)
        run_record = self.database.get_run(config.run_id) or {}
        if run_record.get("status") == "paused":
            schedule_start_date, schedule, schedule_started = self._build_schedule(config, now=current_time, establish=False)
            return {
                "run_id": config.run_id,
                "status": "paused",
                "reason": run_record.get("pause_reason"),
                "schedule_start_date": schedule_start_date.isoformat(),
                "schedule_end_date": schedule[-1].date.isoformat(),
                "schedule_started": schedule_started,
                "sync_summary": self._empty_sync_summary(config, schedule_start_date, schedule_started),
            }

        establish_schedule = not dry_run
        schedule_start_date, schedule, schedule_started = self._build_schedule(
            config,
            now=current_time,
            establish=establish_schedule,
        )
        sync_summary = (
            self.sync_assignments(config, schedule_start_date=schedule_start_date)
            if establish_schedule or schedule_started
            else self._empty_sync_summary(config, schedule_start_date, schedule_started)
        )

        current_day = self._find_day_plan(schedule, current_time.date())
        if current_day is None:
            return {
                "run_id": config.run_id,
                "status": "idle",
                "reason": "Current time is outside the configured warm-up window",
                "schedule_start_date": schedule_start_date.isoformat(),
                "schedule_end_date": schedule[-1].date.isoformat(),
                "schedule_started": schedule_started,
                "sync_summary": sync_summary,
            }

        metrics = self.compute_health_metrics(config, now=current_time)
        if not metrics.healthy:
            reason = "; ".join(metrics.breached_reasons)
            self.pause_run(config.run_id, reason)
            return {
                "run_id": config.run_id,
                "status": "paused",
                "reason": reason,
                "schedule_start_date": schedule_start_date.isoformat(),
                "schedule_end_date": schedule[-1].date.isoformat(),
                "schedule_started": schedule_started,
                "health": self._health_to_dict(metrics),
                "sync_summary": sync_summary,
            }

        day_sent = self.database.get_sent_count_for_date(config.run_id, current_day.date.isoformat())
        hour_start, hour_end = hour_window(current_time)
        hour_sent = self.database.get_sent_count_for_window(config.run_id, hour_start, hour_end)
        remaining_today = max(current_day.daily_cap - day_sent, 0)
        remaining_this_hour = remaining_today if current_day.hourly_cap is None else max(current_day.hourly_cap - hour_sent, 0)
        allowed_now = min(remaining_today, remaining_this_hour)
        if max_batch_size is not None:
            allowed_now = min(allowed_now, max_batch_size)

        if dry_run:
            return {
                "run_id": config.run_id,
                "status": "dry_run",
                "current_day": self._day_to_dict(current_day),
                "schedule_start_date": schedule_start_date.isoformat(),
                "schedule_end_date": schedule[-1].date.isoformat(),
                "schedule_started": schedule_started,
                "remaining_today": remaining_today,
                "remaining_this_hour": remaining_this_hour,
                "allowed_now": allowed_now,
                "health": self._health_to_dict(metrics),
                "sync_summary": sync_summary,
            }

        assignments = self.database.reserve_assignments(
            run_id=config.run_id,
            planned_date=current_day.date.isoformat(),
            limit=allowed_now,
            attempt_time=current_time,
        )
        sender = self.sender or ResendEmailSender()
        send_results = []
        for assignment in assignments:
            try:
                unsubscribe_url = make_unsubscribe_url(assignment["email"])
                rendered = render_template(assignment["template_dir"], self._build_template_context(assignment))
                # Resend only substitutes {{{RESEND_UNSUBSCRIBE_URL}}} when sending
                # via Broadcasts. Individual /emails sends get the literal token, which
                # renders as a broken link. We replace it here so every warm-up email
                # has a working one-click unsubscribe that routes through our handler.
                html_body = rendered.html_body.replace(
                    "{{{RESEND_UNSUBSCRIBE_URL}}}", unsubscribe_url or "#"
                )
                response = sender.send_email(
                    to_email=assignment["email"],
                    subject=rendered.subject,
                    html_body=html_body,
                    from_email=config.sender_email,
                    reply_to=config.reply_to,
                    list_unsubscribe_url=unsubscribe_url,
                    tags=self._build_tags(config, assignment, current_day),
                )
                self.database.mark_assignment_sent(int(assignment["id"]), response.get("id"), sent_at=current_time)
                send_results.append({"assignment_id": int(assignment["id"]), "email": assignment["email"], "message_id": response.get("id"), "status": "sent"})
            except Exception as exc:  # pragma: no cover - exercised indirectly by release logic
                self.database.release_assignment(int(assignment["id"]), str(exc))
                send_results.append({"assignment_id": int(assignment["id"]), "email": assignment["email"], "status": "error", "error": str(exc)})

        return {
            "run_id": config.run_id,
            "status": "sent",
            "current_day": self._day_to_dict(current_day),
            "schedule_start_date": schedule_start_date.isoformat(),
            "schedule_end_date": schedule[-1].date.isoformat(),
            "schedule_started": schedule_started,
            "remaining_today_before_send": remaining_today,
            "remaining_this_hour_before_send": remaining_this_hour,
            "attempted": len(assignments),
            "results": send_results,
            "health": self._health_to_dict(metrics),
            "sync_summary": sync_summary,
        }

    def pause_run(self, run_id: str, reason: str) -> None:
        self.database.set_run_status(run_id, "paused", reason)

    def resume_run(self, run_id: str) -> None:
        self.database.set_run_status(run_id, "running", None)

    def status_report(self, config: WarmupCampaignConfig, *, now: datetime | None = None) -> dict[str, Any]:
        self.ensure_run(config)
        current_time = now or utcnow()
        run = self.database.get_run(config.run_id) or {}
        schedule_start_date, schedule, schedule_started = self._build_schedule(config, now=current_time, establish=False)
        return {
            "run_id": config.run_id,
            "status": run.get("status", "running"),
            "pause_reason": run.get("pause_reason"),
            "sender_email": config.sender_email,
            "reply_to": config.reply_to,
            "recipient_counts": self.database.get_recipient_counts(),
            "assignment_status_counts": self.database.get_assignment_summary_by_status(config.run_id),
            "assigned_total": self.database.get_total_assigned_count(config.run_id),
            "sent_total": self.database.get_total_sent_count(config.run_id),
            "next_pending_date": self.database.get_next_pending_assignment_date(config.run_id),
            "health": self._health_to_dict(self.compute_health_metrics(config, now=current_time)),
            "schedule_start_date": schedule_start_date.isoformat(),
            "schedule_end_date": schedule[-1].date.isoformat(),
            "schedule_started": schedule_started,
            "target_daily_cap": config.target_daily_cap,
            "current_day": self._day_to_dict(self._find_day_plan(schedule, current_time.date())),
        }

    def handle_webhook_event(self, config: WarmupCampaignConfig, payload: dict[str, Any], *, received_at: datetime | None = None) -> dict[str, Any]:
        self.ensure_run(config)
        event_type = payload.get("type") or payload.get("event", {}).get("type")
        if not event_type:
            raise ValueError("Webhook payload is missing an event type")
        data = payload.get("data") or payload.get("event", {}).get("data") or {}
        recipient_email = self._extract_recipient_email(data)
        resend_message_id = data.get("email_id") or data.get("emailId") or payload.get("email_id")
        occurred_at = self._extract_event_timestamp(payload, data, received_at)
        inserted = self.database.record_event(
            run_id=config.run_id,
            event_type=event_type,
            resend_message_id=resend_message_id,
            recipient_email=recipient_email,
            occurred_at=occurred_at,
            payload=payload,
        )
        if inserted and recipient_email and event_type in {"email.bounced", "email.complained", "email.suppressed"}:
            suppression_reason = {"email.bounced": "bounced", "email.complained": "complained", "email.suppressed": "suppressed"}[event_type]
            self.database.suppress_recipient(recipient_email.lower(), suppression_reason)
        metrics = self.compute_health_metrics(config, now=received_at or utcnow())
        auto_paused = False
        if not metrics.healthy:
            self.pause_run(config.run_id, "; ".join(metrics.breached_reasons))
            auto_paused = True
        return {
            "stored": inserted,
            "event_type": event_type,
            "recipient_email": recipient_email,
            "resend_message_id": resend_message_id,
            "occurred_at": occurred_at.isoformat(),
            "auto_paused": auto_paused,
            "health": self._health_to_dict(metrics),
        }

    def _detect_email_column(self, fieldnames: list[str]) -> str:
        lowered = {column.lower(): column for column in fieldnames}
        for candidate in ("email", "to"):
            if candidate in lowered:
                return lowered[candidate]
        return fieldnames[0]

    def _engagement_tier(self, row: dict[str, str]) -> int:
        """Return engagement tier 1–4 from a CSV row (1=clicked is best)."""
        for col in ENGAGEMENT_COLUMN_CANDIDATES:
            value = (row.get(col) or "").strip().lower()
            if value in ENGAGEMENT_TIER_MAP:
                return ENGAGEMENT_TIER_MAP[value]
        # Fall back to checking boolean-style columns exported by some tools.
        if (row.get("clicked") or "").strip().lower() in TRUE_VALUES:
            return 1
        if (row.get("opened") or "").strip().lower() in TRUE_VALUES:
            return 2
        if (row.get("delivered") or "").strip().lower() in TRUE_VALUES:
            return 3
        return 4

    def _suppression_state(self, row: dict[str, str]) -> tuple[bool, str | None]:
        status = (row.get("status") or row.get("state") or "").strip().lower()
        if status in SUPPRESSION_STATUSES:
            return True, status
        for key in ("suppressed", "unsubscribed", "bounced", "complained", "spam"):
            value = (row.get(key) or "").strip().lower()
            if value in TRUE_VALUES:
                return True, key
        return False, None

    def _find_day_plan(self, schedule: list[WarmupDayPlan], target_date: date) -> WarmupDayPlan | None:
        for day in schedule:
            if day.date == target_date:
                return day
        return None

    def _build_template_context(self, assignment: dict[str, Any]) -> dict[str, Any]:
        source_row = json.loads(assignment.get("source_json") or "{}")
        context = {key: value for key, value in source_row.items() if value not in (None, "")}
        context.setdefault("email", assignment["email"])
        context.setdefault("name", assignment.get("name") or "")
        context.setdefault("company", assignment.get("company") or "")
        return context

    def _build_tags(self, config: WarmupCampaignConfig, assignment: dict[str, Any], day: WarmupDayPlan) -> list[dict[str, str]]:
        return [
            {"name": "warmup_run", "value": config.run_id},
            {"name": "warmup_day", "value": str(day.day_number)},
            {"name": "warmup_date", "value": day.date.isoformat()},
            {"name": "template", "value": assignment["template_key"]},
        ]

    def _extract_recipient_email(self, payload_data: dict[str, Any]) -> str | None:
        value = payload_data.get("to")
        if isinstance(value, list) and value:
            return str(value[0]).strip().lower()
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
        return None

    def _extract_event_timestamp(self, payload: dict[str, Any], data: dict[str, Any], received_at: datetime | None) -> datetime:
        for candidate in (
            payload.get("created_at"),
            payload.get("createdAt"),
            data.get("created_at"),
            data.get("createdAt"),
            data.get("timestamp"),
        ):
            if isinstance(candidate, str) and candidate:
                return self._parse_datetime(candidate)
        return received_at or utcnow()

    def _parse_datetime(self, value: str) -> datetime:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)

    def _day_to_dict(self, day: WarmupDayPlan | None) -> dict[str, Any] | None:
        if day is None:
            return None
        return {
            "date": day.date.isoformat(),
            "day_number": day.day_number,
            "daily_cap": day.daily_cap,
            "hourly_cap": day.hourly_cap,
            "template_key": day.template_key,
            "template_dir": day.template_dir,
        }

    def _health_to_dict(self, metrics: HealthMetrics) -> dict[str, Any]:
        return {
            "total_sent": metrics.total_sent,
            "bounce_count": metrics.bounce_count,
            "complaint_count": metrics.complaint_count,
            "bounce_rate": metrics.bounce_rate,
            "complaint_rate": metrics.complaint_rate,
            "healthy": metrics.healthy,
            "breached_reasons": metrics.breached_reasons,
            "window_start": metrics.window_start.isoformat(),
            "window_end": metrics.window_end.isoformat(),
        }
