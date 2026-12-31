"""
JEBERTI AI — Part 2 Repair Migration (v6)
Safely extends bot_users, broadcast_jobs, broadcast_recipients and adds registered_groups
WITHOUT losing or destroying any existing records.
"""

from __future__ import annotations

import sqlite3


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


PART6_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS registered_groups (
    chat_id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    username TEXT DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    bot_is_admin INTEGER NOT NULL DEFAULT 1,
    can_send_messages INTEGER NOT NULL DEFAULT 1,
    added_by_admin_id INTEGER DEFAULT 0,
    updated_at TEXT NOT NULL
);
"""


def init_part6_schema(conn: sqlite3.Connection) -> None:
    """Apply idempotent v6 migration preserving all existing user & broadcast records."""
    conn.executescript(PART6_SCHEMA_SQL)

    # Extend bot_users with full private-message delivery & start-tracking metadata
    _ensure_column(conn, "bot_users", "first_name", "TEXT DEFAULT ''")
    _ensure_column(conn, "bot_users", "private_chat_id", "TEXT DEFAULT ''")
    _ensure_column(conn, "bot_users", "can_receive_pm", "INTEGER NOT NULL DEFAULT 1")
    _ensure_column(conn, "bot_users", "first_started_at", "TEXT DEFAULT ''")

    # Extend broadcast_jobs for full 4-stage AI-assisted multi-destination workflow
    _ensure_column(conn, "broadcast_jobs", "original_text", "TEXT DEFAULT ''")
    _ensure_column(conn, "broadcast_jobs", "improved_text", "TEXT DEFAULT ''")
    _ensure_column(conn, "broadcast_jobs", "workflow_stage", "TEXT NOT NULL DEFAULT 'draft_review'")
    _ensure_column(conn, "broadcast_jobs", "dest_mode", "TEXT DEFAULT ''")
    _ensure_column(conn, "broadcast_jobs", "selected_groups_json", "TEXT DEFAULT '[]'")
    _ensure_column(conn, "broadcast_jobs", "selected_users_json", "TEXT DEFAULT '[]'")
    _ensure_column(conn, "broadcast_jobs", "excluded_blocked_count", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "broadcast_jobs", "approved_at", "TEXT DEFAULT ''")
    _ensure_column(conn, "broadcast_jobs", "confirmed_at", "TEXT DEFAULT ''")

    # Extend broadcast_recipients to support BOTH groups and individual users + retry tracking
    _ensure_column(conn, "broadcast_recipients", "target_type", "TEXT NOT NULL DEFAULT 'user'")
    _ensure_column(conn, "broadcast_recipients", "target_id", "TEXT DEFAULT ''")
    _ensure_column(conn, "broadcast_recipients", "attempts", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "broadcast_recipients", "next_retry_at", "TEXT DEFAULT ''")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_br_job_type_target "
        "ON broadcast_recipients(job_id, target_type, target_id)"
    )

    # Backfill legacy rows safely (never overwrites non-empty values)
    conn.execute(
        "UPDATE broadcast_recipients SET target_id = CAST(telegram_user_id AS TEXT) "
        "WHERE target_id = '' OR target_id IS NULL"
    )
    conn.execute(
        "UPDATE bot_users SET first_started_at = first_seen_at "
        "WHERE has_started = 1 AND (first_started_at = '' OR first_started_at IS NULL)"
    )
    # Seed the primary configured group ID if absent
    conn.execute(
        """
        INSERT OR IGNORE INTO registered_groups(chat_id, title, username, is_active, bot_is_admin, can_send_messages, added_by_admin_id, updated_at)
        VALUES ('-1003979971125', 'Aljeberti Grade 8 | The Final Chapter', 'aljeberti8', 1, 1, 1, 6666443909, datetime('now'))
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
        VALUES (6, 'part6_admin_users_and_unified_broadcast', datetime('now'))
        """
    )
    conn.commit()
