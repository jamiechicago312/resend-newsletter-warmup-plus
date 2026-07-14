from __future__ import annotations

import csv
import json
import os
from io import BytesIO
from datetime import date, datetime, timezone
from pathlib import Path

from email_tools.warmup.config import TemplateWindow, WarmupCampaignConfig, load_campaign_config
from email_tools.warmup.handlers import status_app, unsubscribe_app
from email_tools.warmup.service import WarmupService
from email_tools.warmup.tokens import decode_unsubscribe_token, make_unsubscribe_url


class FakeSender:
    def __init__(self) -> None:
        self.sent_messages: list[dict] = []

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        from_email: str,
        reply_to: str,
        list_unsubscribe_url: str | None = None,
        tags=None,
    ):
        message_id = f"msg_{len(self.sent_messages) + 1}"
        self.sent_messages.append(
            {
                "id": message_id,
                "to_email": to_email,
                "subject": subject,
                "html_body": html_body,
                "from_email": from_email,
                "reply_to": reply_to,
                "list_unsubscribe_url": list_unsubscribe_url,
            }
        )
        return {"id": message_id}


def make_template_dir(base_dir: Path, slug: str, subject: str, body: str = "<p>Hello {{ name or email }}</p>") -> str:
    template_dir = base_dir / slug
    template_dir.mkdir(parents=True)
    (template_dir / "subject.jinja2").write_text(subject)
    (template_dir / "body.jinja2").write_text(body)
    return str(template_dir)


def make_config(
    template_root: Path,
    *,
    start_date: date | None = date(2026, 3, 19),
    end_date: date | None = date(2026, 4, 10),
    target_daily_cap: int | None = None,
    overrides=None,
    body: str = "<p>Hello {{ name or email }}</p>",
) -> WarmupCampaignConfig:
    return WarmupCampaignConfig(
        run_id="test-run",
        sender_email="no-reply@news.acme.example",
        reply_to="hello@acme.example",
        start_date=start_date,
        end_date=end_date,
        target_daily_cap=target_daily_cap,
        template_windows=[
            TemplateWindow("newsletter-a", date(2026, 3, 19), date(2026, 3, 25), make_template_dir(template_root, "a", "A", body)),
            TemplateWindow("newsletter-b", date(2026, 3, 26), date(2026, 4, 1), make_template_dir(template_root, "b", "B", body)),
            TemplateWindow("newsletter-c", date(2026, 4, 2), date(2026, 4, 10), make_template_dir(template_root, "c", "C", body)),
        ],
        daily_schedule_overrides=overrides or {},
        post_baseline_daily_increment=500,
        post_baseline_hourly_increment=25,
        max_daily_cap=10_000,
        max_hourly_cap=550,
    )


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def write_config_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2))


def run_wsgi_app(app, *, method: str = "GET", query: str = "", body: bytes = b"", headers: dict[str, str] | None = None):
    captured: dict[str, object] = {}

    def start_response(status: str, response_headers: list[tuple[str, str]]) -> None:
        captured["status"] = status
        captured["headers"] = dict(response_headers)

    environ = {
        "REQUEST_METHOD": method,
        "QUERY_STRING": query,
        "wsgi.input": BytesIO(body),
        "CONTENT_LENGTH": str(len(body)),
    }
    for key, value in (headers or {}).items():
        environ[f"HTTP_{key.upper().replace('-', '_')}"] = value

    payload = b"".join(app(environ, start_response)).decode("utf-8")
    return str(captured["status"]), dict(captured["headers"]), payload


def test_status_wsgi_app_returns_401_when_auth_is_missing() -> None:
    status, headers, payload = run_wsgi_app(status_app)

    assert status.startswith("401")
    assert headers["content-type"] == "application/json"
    assert "authentication is not configured" in payload


