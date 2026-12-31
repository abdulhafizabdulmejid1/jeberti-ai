"""
JEBERTI AI — Part 5 Admin Dashboard, Resumable Broadcasts & System Error Log Schema
"""

from __future__ import annotations

import sqlite3

PART5_SCHEMA_SQL = """
-- 1. Persistent resumable broadcast jobs (admin -> started bot users)
CREATE TABLE IF NOT EXISTS broadcast_jobs (
    job_id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_user_id INTEGER NOT NULL,
    message_text TEXT NOT NULL,
    photo_file_id TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft', -- 'draft'|'running'|'completed'|'cancelled'|'failed'
    total_targets INTEGER NOT NULL DEFAULT 0,
    sent_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    blocked_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT DEFAULT '',
    completed_at TEXT DEFAULT ''
);

-- 2. Per-recipient broadcast delivery ledger (resumable after restart!)
CREATE TABLE IF NOT EXISTS broadcast_recipients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    telegram_user_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', -- 'pending'|'sent'|'failed'|'blocked'
    error_text TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(job_id, telegram_user_id),
    FOREIGN KEY(job_id) REFERENCES broadcast_jobs(job_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_br_job_status ON broadcast_recipients(job_id, status);

-- 3. Sanitized system error log (NO API keys, tokens, Fayda IDs, or mothers' names!)
CREATE TABLE IF NOT EXISTS system_error_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    component TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'ERROR',
    error_category TEXT NOT NULL,
    message_sanitized TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sel_created ON system_error_logs(id DESC);
"""


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_part5_schema(conn: sqlite3.Connection) -> None:
    """Apply idempotent Part 5 migration safely without losing existing rows."""
    conn.executescript(PART5_SCHEMA_SQL)
    # Safely extend bot_users with interaction/blocked tracking columns
    try:
        _ensure_column(conn, "bot_users", "interaction_status", "TEXT NOT NULL DEFAULT 'active'")
        _ensure_column(conn, "bot_users", "is_blocked", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "bot_users", "last_error", "TEXT DEFAULT ''")
    except Exception:
        pass
    conn.execute(
        """
        INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
        VALUES (5, 'part5_admin_broadcasts_and_error_logs', datetime('now'))
        """
    )
    conn.commit()
