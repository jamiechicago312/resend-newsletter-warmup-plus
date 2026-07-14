"""Tests for the broadcast warmup workflow."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from email_tools.warmup.broadcast_handlers import send_broadcast_handler
from email_tools.warmup.broadcast_service import CONTACT_REPLY_TO, BroadcastService, calculate_next_noon_et, discover_latest_newsletter


@pytest.fixture
def temp_template_dir(tmp_path: Path) -> Path:
    """Create a temporary template directory structure."""
    # Create a dated newsletter template
    template_dir = tmp_path / "templates" / "20260406-newsletter"
    template_dir.mkdir(parents=True)
    (template_dir / "subject.jinja2").write_text("Test Newsletter {{ date }}")
    (template_dir / "body.jinja2").write_text("<h1>Test Body</h1><p>Hello {{ email }}</p>")
    return tmp_path / "templates"


def test_discover_latest_newsletter(temp_template_dir: Path):
    """Test that discover_latest_newsletter finds the most recent template."""
    # Create multiple newsletter templates
    older_dir = temp_template_dir / "20260401-newsletter"
    older_dir.mkdir()
    (older_dir / "subject.jinja2").write_text("Old Subject")
    (older_dir / "body.jinja2").write_text("<p>Old Body</p>")
    
    latest = discover_latest_newsletter(temp_template_dir)
    
    # Should find the latest one (20260406)
    assert "20260406-newsletter" in latest
    assert Path(latest).exists()


def test_calculate_next_noon_et_before_noon():
    """Test that triggering before noon ET schedules for same day 12pm ET."""
    # 10am ET on April 6, 2026
    trigger_time = datetime(2026, 4, 6, 10, 0, 0, tzinfo=ZoneInfo("America/New_York"))
    
    next_noon = calculate_next_noon_et(trigger_time)
    
    # Should be 12pm ET same day (converted to UTC: 4pm UTC)
    assert next_noon.hour == 16  # 12pm ET = 4pm UTC
    assert next_noon.day == 6
    assert next_noon.tzinfo == ZoneInfo("UTC")


def test_calculate_next_noon_et_after_noon():
    """Test that triggering after noon ET schedules for next day 12pm ET."""
    # 2pm ET on April 6, 2026
    trigger_time = datetime(2026, 4, 6, 14, 0, 0, tzinfo=ZoneInfo("America/New_York"))
    
    next_noon = calculate_next_noon_et(trigger_time)
    
    # Should be 12pm ET next day (April 7, 4pm UTC)
    assert next_noon.hour == 16  # 12pm ET = 4pm UTC
    assert next_noon.day == 7
    assert next_noon.tzinfo == ZoneInfo("UTC")


@patch('email_tools.warmup.broadcast_handlers.render_template')
@patch('email_tools.warmup.broadcast_handlers.BroadcastService')
def test_send_broadcast_handler_uses_contact_reply_to(mock_service_class, mock_render_template, monkeypatch, tmp_path: Path):
    """Test that the broadcast handler always routes replies to the shared inbox."""
    monkeypatch.setenv("CRON_SECRET", "test-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.test/warmup")
    monkeypatch.setenv("BROADCAST_REPLY_TO", "wrong@example.com")

    service = mock_service_class.return_value
    service.get_pending_sends.return_value = [{
        "send_id": "test-send-1",
        "template_dir": str(tmp_path),
    }]
    service.send_broadcast.return_value = {"id": "broadcast_abc123"}

    mock_render_template.return_value = MagicMock(
        subject="Test Subject",
        html_body="<p>Test Body</p>",
    )

    response = send_broadcast_handler({
        "headers": {"authorization": "Bearer test-secret"},
        "body": b"",
    })

    assert response["statusCode"] == 200
    service.send_broadcast.assert_called_once_with(
        send_id="test-send-1",
        subject="Test Subject",
        html_body="<p>Test Body</p>",
        from_email="Acme Company <news@news.acme.example>",
        reply_to=CONTACT_REPLY_TO,
    )


@patch('email_tools.warmup.broadcast_service.requests.post')
@patch('email_tools.warmup.broadcast_service.psycopg')
def test_send_broadcast_makes_two_api_calls(mock_psycopg, mock_post, tmp_path: Path):
    """Test that send_broadcast makes both create and send API calls to Resend."""
    # Setup mock database
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_psycopg.connect.return_value.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    
    # Mock database fetchone to return send record
    mock_cursor.fetchone.return_value = {
        "send_id": "test-send-1",
        "campaign_id": "warmup-test-20260406",
        "audience_id": "aud_test123",
        "day_number": 1,
        "status": "pending",
    }
    
    # Mock API responses
    create_response = MagicMock()
    create_response.json.return_value = {"id": "broadcast_abc123"}
    create_response.raise_for_status = MagicMock()
    
    send_response = MagicMock()
    send_response.raise_for_status = MagicMock()
    
    # Configure mock to return different responses for create vs send
    mock_post.side_effect = [create_response, send_response]
    
    # Create service and call send_broadcast
    service = BroadcastService(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        resend_api_key="test_api_key"
    )
    
    result = service.send_broadcast(
        send_id="test-send-1",
        subject="Test Subject",
        html_body="<p>Test Body</p>",
        from_email="test@example.com",
        reply_to="reply@example.com",
    )
    
    # Verify we made TWO API calls
    assert mock_post.call_count == 2
    
    # First call should be to create the broadcast
    first_call = mock_post.call_args_list[0]
    assert first_call[0][0] == "https://api.resend.com/broadcasts"
    create_payload = first_call[1]["json"]
    assert create_payload["audience_id"] == "aud_test123"
    assert create_payload["subject"] == "Test Subject"
    assert create_payload["html"] == "<p>Test Body</p>"
    assert create_payload["reply_to"] == [CONTACT_REPLY_TO]
    
    # Second call should be to send the broadcast
    second_call = mock_post.call_args_list[1]
    assert second_call[0][0] == "https://api.resend.com/broadcasts/broadcast_abc123/send"
    
    # Verify result contains broadcast ID
    assert result["id"] == "broadcast_abc123"


@patch('email_tools.warmup.broadcast_service.requests.post')
@patch('email_tools.warmup.broadcast_service.psycopg')
def test_send_broadcast_handles_missing_broadcast_id(mock_psycopg, mock_post, tmp_path: Path):
    """Test that send_broadcast raises error if create API doesn't return broadcast ID."""
    # Setup mock database
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_psycopg.connect.return_value.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    
    mock_cursor.fetchone.return_value = {
        "send_id": "test-send-1",
        "campaign_id": "warmup-test-20260406",
        "audience_id": "aud_test123",
        "day_number": 1,
        "status": "pending",
    }
    
    # Mock API response without broadcast ID
    create_response = MagicMock()
    create_response.json.return_value = {}  # Missing "id" field
    create_response.raise_for_status = MagicMock()
    mock_post.return_value = create_response
    
    service = BroadcastService(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        resend_api_key="test_api_key"
    )
    
    # Should raise ValueError when broadcast ID is missing
    with pytest.raises(ValueError, match="No broadcast ID returned"):
        service.send_broadcast(
            send_id="test-send-1",
            subject="Test Subject",
            html_body="<p>Test Body</p>",
            from_email="test@example.com",
            reply_to="reply@example.com",
        )