def test_unsubscribe_wsgi_app_returns_400_for_invalid_token() -> None:
    status, headers, payload = run_wsgi_app(unsubscribe_app)

    assert status.startswith("400")
    assert headers["content-type"] == "application/json"
    assert "Invalid or expired unsubscribe link" in payload


def test_dry_run_plan_switches_templates_on_boundaries(tmp_path: Path) -> None:
    config = make_config(tmp_path / "templates")
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}")
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [
        {"email": "user1@example.com", "name": "User One"},
        {"email": "user2@example.com", "name": "User Two"},
        {"email": "user3@example.com", "name": "User Three"},
    ])

    try:
        service.import_recipients(config, csv_path)
        plan = service.dry_run_plan(config)
    finally:
        service.close()

    assert plan["days"][0]["date"] == "2026-03-19"
    assert plan["days"][0]["daily_cap"] == 150
    assert plan["days"][0]["template_key"] == "newsletter-a"
    assert next(day for day in plan["days"] if day["date"] == "2026-03-26")["template_key"] == "newsletter-b"
    assert next(day for day in plan["days"] if day["date"] == "2026-04-02")["template_key"] == "newsletter-c"


def test_load_campaign_config_discovers_dated_newsletters(tmp_path: Path) -> None:
    template_root = tmp_path / "templates"
    make_template_dir(template_root, "20260318-newsletter", "March 18")
    make_template_dir(template_root, "20260325-newsletter", "March 25")
    make_template_dir(template_root, "20260401-newsletter", "April 1")
    config_path = tmp_path / "campaign.json"
    write_config_json(
        config_path,
        {
            "run_id": "dynamic-run",
            "sender_email": "no-reply@example.com",
            "reply_to": "contact@example.com",
            "start_date": "2026-03-19",
            "end_date": "2026-04-02",
            "template_root": "./templates",
        },
    )

    config = load_campaign_config(config_path)
    schedule = config.build_schedule()

    assert config.template_root == str(template_root.resolve())
    assert schedule[0].template_key == "20260318-newsletter"
    assert next(day for day in schedule if day.date == date(2026, 3, 24)).template_key == "20260318-newsletter"
    assert next(day for day in schedule if day.date == date(2026, 3, 25)).template_key == "20260325-newsletter"
    assert next(day for day in schedule if day.date == date(2026, 4, 1)).template_key == "20260401-newsletter"


def test_load_campaign_config_defaults_to_dynamic_start_and_target_cap(tmp_path: Path) -> None:
    template_root = tmp_path / "templates"
    make_template_dir(template_root, "20260318-newsletter", "March 18")
    make_template_dir(template_root, "20260325-newsletter", "March 25")
    config_path = tmp_path / "campaign.json"
    write_config_json(
        config_path,
        {
            "run_id": "dynamic-run",
            "sender_email": "no-reply@example.com",
            "reply_to": "contact@example.com",
            "template_root": "./templates",
            "target_daily_cap": 57000,
        },
    )

    config = load_campaign_config(config_path)
    schedule = config.build_schedule(start_date=date(2026, 3, 19))

    assert config.start_date is None
    assert config.end_date is None
    assert config.target_daily_cap == 57000
    assert len(schedule) == 17
    assert schedule[0].date == date(2026, 3, 19)
    assert schedule[0].daily_cap == 150
    assert schedule[7].date == date(2026, 3, 26)
    assert schedule[7].daily_cap == 2800
    assert schedule[7].hourly_cap == 300
    assert schedule[-1].daily_cap == 57000
    assert schedule[-1].hourly_cap == 6000
    assert schedule[-1].date == date(2026, 4, 4)
    assert schedule[-1].template_key == "20260325-newsletter"


