from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - postgres dependencies optional in local tests
    psycopg = None
    dict_row = None


SQLITE_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS warmup_runs (
        run_id TEXT PRIMARY KEY,
        sender_email TEXT NOT NULL,
        reply_to TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'running',
        pause_reason TEXT,
        schedule_start_date TEXT,
        config_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS warmup_recipients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL UNIQUE,
        name TEXT,
        company TEXT,
        source_json TEXT NOT NULL,
        source_order INTEGER NOT NULL,
        engagement_tier INTEGER NOT NULL DEFAULT 4,
        suppressed INTEGER NOT NULL DEFAULT 0,
        suppression_reason TEXT,
        imported_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS warmup_assignments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        recipient_id INTEGER NOT NULL,
        planned_date TEXT NOT NULL,
        day_number INTEGER NOT NULL,
        template_key TEXT NOT NULL,
        template_dir TEXT NOT NULL,
        assignment_status TEXT NOT NULL DEFAULT 'assigned',
        attempt_count INTEGER NOT NULL DEFAULT 0,
        assigned_at TEXT NOT NULL,
        last_attempt_at TEXT,
        sent_at TEXT,
        resend_message_id TEXT,
        skip_reason TEXT,
        last_error TEXT,
        UNIQUE(run_id, recipient_id),
        FOREIGN KEY(recipient_id) REFERENCES warmup_recipients(id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_warmup_assignments_date_status
    ON warmup_assignments(run_id, planned_date, assignment_status)
    """,
    """
    CREATE TABLE IF NOT EXISTS warmup_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        resend_message_id TEXT,
        recipient_email TEXT,
        occurred_at TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        recorded_at TEXT NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_warmup_events_type_time
    ON warmup_events(run_id, event_type, occurred_at)
    """,
]

POSTGRES_SCHEMA = [
    """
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
    )
    """,
    """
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
    )
    """,
    """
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
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_warmup_assignments_date_status
    ON warmup_assignments(run_id, planned_date, assignment_status)
    """,
    """
    CREATE TABLE IF NOT EXISTS warmup_events (
        id BIGSERIAL PRIMARY KEY,
        run_id TEXT NOT NULL,
        event_type TEXT NOT NULL,
        resend_message_id TEXT,
        recipient_email TEXT,
        occurred_at TIMESTAMPTZ NOT NULL,
        payload_json TEXT NOT NULL,
        recorded_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_warmup_events_type_time
    ON warmup_events(run_id, event_type, occurred_at)
    """,
]


class WarmupDatabase:
    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or os.environ.get("DATABASE_URL") or os.environ.get("NEON_DATABASE_URL") or "sqlite:///:memory:"
        self.is_sqlite = self.database_url.startswith("sqlite://")
        self.connection = self._connect()
        self.migrate()

    def _connect(self):
        if self.is_sqlite:
            sqlite_target = self.database_url.replace("sqlite:///", "", 1) or ":memory:"
            if sqlite_target != ":memory:":
                Path(sqlite_target).parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(sqlite_target)
            connection.row_factory = sqlite3.Row
            return connection
        if psycopg is None:
            raise RuntimeError("psycopg is required for Postgres/Neon connections")
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def close(self) -> None:
        self.connection.close()

    def _convert_query(self, query: str) -> str:
        return query if self.is_sqlite else query.replace("?", "%s")

    def _normalize_value(self, value: Any) -> Any:
        if self.is_sqlite and isinstance(value, bool):
            return int(value)
        if self.is_sqlite and isinstance(value, datetime):
            return value.astimezone(timezone.utc).isoformat()
        return value

    def _normalize_params(self, params: Sequence[Any] | None) -> list[Any]:
        if not params:
            return []
        return [self._normalize_value(value) for value in params]

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        cursor = self.connection.cursor()
        try:
            yield cursor
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def execute(self, query: str, params: Sequence[Any] | None = None) -> None:
        with self.transaction() as cursor:
            cursor.execute(self._convert_query(query), self._normalize_params(params))

    def fetchone(self, query: str, params: Sequence[Any] | None = None) -> dict[str, Any] | None:
        cursor = self.connection.cursor()
        try:
            cursor.execute(self._convert_query(query), self._normalize_params(params))
            row = cursor.fetchone()
            return self._row_to_dict(row)
        finally:
            cursor.close()

    def fetchall(self, query: str, params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        cursor = self.connection.cursor()
        try:
            cursor.execute(self._convert_query(query), self._normalize_params(params))
            return [self._row_to_dict(row) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def migrate(self) -> None:
        schema = SQLITE_SCHEMA if self.is_sqlite else POSTGRES_SCHEMA
        with self.transaction() as cursor:
            for statement in schema:
                cursor.execute(statement)
        self._apply_column_migrations()

    def _apply_column_migrations(self) -> None:
        """Add columns introduced after initial schema without dropping existing data."""
        if self.is_sqlite:
            try:
                self.execute(
                    "ALTER TABLE warmup_recipients ADD COLUMN engagement_tier INTEGER NOT NULL DEFAULT 4"
                )
            except Exception as exc:
                if "duplicate column" not in str(exc).lower():
                    raise
            try:
                self.execute("ALTER TABLE warmup_runs ADD COLUMN schedule_start_date TEXT")
            except Exception as exc:
                if "duplicate column" not in str(exc).lower():
                    raise
        else:
            self.execute(
                "ALTER TABLE warmup_recipients ADD COLUMN IF NOT EXISTS engagement_tier INTEGER NOT NULL DEFAULT 4"
            )
            self.execute(
                "ALTER TABLE warmup_runs ADD COLUMN IF NOT EXISTS schedule_start_date DATE"
            )

    def _row_to_dict(self, row: Any) -> dict[str, Any] | None:
        if row is None:
            return None
        if isinstance(row, sqlite3.Row):
            return dict(row)
        if isinstance(row, dict):
            return row
        if hasattr(row, "_mapping"):
            return dict(row._mapping)
        return dict(row)

    def upsert_run(
        self,
        *,
        run_id: str,
        sender_email: str,
        reply_to: str,
        config_json: str,
        status: str = "running",
        pause_reason: str | None = None,
        schedule_start_date: date | str | None = None,
    ) -> None:
        now = utcnow()
        normalized_start_date = schedule_start_date.isoformat() if hasattr(schedule_start_date, "isoformat") else schedule_start_date
        existing = self.fetchone("SELECT run_id, schedule_start_date FROM warmup_runs WHERE run_id = ?", [run_id])
        if existing:
            self.execute(
                "UPDATE warmup_runs SET sender_email = ?, reply_to = ?, config_json = ?, status = ?, pause_reason = ?, schedule_start_date = ?, updated_at = ? WHERE run_id = ?",
                [sender_email, reply_to, config_json, status, pause_reason, normalized_start_date or existing.get("schedule_start_date"), now, run_id],
            )
            return
        self.execute(
            "INSERT INTO warmup_runs (run_id, sender_email, reply_to, status, pause_reason, schedule_start_date, config_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [run_id, sender_email, reply_to, status, pause_reason, normalized_start_date, config_json, now, now],
        )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.fetchone("SELECT * FROM warmup_runs WHERE run_id = ?", [run_id])

    def set_run_status(self, run_id: str, status: str, pause_reason: str | None = None) -> None:
        self.execute(
            "UPDATE warmup_runs SET status = ?, pause_reason = ?, updated_at = ? WHERE run_id = ?",
            [status, pause_reason, utcnow(), run_id],
        )

    def set_run_schedule_start_date(self, run_id: str, schedule_start_date: date) -> None:
        self.execute(
            "UPDATE warmup_runs SET schedule_start_date = ?, updated_at = ? WHERE run_id = ?",
            [schedule_start_date.isoformat(), utcnow(), run_id],
        )

    def upsert_recipient(self, *, email: str, name: str | None, company: str | None, source_json: str, source_order: int, engagement_tier: int = 4, suppressed: bool, suppression_reason: str | None) -> tuple[str, int]:
        existing = self.fetchone("SELECT id FROM warmup_recipients WHERE email = ?", [email])
        if existing:
            self.execute(
                "UPDATE warmup_recipients SET name = ?, company = ?, source_json = ?, source_order = ?, engagement_tier = ?, suppressed = ?, suppression_reason = ?, imported_at = ? WHERE id = ?",
                [name, company, source_json, source_order, engagement_tier, suppressed, suppression_reason, utcnow(), existing["id"]],
            )
            return "updated", int(existing["id"])
        self.execute(
            "INSERT INTO warmup_recipients (email, name, company, source_json, source_order, engagement_tier, suppressed, suppression_reason, imported_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [email, name, company, source_json, source_order, engagement_tier, suppressed, suppression_reason, utcnow()],
        )
        created = self.fetchone("SELECT id FROM warmup_recipients WHERE email = ?", [email])
        return "inserted", int(created["id"])

    def suppress_recipient(self, email: str, reason: str) -> None:
        self.execute(
            "UPDATE warmup_recipients SET suppressed = ?, suppression_reason = ? WHERE email = ?",
            [True, reason, email],
        )

    def get_recipient_counts(self) -> dict[str, int]:
        total = self.fetchone("SELECT COUNT(*) AS count FROM warmup_recipients") or {"count": 0}
        suppressed = self.fetchone("SELECT COUNT(*) AS count FROM warmup_recipients WHERE suppressed = ?", [True]) or {"count": 0}
        available = self.fetchone("SELECT COUNT(*) AS count FROM warmup_recipients WHERE suppressed = ?", [False]) or {"count": 0}
        return {"total": int(total["count"]), "suppressed": int(suppressed["count"]), "available": int(available["count"])}

    def get_unassigned_recipients(self, run_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        query = """
        SELECT r.*
        FROM warmup_recipients AS r
        WHERE r.suppressed = ?
          AND NOT EXISTS (
              SELECT 1 FROM warmup_assignments AS a WHERE a.run_id = ? AND a.recipient_id = r.id
          )
        ORDER BY r.engagement_tier ASC, r.source_order ASC, r.email ASC
        """
        params: list[Any] = [False, run_id]
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        return self.fetchall(query, params)

    def get_assignment_counts_by_date(self, run_id: str) -> dict[str, int]:
        rows = self.fetchall("SELECT planned_date, COUNT(*) AS count FROM warmup_assignments WHERE run_id = ? GROUP BY planned_date", [run_id])
        return {str(row["planned_date"]): int(row["count"]) for row in rows}

    def create_assignment(self, *, run_id: str, recipient_id: int, planned_date: str, day_number: int, template_key: str, template_dir: str) -> None:
        self.execute(
            "INSERT INTO warmup_assignments (run_id, recipient_id, planned_date, day_number, template_key, template_dir, assigned_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [run_id, recipient_id, planned_date, day_number, template_key, template_dir, utcnow()],
        )

    def update_pending_assignment_templates(self, *, run_id: str, planned_date: str, template_key: str, template_dir: str) -> int:
        with self.transaction() as cursor:
            cursor.execute(
                self._convert_query(
                    "UPDATE warmup_assignments SET template_key = ?, template_dir = ? WHERE run_id = ? AND planned_date = ? AND assignment_status = 'assigned' AND (template_key <> ? OR template_dir <> ?)"
                ),
                self._normalize_params([template_key, template_dir, run_id, planned_date, template_key, template_dir]),
            )
            return int(cursor.rowcount or 0)

    def reserve_assignments(self, *, run_id: str, planned_date: str, limit: int, attempt_time: datetime | None = None) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        reserved_at = attempt_time or utcnow()
        with self.transaction() as cursor:
            cursor.execute(
                self._convert_query("SELECT id FROM warmup_assignments WHERE run_id = ? AND planned_date = ? AND assignment_status = 'assigned' ORDER BY id ASC LIMIT ?"),
                self._normalize_params([run_id, planned_date, limit]),
            )
            ids = [row[0] if not isinstance(row, (sqlite3.Row, dict)) else row["id"] for row in cursor.fetchall()]
            if not ids:
                return []
            placeholders = ", ".join(["?"] * len(ids))
            cursor.execute(
                self._convert_query(f"UPDATE warmup_assignments SET assignment_status = 'sending', attempt_count = attempt_count + 1, last_attempt_at = ? WHERE id IN ({placeholders})"),
                self._normalize_params([reserved_at, *ids]),
            )
        return self.fetchall(
            f"SELECT a.*, r.email, r.name, r.company, r.source_json FROM warmup_assignments AS a JOIN warmup_recipients AS r ON r.id = a.recipient_id WHERE a.id IN ({', '.join(['?'] * len(ids))}) ORDER BY a.id ASC",
            ids,
        )

    def release_assignment(self, assignment_id: int, error_message: str) -> None:
        self.execute("UPDATE warmup_assignments SET assignment_status = 'assigned', last_error = ? WHERE id = ?", [error_message, assignment_id])

    def mark_assignment_sent(self, assignment_id: int, resend_message_id: str | None, sent_at: datetime | None = None) -> None:
        self.execute(
            "UPDATE warmup_assignments SET assignment_status = 'sent', resend_message_id = ?, sent_at = ?, last_error = NULL WHERE id = ?",
            [resend_message_id, sent_at or utcnow(), assignment_id],
        )

    def get_sent_count_for_date(self, run_id: str, planned_date: str) -> int:
        row = self.fetchone(
            "SELECT COUNT(*) AS count FROM warmup_assignments WHERE run_id = ? AND planned_date = ? AND assignment_status IN ('sent', 'sending')",
            [run_id, planned_date],
        )
        return int(row["count"]) if row else 0

    def get_sent_count_for_window(self, run_id: str, start_time: datetime, end_time: datetime) -> int:
        row = self.fetchone(
            "SELECT COUNT(*) AS count FROM warmup_assignments WHERE run_id = ? AND assignment_status IN ('sent', 'sending') AND COALESCE(sent_at, last_attempt_at) >= ? AND COALESCE(sent_at, last_attempt_at) < ?",
            [run_id, start_time, end_time],
        )
        return int(row["count"]) if row else 0

    def get_total_sent_count(self, run_id: str) -> int:
        row = self.fetchone("SELECT COUNT(*) AS count FROM warmup_assignments WHERE run_id = ? AND assignment_status = 'sent'", [run_id])
        return int(row["count"]) if row else 0

    def get_total_sent_count_since(self, run_id: str, since: datetime) -> int:
        row = self.fetchone(
            "SELECT COUNT(*) AS count FROM warmup_assignments WHERE run_id = ? AND assignment_status = 'sent' AND sent_at >= ?",
            [run_id, since],
        )
        return int(row["count"]) if row else 0

    def get_total_assigned_count(self, run_id: str) -> int:
        row = self.fetchone("SELECT COUNT(*) AS count FROM warmup_assignments WHERE run_id = ?", [run_id])
        return int(row["count"]) if row else 0

    def get_next_pending_assignment_date(self, run_id: str) -> str | None:
        row = self.fetchone(
            "SELECT planned_date FROM warmup_assignments WHERE run_id = ? AND assignment_status = 'assigned' ORDER BY planned_date ASC, id ASC LIMIT 1",
            [run_id],
        )
        return str(row["planned_date"]) if row else None

    def list_events(self, run_id: str, event_types: Iterable[str], since: datetime) -> list[dict[str, Any]]:
        event_type_list = list(event_types)
        if not event_type_list:
            return []
        placeholders = ", ".join(["?"] * len(event_type_list))
        return self.fetchall(
            f"SELECT * FROM warmup_events WHERE run_id = ? AND event_type IN ({placeholders}) AND occurred_at >= ?",
            [run_id, *event_type_list, since],
        )

    def record_event(self, *, run_id: str, event_type: str, resend_message_id: str | None, recipient_email: str | None, occurred_at: datetime, payload: dict[str, Any]) -> bool:
        existing = self.fetchone(
            "SELECT id FROM warmup_events WHERE run_id = ? AND event_type = ? AND COALESCE(resend_message_id, '') = COALESCE(?, '') AND COALESCE(recipient_email, '') = COALESCE(?, '') AND occurred_at = ?",
            [run_id, event_type, resend_message_id, recipient_email, occurred_at],
        )
        if existing:
            return False
        self.execute(
            "INSERT INTO warmup_events (run_id, event_type, resend_message_id, recipient_email, occurred_at, payload_json, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [run_id, event_type, resend_message_id, recipient_email, occurred_at, json.dumps(payload, sort_keys=True), utcnow()],
        )
        return True

    def get_recent_assignments(self, run_id: str) -> list[dict[str, Any]]:
        return self.fetchall(
            "SELECT a.*, r.email FROM warmup_assignments AS a JOIN warmup_recipients AS r ON r.id = a.recipient_id WHERE a.run_id = ? ORDER BY a.id ASC",
            [run_id],
        )

    def get_assignment_summary_by_status(self, run_id: str) -> dict[str, int]:
        rows = self.fetchall(
            "SELECT assignment_status, COUNT(*) AS count FROM warmup_assignments WHERE run_id = ? GROUP BY assignment_status",
            [run_id],
        )
        return {str(row["assignment_status"]): int(row["count"]) for row in rows}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hour_window(target_time: datetime) -> tuple[datetime, datetime]:
    window_start = target_time.replace(minute=0, second=0, microsecond=0)
    return window_start, window_start + timedelta(hours=1)