@patch('email_tools.warmup.broadcast_service.requests.post')
@patch('email_tools.warmup.broadcast_service.psycopg')
def test_send_broadcast_updates_database_on_success(mock_psycopg, mock_post, tmp_path: Path):
    """Test that send_broadcast updates database status on successful send."""
    # Setup mock database
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_psycopg.connect.return_value.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    
    mock_cursor.fetchone.return_value = {
        "send_id": "test-send-1",
        "campaign_id": "warmup-test-20260406",
        "audience_id": "aud_test123",
        "day_number": 1,
        "status": "pending",
    }
    
    # Mock successful API responses
    create_response = MagicMock()
    create_response.json.return_value = {"id": "broadcast_xyz789"}
    create_response.raise_for_status = MagicMock()
    
    send_response = MagicMock()
    send_response.raise_for_status = MagicMock()
    
    mock_post.side_effect = [create_response, send_response]
    
    service = BroadcastService(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        resend_api_key="test_api_key"
    )
    
    service.send_broadcast(
        send_id="test-send-1",
        subject="Test Subject",
        html_body="<p>Test Body</p>",
        from_email="test@example.com",
        reply_to="reply@example.com",
    )
    
    # Verify database was updated with correct status and broadcast ID
    update_calls = [call for call in mock_cursor.execute.call_args_list if "UPDATE" in str(call)]
    
    # Should have calls to update status to 'sending' and then 'sent'
    assert len(update_calls) >= 2
    
    # Last update should set status to 'sent' with broadcast ID
    final_update = update_calls[-1]
    assert "status = 'sent'" in str(final_update)
    assert "broadcast_xyz789" in str(final_update)


@patch('email_tools.warmup.broadcast_service.requests.post')
@patch('email_tools.warmup.broadcast_service.psycopg')
def test_send_broadcast_updates_database_on_failure(mock_psycopg, mock_post, tmp_path: Path):
    """Test that send_broadcast updates database status to failed on API error."""
    # Setup mock database
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_psycopg.connect.return_value.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    
    mock_cursor.fetchone.return_value = {
        "send_id": "test-send-1",
        "campaign_id": "warmup-test-20260406",
        "audience_id": "aud_test123",
        "day_number": 1,
        "status": "pending",
    }
    
    # Mock API error
    mock_post.side_effect = Exception("API connection failed")
    
    service = BroadcastService(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        resend_api_key="test_api_key"
    )
    
    # Should raise the exception
    with pytest.raises(Exception, match="API connection failed"):
        service.send_broadcast(
            send_id="test-send-1",
            subject="Test Subject",
            html_body="<p>Test Body</p>",
            from_email="test@example.com",
            reply_to="reply@example.com",
        )
    
    # Verify database was updated to 'failed' status
    update_calls = [call for call in mock_cursor.execute.call_args_list if "UPDATE" in str(call)]
    
    # Should have call to update status to 'failed'
    assert any("status = 'failed'" in str(call) for call in update_calls)
    assert any("API connection failed" in str(call) for call in update_calls)


