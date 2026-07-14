-- Warm-up campaign state for Neon/Postgres.
-- Apply in Neon if you want to provision the schema outside the Python app.

CREATE TABLE IF NOT EXISTS warmup_runs (
    run_id TEXT PRIMARY KEY,
    sender_email TEXT NOT NULL,
    reply_to TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    pause_reason TEXT,
    schedule_start_date DATE,
    config_json TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

ALTER TABLE warmup_runs ADD COLUMN IF NOT EXISTS schedule_start_date DATE;

CREATE TABLE IF NOT EXISTS warmup_recipients (
    id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT,
    company TEXT,
    source_json TEXT NOT NULL,
    source_order INTEGER NOT NULL,
    engagement_tier INTEGER NOT NULL DEFAULT 4,
    suppressed BOOLEAN NOT NULL DEFAULT FALSE,
    suppression_reason TEXT,
    imported_at TIMESTAMPTZ NOT NULL
);

-- Idempotent backfill for databases created before engagement_tier was added.
ALTER TABLE warmup_recipients ADD COLUMN IF NOT EXISTS engagement_tier INTEGER NOT NULL DEFAULT 4;

CREATE TABLE IF NOT EXISTS warmup_assignments (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL,
    recipient_id BIGINT NOT NULL REFERENCES warmup_recipients(id),
    planned_date DATE NOT NULL,
    day_number INTEGER NOT NULL,
    template_key TEXT NOT NULL,
    template_dir TEXT NOT NULL,
    assignment_status TEXT NOT NULL DEFAULT 'assigned',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    assigned_at TIMESTAMPTZ NOT NULL,
    last_attempt_at TIMESTAMPTZ,
    sent_at TIMESTAMPTZ,
    resend_message_id TEXT,
    skip_reason TEXT,
    last_error TEXT,
    UNIQUE(run_id, recipient_id)
);

CREATE INDEX IF NOT EXISTS idx_warmup_assignments_date_status
ON warmup_assignments(run_id, planned_date, assignment_status);

CREATE TABLE IF NOT EXISTS warmup_events (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    resend_message_id TEXT,
    recipient_email TEXT,
    occurred_at TIMESTAMPTZ NOT NULL,
    payload_json TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_warmup_events_type_time
ON warmup_events(run_id, event_type, occurred_at);
