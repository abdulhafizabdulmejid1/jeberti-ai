"""
JEBERTI AI — Part 4 Payment Security, Trusted Student-Telegram Links & Notification Queue Schema
"""

from __future__ import annotations

import sqlite3

PART4_SCHEMA_SQL = """
-- 1. Trusted Telegram user_id <-> student_id identity mapping (admin-verified ONLY)
--    NEVER authorizes payment access using display name alone!
CREATE TABLE IF NOT EXISTS student_telegram_links (
    telegram_user_id INTEGER PRIMARY KEY,
    student_id TEXT NOT NULL,           -- e.g. 'ROS-002'
    sheet_full_name TEXT NOT NULL,      -- exact Amharic name on 'ዋና ማጠቃለያ'
    verified_by_admin_id INTEGER NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'VERIFIED', -- 'VERIFIED' | 'REVOKED'
    verified_at TEXT NOT NULL,
    revoked_at TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    FOREIGN KEY(student_id) REFERENCES students(student_id)
);
CREATE INDEX IF NOT EXISTS idx_stl_student ON student_telegram_links(student_id);

-- 2. Persistent private & group payment notification delivery queue (restart-safe!)
CREATE TABLE IF NOT EXISTS notification_delivery_queue (
    delivery_id TEXT PRIMARY KEY,       -- deterministic key: '<channel>:<payment_id>:<target_id>'
    payment_id TEXT NOT NULL,
    channel TEXT NOT NULL,              -- 'private_dm' | 'group_summary'
    target_chat_id TEXT NOT NULL,
    student_id TEXT DEFAULT '',
    message_text TEXT NOT NULL,
    record_hash TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending', -- 'pending'|'sent'|'retry_wait'|'failed'|'skipped'|'flagged_edit'
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    next_retry_at TEXT DEFAULT '',
    telegram_message_id INTEGER,
    last_error TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ndq_status ON notification_delivery_queue(status, next_retry_at);

-- 3. Privacy-conscious payment & access audit log (NO Fayda IDs, NO mothers' names, NO raw TXN refs!)
CREATE TABLE IF NOT EXISTS payment_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER,
    action TEXT NOT NULL,               -- 'self_lookup'|'admin_lookup'|'unauthorized_denied'|'group_lookup_redirected'|'link_verified'|'link_revoked'|'notify_sent'|'notify_retry'|'notify_failed'|'payment_rejected'|'edit_flagged'
    target_ref TEXT DEFAULT '',         -- student_id or payment_id only
    outcome TEXT NOT NULL,              -- 'allowed'|'denied'|'sent'|'skipped'|'flagged'|'error'
    detail TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pal_action ON payment_audit_log(action, id);
"""


def init_part4_schema(conn: sqlite3.Connection) -> None:
    """Apply idempotent Part 4 migration."""
    conn.executescript(PART4_SCHEMA_SQL)
    conn.execute(
        """
        INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
        VALUES (4, 'part4_trusted_links_and_payment_queue', datetime('now'))
        """
    )
    conn.commit()