def test_first_live_orchestrate_locks_dynamic_schedule_start_date(tmp_path: Path) -> None:
    template_root = tmp_path / "templates"
    make_template_dir(template_root, "20260318-newsletter", "March 18")
    config_path = tmp_path / "campaign.json"
    write_config_json(
        config_path,
        {
            "run_id": "dynamic-run",
            "sender_email": "no-reply@example.com",
            "reply_to": "contact@example.com",
            "template_root": "./templates",
            "target_daily_cap": 57000,
        },
    )
    config = load_campaign_config(config_path)
    sender = FakeSender()
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}", sender=sender)
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [
        {"email": "user1@example.com", "name": "User One"},
        {"email": "user2@example.com", "name": "User Two"},
    ])
    preview_time = datetime(2026, 3, 20, 8, 0, tzinfo=timezone.utc)
    first_live_time = datetime(2026, 3, 21, 9, 0, tzinfo=timezone.utc)

    try:
        service.import_recipients(config, csv_path)
        preview = service.orchestrate(config, now=preview_time, dry_run=True)
        live = service.orchestrate(config, now=first_live_time)
        status = service.status_report(config, now=first_live_time)
        assignments = service.database.get_recent_assignments(config.run_id)
    finally:
        service.close()

    assert preview["schedule_started"] is False
    assert preview["schedule_start_date"] == "2026-03-20"
    assert preview["schedule_end_date"] == "2026-04-05"
    assert "attempted" not in preview
    assert live["schedule_started"] is True
    assert live["schedule_start_date"] == "2026-03-21"
    assert live["schedule_end_date"] == "2026-04-06"
    assert live["attempted"] == 2
    assert status["schedule_started"] is True
    assert status["schedule_start_date"] == "2026-03-21"
    assert status["schedule_end_date"] == "2026-04-06"
    assert {str(a["planned_date"]) for a in assignments} == {"2026-03-21"}


def test_dynamic_dry_run_plan_uses_requested_now_as_start_preview(tmp_path: Path) -> None:
    config = make_config(
        tmp_path / "templates",
        start_date=None,
        end_date=None,
        target_daily_cap=2500,
    )
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}")
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [{"email": "user@example.com", "name": "User"}])

    try:
        service.import_recipients(config, csv_path)
        plan = service.dry_run_plan(config, now=datetime(2026, 3, 20, 12, 0, tzinfo=timezone.utc))
    finally:
        service.close()

    assert plan["schedule_started"] is False
    assert plan["schedule_start_date"] == "2026-03-20"
    assert plan["days"][-1]["daily_cap"] == 2500
    assert plan["days"][-1]["date"] == "2026-03-27"


def test_sync_assignments_refreshes_pending_templates_when_new_newsletter_appears(tmp_path: Path) -> None:
    template_root = tmp_path / "templates"
    make_template_dir(template_root, "20260318-newsletter", "Newsletter A")
    config_path = tmp_path / "campaign.json"
    write_config_json(
        config_path,
        {
            "run_id": "dynamic-run",
            "sender_email": "no-reply@example.com",
            "reply_to": "contact@example.com",
            "start_date": "2026-03-19",
            "end_date": "2026-03-20",
            "template_root": "./templates",
            "daily_schedule_overrides": {
                "2026-03-19": {"daily_cap": 1, "hourly_cap": None},
                "2026-03-20": {"daily_cap": 1, "hourly_cap": None},
            },
        },
    )
    sender = FakeSender()
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}", sender=sender)
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [
        {"email": "user1@example.com", "name": "User One"},
        {"email": "user2@example.com", "name": "User Two"},
    ])

    try:
        initial_config = load_campaign_config(config_path)
        service.import_recipients(initial_config, csv_path)
        first_sync = service.sync_assignments(initial_config)

        make_template_dir(template_root, "20260320-newsletter", "Newsletter B")
        refreshed_config = load_campaign_config(config_path)
        second_sync = service.sync_assignments(refreshed_config)
        assignments = service.database.get_recent_assignments(refreshed_config.run_id)
        send_result = service.orchestrate(refreshed_config, now=datetime(2026, 3, 20, 9, 0, tzinfo=timezone.utc))
    finally:
        service.close()

    assert first_sync["assignments_created"] == 2
    assert first_sync["assignments_updated"] == 0
    assert second_sync["assignments_updated"] == 1
    day2_assignment = next(a for a in assignments if str(a["planned_date"]) == "2026-03-20")
    assert day2_assignment["template_key"] == "20260320-newsletter"
    assert send_result["attempted"] == 1
    assert sender.sent_messages[0]["subject"] == "Newsletter B"



