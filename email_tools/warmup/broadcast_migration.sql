-- Broadcast campaign tracking for final 4-week warmup
-- This tracks Resend Broadcast sends to audience segments

CREATE TABLE IF NOT EXISTS broadcast_campaigns (
    campaign_id TEXT PRIMARY KEY,
    week_number INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled', -- scheduled, running, completed, failed
    scheduled_day1_at TIMESTAMPTZ NOT NULL,
    scheduled_day2_at TIMESTAMPTZ NOT NULL,
    day1_audience_id TEXT NOT NULL,
    day2_audience_id TEXT NOT NULL,
    template_dir TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_broadcast_campaigns_week
ON broadcast_campaigns(week_number, status);

CREATE TABLE IF NOT EXISTS broadcast_sends (
    send_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES broadcast_campaigns(campaign_id),
    day_number INTEGER NOT NULL, -- 1 or 2
    audience_id TEXT NOT NULL,
    audience_name TEXT,
    template_dir TEXT NOT NULL,
    subject TEXT,
    status TEXT NOT NULL DEFAULT 'pending', -- pending, sending, sent, failed
    scheduled_at TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    resend_broadcast_id TEXT,
    total_recipients INTEGER,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_broadcast_sends_campaign_day
ON broadcast_sends(campaign_id, day_number);

CREATE INDEX IF NOT EXISTS idx_broadcast_sends_scheduled
ON broadcast_sends(scheduled_at, status);

CREATE TABLE IF NOT EXISTS broadcast_events (
    id BIGSERIAL PRIMARY KEY,
    send_id TEXT,
    event_type TEXT NOT NULL, -- bounced, complained, unsubscribed, delivered, opened, clicked
    resend_email_id TEXT,
    recipient_email TEXT,
    bounce_type TEXT, -- hard, soft (for bounced events)
    occurred_at TIMESTAMPTZ NOT NULL,
    payload_json TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_broadcast_events_send
ON broadcast_events(send_id, event_type);

CREATE INDEX IF NOT EXISTS idx_broadcast_events_email
ON broadcast_events(recipient_email, event_type);

CREATE INDEX IF NOT EXISTS idx_broadcast_events_type_time
ON broadcast_events(event_type, occurred_at);
