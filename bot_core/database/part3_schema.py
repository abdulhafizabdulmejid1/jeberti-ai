"""
JEBERTI AI — Part 3 Student, Teacher, Registration & Bot-Users Schema (SQLite + FTS5)

Builds cleanly on Part 2 (`knowledge_schema.py`) without deleting any historical records:
- Preserves original printed names alongside corrected display names.
- Strictly separates restricted PII metadata (NO raw Fayda IDs or mothers' names exposed).
- Strictly separates BOTH teachers named Tagese (TCH-001 vs TCH-002).
- Strictly keeps Salama (TCH-009) and Salamawit (TCH-010) unmerged until verified.
- Tracks bot users (/start) and admin mode (admin vs user) for owner 6666443909.
"""

from __future__ import annotations

import sqlite3

PART3_SCHEMA_SQL = """
-- Extend students cleanly via separate registration & enhanced profile tables (zero data loss)
CREATE TABLE IF NOT EXISTS student_registration_records (
    registration_id TEXT PRIMARY KEY,   -- 'REG-001'..'REG-068'
    student_id TEXT NOT NULL UNIQUE,
    class_name TEXT NOT NULL DEFAULT 'Grade 8',
    school_name TEXT NOT NULL DEFAULT 'Aljeberti School, Halaba Qulito',
    registration_status TEXT DEFAULT 'REGISTERED_ROSTER',
    original_registered_name TEXT NOT NULL,
    corrected_display_name TEXT DEFAULT '',
    name_correction_status TEXT NOT NULL DEFAULT 'NO_CORRECTION', -- 'CORRECTED'|'PRESERVED_AS_SUPPLIED'|'UNRESOLVED'|'NEEDS_VERIFICATION'|'CORRECTION_PENDING_EXACT_SPELLING'|'NO_CORRECTION'
    confirmed_gender TEXT DEFAULT '',
    roster_gender TEXT DEFAULT '',
    reported_note_gender TEXT DEFAULT '',
    gender_conflict INTEGER NOT NULL DEFAULT 0,
    age INTEGER,
    enrollment_type TEXT DEFAULT 'Regular',
    literacy_status TEXT DEFAULT '',
    residence TEXT DEFAULT 'Urban',
    source_id TEXT DEFAULT '',
    source_row INTEGER,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE
);

-- Structured student trait / note entries with explicit public safety policy
CREATE TABLE IF NOT EXISTS student_profile_facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    fact_category TEXT NOT NULL,        -- 'trait'|'academic'|'role'|'relationship'|'activity'|'talent'|'reported_impression'|'sensitive_held'
    fact_text TEXT NOT NULL,
    classification TEXT NOT NULL,       -- 'USER_CONFIRMED'|'CONFIRMED'|'OPINION'|'UNVERIFIED'|'DISPUTED'|'HISTORICAL'
    public_share_policy TEXT NOT NULL DEFAULT 'PUBLIC_HEDGED', -- 'PUBLIC_FACT'|'PUBLIC_HEDGED'|'RESTRICTED_SENSITIVE_MINOR'
    source_ref TEXT DEFAULT '',
    source_date TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(student_id, fact_category, fact_text),
    FOREIGN KEY(student_id) REFERENCES students(student_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_spf_student ON student_profile_facts(student_id);
CREATE INDEX IF NOT EXISTS idx_spf_policy ON student_profile_facts(public_share_policy);

-- Teacher master records
CREATE TABLE IF NOT EXISTS teachers (
    teacher_id TEXT PRIMARY KEY,        -- 'TCH-001'..
    display_name TEXT NOT NULL,
    amharic_name TEXT DEFAULT '',
    role_summary TEXT DEFAULT '',
    employment_status TEXT NOT NULL DEFAULT 'UNKNOWN', -- 'CURRENT'|'FORMER'|'ON_LEAVE'|'UNKNOWN'
    is_school_leadership INTEGER NOT NULL DEFAULT 0,
    verification_status TEXT NOT NULL DEFAULT 'USER_CONFIRMED', -- 'USER_CONFIRMED'|'UNVERIFIED'|'POEM_ONLY'|'NEEDS_VERIFICATION'
    public_notes TEXT DEFAULT '',
    private_notes_held INTEGER NOT NULL DEFAULT 0,
    source_ref TEXT DEFAULT '',
    needs_review INTEGER NOT NULL DEFAULT 0,
    review_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Teacher subjects & responsibilities (1-to-many)
CREATE TABLE IF NOT EXISTS teacher_subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    teacher_id TEXT NOT NULL,
    subject_or_role TEXT NOT NULL,
    subject_aliases TEXT DEFAULT '',
    verification_status TEXT NOT NULL DEFAULT 'USER_CONFIRMED',
    notes TEXT DEFAULT '',
    UNIQUE(teacher_id, subject_or_role),
    FOREIGN KEY(teacher_id) REFERENCES teachers(teacher_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_ts_teacher ON teacher_subjects(teacher_id);

-- Explicit identity distinction / disambiguation rules (e.g., Tagese A vs B; Salama vs Salamawit)
CREATE TABLE IF NOT EXISTS teacher_identity_distinctions (
    distinction_id TEXT PRIMARY KEY,
    shared_name_key TEXT NOT NULL,
    teacher_id_a TEXT NOT NULL,
    teacher_id_b TEXT NOT NULL,
    distinction_type TEXT NOT NULL,     -- 'DISTINCT_PEOPLE'|'POSSIBLE_SAME_PERSON_UNVERIFIED'
    disambiguation_prompt TEXT NOT NULL,
    notes TEXT DEFAULT '',
    FOREIGN KEY(teacher_id_a) REFERENCES teachers(teacher_id),
    FOREIGN KEY(teacher_id_b) REFERENCES teachers(teacher_id)
);

-- Teacher public-safe FTS5 index
CREATE VIRTUAL TABLE IF NOT EXISTS teachers_fts USING fts5(
    teacher_id UNINDEXED,
    display_name,
    amharic_name,
    subjects_text,
    role_summary,
    public_notes
);

-- Bot users registry (for owner/admin /users listing & /broadcast_users)
CREATE TABLE IF NOT EXISTS bot_users (
    user_id INTEGER PRIMARY KEY,
    display_name TEXT DEFAULT '',
    username TEXT DEFAULT '',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    has_started INTEGER NOT NULL DEFAULT 0,
    total_messages INTEGER NOT NULL DEFAULT 0,
    admin_mode TEXT NOT NULL DEFAULT 'admin' -- 'admin' | 'user'
);

-- Admin broadcast draft store (supports improve / regenerate / confirm / image)
CREATE TABLE IF NOT EXISTS admin_broadcast_drafts (
    draft_id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_user_id INTEGER NOT NULL,
    original_text TEXT NOT NULL,
    improved_text TEXT NOT NULL,
    photo_file_id TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending', -- 'pending'|'sent'|'cancelled'
    created_at TEXT NOT NULL,
    sent_at TEXT DEFAULT ''
);

-- Seed migration marker
"""


def init_part3_schema(conn: sqlite3.Connection) -> None:
    """Apply idempotent Part 3 student/teacher/user-tracking migration."""
    conn.executescript(PART3_SCHEMA_SQL)
    conn.execute(
        """
        INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
        VALUES (3, 'part3_students_teachers_and_bot_users', datetime('now'))
        """
    )
    conn.commit()