@patch('email_tools.warmup.broadcast_service.psycopg')
def test_create_campaign_new_campaign(mock_psycopg, tmp_path: Path):
    """Test creating a brand new campaign succeeds."""
    # Setup mock database
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_psycopg.connect.return_value.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    
    # Mock no existing sends (new campaign)
    mock_cursor.fetchone.side_effect = [
        {"active_count": 0},  # First query: no active sends
        {  # Second query: campaign insert returns campaign data
            "campaign_id": "warmup-test-20260408",
            "week_number": 0,
            "status": "scheduled",
        }
    ]
    
    service = BroadcastService(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        resend_api_key="test_api_key"
    )
    
    # Set test environment variables
    import os
    os.environ["TEST_DAY1_ID"] = "aud_test_day1"
    os.environ["TEST_DAY2_ID"] = "aud_test_day2"
    
    trigger_time = datetime(2026, 4, 8, 10, 0, 0, tzinfo=ZoneInfo("America/New_York"))
    
    # Should succeed without error
    result = service.create_campaign(
        week_number=0,
        template_dir="email_tools/templates/20260408-newsletter",
        trigger_time=trigger_time,
        test_mode=True,
    )
    
    assert result["campaign_id"] == "warmup-test-20260408"
    assert result["week_number"] == 0


@patch('email_tools.warmup.broadcast_service.psycopg')
def test_create_campaign_duplicate_with_active_sends_fails(mock_psycopg, tmp_path: Path):
    """Test that creating a duplicate campaign with active sends raises an error."""
    # Setup mock database
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_psycopg.connect.return_value.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    
    # Mock existing campaign with active sends
    mock_cursor.fetchone.return_value = {"active_count": 2}
    
    service = BroadcastService(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        resend_api_key="test_api_key"
    )
    
    # Set test environment variables
    import os
    os.environ["TEST_DAY1_ID"] = "aud_test_day1"
    os.environ["TEST_DAY2_ID"] = "aud_test_day2"
    
    trigger_time = datetime(2026, 4, 8, 10, 0, 0, tzinfo=ZoneInfo("America/New_York"))
    
    # Should raise ValueError
    with pytest.raises(ValueError, match="already exists with 2 active send"):
        service.create_campaign(
            week_number=0,
            template_dir="email_tools/templates/20260408-newsletter",
            trigger_time=trigger_time,
            test_mode=True,
        )


@patch('email_tools.warmup.broadcast_service.psycopg')
def test_create_campaign_overrides_cancelled_campaign(mock_psycopg, tmp_path: Path):
    """Test that creating a campaign overrides a cancelled one with updated template."""
    # Setup mock database
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_psycopg.connect.return_value.__enter__.return_value = mock_conn
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    
    # Mock no active sends (cancelled campaign can be overridden)
    mock_cursor.fetchone.side_effect = [
        {"active_count": 0},  # First query: no active sends
        {  # Second query: campaign upsert returns updated campaign
            "campaign_id": "warmup-test-20260408",
            "week_number": 0,
            "status": "scheduled",
            "template_dir": "email_tools/templates/20260408-newsletter",
        }
    ]
    
    service = BroadcastService(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        resend_api_key="test_api_key"
    )
    
    # Set test environment variables
    import os
    os.environ["TEST_DAY1_ID"] = "aud_test_day1"
    os.environ["TEST_DAY2_ID"] = "aud_test_day2"
    
    trigger_time = datetime(2026, 4, 8, 10, 0, 0, tzinfo=ZoneInfo("America/New_York"))
    
    # Should succeed and override the cancelled campaign
    result = service.create_campaign(
        week_number=0,
        template_dir="email_tools/templates/20260408-newsletter",
        trigger_time=trigger_time,
        test_mode=True,
    )
    
    assert result["campaign_id"] == "warmup-test-20260408"
    assert result["template_dir"] == "email_tools/templates/20260408-newsletter"
    
    # Verify that old sends were deleted
    delete_calls = [call for call in mock_cursor.execute.call_args_list if "DELETE FROM broadcast_sends" in str(call)]
    assert len(delete_calls) == 1
    
    # Verify campaign INSERT with ON CONFLICT DO UPDATE was called to update all fields
    campaign_insert_calls = [call for call in mock_cursor.execute.call_args_list 
                             if "INSERT INTO broadcast_campaigns" in str(call) 
                             and "ON CONFLICT" in str(call)]
    assert len(campaign_insert_calls) == 1
    assert "template_dir = EXCLUDED.template_dir" in str(campaign_insert_calls[0])