def test_import_and_assignment_sync_are_idempotent(tmp_path: Path) -> None:
    config = make_config(tmp_path / "templates", start_date=date(2026, 3, 19), end_date=date(2026, 3, 20))
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}")
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [
        {"email": "user1@example.com", "name": "User One", "status": "active"},
        {"email": "USER1@example.com", "name": "Duplicate User", "status": "active"},
        {"email": "user2@example.com", "name": "User Two", "status": "unsubscribed"},
        {"email": "user3@example.com", "name": "User Three", "status": "active"},
    ])

    try:
        import_result = service.import_recipients(config, csv_path)
        first_sync = service.sync_assignments(config)
        second_sync = service.sync_assignments(config)
        assignments = service.database.get_recent_assignments(config.run_id)
    finally:
        service.close()

    assert import_result["local_duplicates"] == 1
    assert import_result["suppressed_rows"] == 1
    assert first_sync["assignments_created"] == 2
    assert second_sync["assignments_created"] == 0
    assert len(assignments) == 2
    assert {a["email"] for a in assignments} == {"user1@example.com", "user3@example.com"}


def test_orchestrate_respects_hourly_limit_and_template_rendering(tmp_path: Path) -> None:
    overrides = {date(2026, 3, 19): {"daily_cap": 3, "hourly_cap": 1}}
    config = make_config(tmp_path / "templates", start_date=date(2026, 3, 19), end_date=date(2026, 3, 19), overrides=overrides)
    sender = FakeSender()
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}", sender=sender)
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [
        {"email": "user1@example.com", "name": "User One"},
        {"email": "user2@example.com", "name": "User Two"},
        {"email": "user3@example.com", "name": "User Three"},
    ])

    first_run_time = datetime(2026, 3, 19, 9, 5, tzinfo=timezone.utc)
    second_run_same_hour = datetime(2026, 3, 19, 9, 25, tzinfo=timezone.utc)
    third_run_next_hour = datetime(2026, 3, 19, 10, 5, tzinfo=timezone.utc)

    try:
        service.import_recipients(config, csv_path)
        first_result = service.orchestrate(config, now=first_run_time)
        second_result = service.orchestrate(config, now=second_run_same_hour)
        third_result = service.orchestrate(config, now=third_run_next_hour)
    finally:
        service.close()

    assert first_result["attempted"] == 1
    assert second_result["attempted"] == 0
    assert third_result["attempted"] == 1
    assert [m["to_email"] for m in sender.sent_messages] == ["user1@example.com", "user2@example.com"]
    assert sender.sent_messages[0]["subject"] == "A"


def test_engagement_tier_ordering_fills_early_days_with_best_recipients(tmp_path: Path) -> None:
    overrides = {
        date(2026, 3, 19): {"daily_cap": 2, "hourly_cap": None},
        date(2026, 3, 20): {"daily_cap": 3, "hourly_cap": None},
    }
    config = make_config(tmp_path / "templates", start_date=date(2026, 3, 19), end_date=date(2026, 3, 20), overrides=overrides)
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}")
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [
        {"email": "alice@example.com", "engagement": "delivered"},
        {"email": "bob@example.com", "engagement": "opened"},
        {"email": "carol@example.com", "engagement": "clicked"},
        {"email": "dave@example.com", "engagement": ""},
        {"email": "eve@example.com", "engagement": "clicked"},
    ])

    try:
        service.import_recipients(config, csv_path)
        service.sync_assignments(config)
        assignments = service.database.get_recent_assignments(config.run_id)
    finally:
        service.close()

    day1 = {a["email"] for a in assignments if str(a["planned_date"]) == "2026-03-19"}
    day2 = {a["email"] for a in assignments if str(a["planned_date"]) == "2026-03-20"}

    assert day1 == {"carol@example.com", "eve@example.com"}
    assert day2 == {"bob@example.com", "alice@example.com", "dave@example.com"}


