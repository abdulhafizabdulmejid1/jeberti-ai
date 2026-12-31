"""
JEBERTI AI — Part 2 Structured Knowledge Schema & Migrations (SQLite + FTS5)

Isolates public-safe searchable project knowledge from restricted PII and private DMs:
- Never stores actual Fayda IDs or mothers' names in public profiles, FTS5, or AI prompts.
- Keeps private DM exports flagged as visibility='private_dm_excluded' and outside FTS5.
- Uses a 10-value classification taxonomy matching the project governance rules.
"""

from __future__ import annotations

import sqlite3

CLASSIFICATIONS = (
    "CONFIRMED",
    "USER_CONFIRMED",
    "HISTORICAL",
    "PROPOSED",
    "OPINION",
    "JOKE",
    "UNVERIFIED",
    "DISPUTED",
    "SUPERSEDED",
    "UNKNOWN",
)

KNOWLEDGE_SCHEMA_SQL = """
-- 1. Source exports & provenance registry
CREATE TABLE IF NOT EXISTS source_exports (
    source_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    file_path_ref TEXT DEFAULT '',
    sha256 TEXT DEFAULT '',
    export_type TEXT NOT NULL,          -- 'telegram_group_html' | 'telegram_dm_html' | 'roster_image' | 'google_sheet'
    visibility_scope TEXT NOT NULL,     -- 'public_group' | 'private_dm_excluded' | 'restricted_roster' | 'authoritative_sheet'
    chat_title TEXT DEFAULT '',
    part_label TEXT DEFAULT '',
    total_records INTEGER DEFAULT 0,
    default_messages INTEGER DEFAULT 0,
    service_messages INTEGER DEFAULT 0,
    duplicates_detected INTEGER DEFAULT 0,
    date_start TEXT DEFAULT '',
    date_end TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    processed_at TEXT NOT NULL
);

-- 2. Canonical student records (PUBLIC-SAFE fields only; ZERO Fayda IDs / mothers' names)
CREATE TABLE IF NOT EXISTS students (
    student_id TEXT PRIMARY KEY,        -- 'ROS-001'..'ROS-068' or 'UNM-xxx'
    official_full_name TEXT NOT NULL,
    original_printed_name TEXT DEFAULT '',
    confirmed_amharic_name TEXT DEFAULT '',
    gender TEXT DEFAULT '',
    age INTEGER,
    enrollment_type TEXT DEFAULT '',
    literacy_status TEXT DEFAULT '',
    residence TEXT DEFAULT '',
    farewell_participant INTEGER NOT NULL DEFAULT 0,
    sheet_student_id TEXT DEFAULT '',
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    needs_review INTEGER NOT NULL DEFAULT 0,
    review_notes TEXT DEFAULT '',
    source_id TEXT DEFAULT '',
    source_row INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_students_farewell ON students(farewell_participant);
CREATE INDEX IF NOT EXISTS idx_students_sheet ON students(sheet_student_id);

-- 3. Student aliases, spelling variations & Telegram display names (never merges distinct people)
CREATE TABLE IF NOT EXISTS student_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    alias_text TEXT NOT NULL,
    alias_normalized TEXT NOT NULL,
    alias_type TEXT NOT NULL,           -- 'amharic' | 'latin_variant' | 'telegram_display' | 'nickname' | 'short_form' | 'sheet_name'
    classification TEXT NOT NULL DEFAULT 'UNVERIFIED',
    needs_confirmation INTEGER NOT NULL DEFAULT 0,
    source_ref TEXT DEFAULT '',
    UNIQUE(student_id, alias_normalized),
    FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_alias_norm ON student_aliases(alias_normalized);

-- 4. Student qualitative profiles (public-safe only)
CREATE TABLE IF NOT EXISTS student_profiles (
    student_id TEXT PRIMARY KEY,
    responsibilities_summary TEXT DEFAULT '',
    contributions_summary TEXT DEFAULT '',
    achievements_summary TEXT DEFAULT '',
    talents_interests TEXT DEFAULT '',
    historical_context TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE
);

-- 5. Strictly isolated restricted metadata (stores presence/quality flags ONLY — NO raw PII values!)
CREATE TABLE IF NOT EXISTS student_restricted_metadata (
    student_id TEXT PRIMARY KEY,
    has_mother_name INTEGER NOT NULL DEFAULT 0,
    has_fayda_id INTEGER NOT NULL DEFAULT 0,
    fayda_legibility TEXT DEFAULT 'unknown',  -- 'clear' | 'blank' | 'faint_last_digits' | 'dim_shadow' | 'not_applicable'
    has_handwritten_code INTEGER NOT NULL DEFAULT 0,
    raw_pii_stored INTEGER NOT NULL DEFAULT 0, -- Always 0 in deployable DB
    isolation_note TEXT DEFAULT 'Actual Fayda IDs, mothers names, and handwritten 6-digit codes are deliberately NOT stored in this database.',
    updated_at TEXT NOT NULL,
    FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE
);

-- 6. Field-level student information provenance
CREATE TABLE IF NOT EXISTS student_info_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    field_name TEXT NOT NULL,
    value_summary TEXT NOT NULL,
    source_id TEXT DEFAULT '',
    source_ref TEXT DEFAULT '',
    event_timestamp TEXT DEFAULT '',
    classification TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
    UNIQUE(student_id, field_name, source_ref),
    FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE
);

-- 7. Normalized archive of all processed Telegram messages across exports
CREATE TABLE IF NOT EXISTS group_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    chat_title TEXT DEFAULT '',
    msg_id INTEGER NOT NULL,
    visibility TEXT NOT NULL,           -- 'public_group' | 'private_dm_excluded'
    sender_id TEXT DEFAULT '',          -- empty when HTML export lacks numeric IDs
    sender_name TEXT DEFAULT '',
    username TEXT DEFAULT '',
    date_iso TEXT DEFAULT '',
    text_sanitized TEXT DEFAULT '',     -- phones/bank accounts/long digits redacted
    raw_redaction_count INTEGER NOT NULL DEFAULT 0,
    reply_to_msg_id INTEGER,
    forwarded_from TEXT DEFAULT '',
    media_info TEXT DEFAULT '',
    poll_info TEXT DEFAULT '',
    reactions TEXT DEFAULT '',
    is_service INTEGER NOT NULL DEFAULT 0,
    is_bot INTEGER NOT NULL DEFAULT 0,
    is_automated_reply INTEGER NOT NULL DEFAULT 0,
    is_excluded_security INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT DEFAULT '',
    duplicate_of_ref TEXT DEFAULT '',
    UNIQUE(source_id, msg_id),
    FOREIGN KEY(source_id) REFERENCES source_exports(source_id)
);
CREATE INDEX IF NOT EXISTS idx_gmsg_visibility ON group_messages(visibility);
CREATE INDEX IF NOT EXISTS idx_gmsg_hash ON group_messages(content_hash);
CREATE INDEX IF NOT EXISTS idx_gmsg_date ON group_messages(date_iso);

-- 8. Classified knowledge items (10-class taxonomy)
CREATE TABLE IF NOT EXISTS knowledge_items (
    item_id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    subject TEXT NOT NULL,
    content TEXT NOT NULL,
    classification TEXT NOT NULL,       -- CONFIRMED|USER_CONFIRMED|HISTORICAL|PROPOSED|OPINION|JOKE|UNVERIFIED|DISPUTED|SUPERSEDED|UNKNOWN
    visibility TEXT NOT NULL DEFAULT 'public_safe', -- 'public_safe' | 'admin_review_only'
    source_id TEXT DEFAULT '',
    source_ref TEXT DEFAULT '',
    source_date TEXT DEFAULT '',
    provider TEXT DEFAULT '',
    superseded_by TEXT DEFAULT '',
    tags TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ki_class ON knowledge_items(classification);
CREATE INDEX IF NOT EXISTS idx_ki_vis ON knowledge_items(visibility);

-- 9. Structured farewell decisions log
CREATE TABLE IF NOT EXISTS farewell_decisions (
    decision_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    decision_text TEXT NOT NULL,
    classification TEXT NOT NULL,
    vote_summary TEXT DEFAULT '',
    effective_date TEXT DEFAULT '',
    superseded_by TEXT DEFAULT '',
    source_id TEXT DEFAULT '',
    source_ref TEXT DEFAULT '',
    owner_note TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

-- 10. Official / bot / pinned announcements
CREATE TABLE IF NOT EXISTS announcements (
    announcement_id TEXT PRIMARY KEY,
    msg_id INTEGER,
    date_iso TEXT DEFAULT '',
    sender_name TEXT DEFAULT '',
    category TEXT DEFAULT 'general',
    title TEXT NOT NULL,
    body_sanitized TEXT NOT NULL,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    classification TEXT NOT NULL,
    source_id TEXT DEFAULT '',
    source_ref TEXT DEFAULT ''
);

-- 11. Project & community events timeline
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    event_date TEXT DEFAULT '',
    event_type TEXT NOT NULL,           -- 'meeting' | 'election' | 'payment_report' | 'policy' | 'incident' | 'school' | 'milestone' | 'poll'
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'public_safe',
    classification TEXT NOT NULL,
    source_id TEXT DEFAULT '',
    source_ref TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_events_date ON events(event_date);

-- 12. Committee responsibilities & role history
CREATE TABLE IF NOT EXISTS responsibilities (
    responsibility_id TEXT PRIMARY KEY,
    role_name TEXT NOT NULL,
    student_id TEXT DEFAULT '',
    assignee_name TEXT NOT NULL,
    role_status TEXT NOT NULL,          -- 'ACTIVE' | 'FORMER_RESIGNED' | 'DECLINED' | 'PROPOSED' | 'VACANT' | 'UNCONFIRMED'
    assigned_date TEXT DEFAULT '',
    ended_date TEXT DEFAULT '',
    vote_summary TEXT DEFAULT '',
    classification TEXT NOT NULL,
    source_ref TEXT DEFAULT '',
    notes TEXT DEFAULT ''
);

-- 13. Data corrections & unresolved spelling / anomaly tracker
CREATE TABLE IF NOT EXISTS data_corrections (
    correction_id TEXT PRIMARY KEY,
    target_table TEXT NOT NULL,
    target_id TEXT NOT NULL,
    field_name TEXT NOT NULL,
    original_value TEXT DEFAULT '',
    proposed_value TEXT DEFAULT '',
    issue_type TEXT NOT NULL,           -- 'spelling_variant' | 'missing_space' | 'gender_anomaly' | 'literacy_anomaly' | 'identity_check' | 'possible_sibling' | 'missing_fayda' | 'faint_fayda' | 'data_conflict'
    reason TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING_REVIEW', -- 'PENDING_REVIEW' | 'APPROVED' | 'REJECTED'
    source_ref TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_corr_status ON data_corrections(status);

-- 14. Verification & audit history
CREATE TABLE IF NOT EXISTS verification_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    previous_status TEXT DEFAULT '',
    new_status TEXT NOT NULL,
    verified_by TEXT NOT NULL,
    reason TEXT DEFAULT '',
    verified_at TEXT NOT NULL
);

-- Public-safe FTS5 search indexes (ONLY public_safe / public_group rows!)
CREATE VIRTUAL TABLE IF NOT EXISTS students_fts USING fts5(
    student_id UNINDEXED,
    official_full_name,
    confirmed_amharic_name,
    aliases_text,
    review_notes
);

CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
    item_id UNINDEXED,
    category,
    subject,
    content,
    tags
);

CREATE VIRTUAL TABLE IF NOT EXISTS group_messages_fts USING fts5(
    source_id UNINDEXED,
    msg_id UNINDEXED,
    sender_name,
    text_sanitized,
    poll_info
);

-- Schema version tracking
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);
"""


def init_knowledge_schema(conn: sqlite3.Connection) -> None:
    """Apply idempotent Part 2 knowledge schema migration."""
    conn.executescript(KNOWLEDGE_SCHEMA_SQL)
    conn.execute(
        """
        INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
        VALUES (2, 'part2_structured_knowledge_and_roster', datetime('now'))
        """
    )
    conn.commit()