def test_unsubscribe_token_is_swapped_in_html_and_header_set(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WARMUP_BASE_URL", "https://example.vercel.app")
    monkeypatch.setenv("WARMUP_UNSUBSCRIBE_SECRET", "test-secret-abc123")

    # Real templates use {{'{{{RESEND_UNSUBSCRIBE_URL}}}'}} to emit the Resend
    # broadcast token as a literal string (escaping it from Jinja2 parsing).
    body_with_token = "<p>Hello</p><a href=\"{{'{{{RESEND_UNSUBSCRIBE_URL}}}'}}\">Unsubscribe</a>"
    overrides = {date(2026, 3, 19): {"daily_cap": 1, "hourly_cap": None}}
    config = make_config(
        tmp_path / "templates",
        start_date=date(2026, 3, 19),
        end_date=date(2026, 3, 19),
        overrides=overrides,
        body=body_with_token,
    )
    sender = FakeSender()
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}", sender=sender)
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [{"email": "user@example.com", "name": "User"}])

    try:
        service.import_recipients(config, csv_path)
        service.orchestrate(config, now=datetime(2026, 3, 19, 9, 0, tzinfo=timezone.utc))
    finally:
        service.close()

    assert len(sender.sent_messages) == 1
    msg = sender.sent_messages[0]

    # The literal Resend broadcast token must not appear in the sent HTML.
    assert "{{{RESEND_UNSUBSCRIBE_URL}}}" not in msg["html_body"]

    # The signed unsubscribe URL must be present in the HTML.
    expected_url = make_unsubscribe_url("user@example.com")
    assert expected_url in msg["html_body"]
    assert msg["list_unsubscribe_url"] == expected_url

    # The URL must decode back to the correct email address.
    from urllib.parse import urlparse, parse_qs
    parsed = urlparse(expected_url)
    params = parse_qs(parsed.query)
    assert decode_unsubscribe_token(params["e"][0], params["sig"][0]) == "user@example.com"


def test_webhook_complaint_auto_pauses_campaign(tmp_path: Path) -> None:
    overrides = {date(2026, 3, 19): {"daily_cap": 1, "hourly_cap": 1}}
    config = make_config(tmp_path / "templates", start_date=date(2026, 3, 19), end_date=date(2026, 3, 19), overrides=overrides)
    sender = FakeSender()
    service = WarmupService(database_url=f"sqlite:///{tmp_path / 'warmup.db'}", sender=sender)
    csv_path = tmp_path / "recipients.csv"
    write_csv(csv_path, [{"email": "user1@example.com", "name": "User One"}])
    send_time = datetime(2026, 3, 19, 9, 0, tzinfo=timezone.utc)

    try:
        service.import_recipients(config, csv_path)
        send_result = service.orchestrate(config, now=send_time)
        message_id = send_result["results"][0]["message_id"]
        webhook_result = service.handle_webhook_event(
            config,
            {
                "type": "email.complained",
                "created_at": "2026-03-19T09:10:00Z",
                "data": {"email_id": message_id, "to": ["user1@example.com"]},
            },
            received_at=datetime(2026, 3, 19, 9, 10, tzinfo=timezone.utc),
        )
        status = service.status_report(config, now=datetime(2026, 3, 19, 9, 11, tzinfo=timezone.utc))
    finally:
        service.close()

    assert webhook_result["auto_paused"] is True
    assert status["status"] == "paused"
    assert status["recipient_counts"]["suppressed"] == 1
    assert status["health"]["complaint_count"] == 1
