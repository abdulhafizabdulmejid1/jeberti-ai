from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from bot_core.database.knowledge_schema import init_knowledge_schema
from bot_core.database.part3_schema import init_part3_schema
from bot_core.database.part4_schema import init_part4_schema
from bot_core.database.part5_schema import init_part5_schema
from bot_core.database.part6_schema import init_part6_schema
from bot_core.database.part7_schema import init_part7_schema

VALID_STATUSES = {
    "CONFIRMED",
    "HISTORICAL",
    "PROPOSED",
    "UNCONFIRMED",
    "DISPUTED",
    "SUPERSEDED",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thread-safe SQLite database with FTS5 search for facts and group messages."""

    def __init__(self, db_path: str | Path = "data/aljeberti.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")

            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS facts (
                    fact_id TEXT PRIMARY KEY,
                    subject TEXT NOT NULL,
                    info TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_ref TEXT DEFAULT '',
                    source_date TEXT DEFAULT '',
                    provider TEXT DEFAULT '',
                    approval_status TEXT DEFAULT 'pending',
                    status TEXT NOT NULL DEFAULT 'UNCONFIRMED',
                    priority INTEGER NOT NULL DEFAULT 5,
                    superseded_by TEXT DEFAULT '',
                    tags TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS fact_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fact_id TEXT NOT NULL,
                    previous_info TEXT NOT NULL,
                    previous_status TEXT NOT NULL,
                    changed_by TEXT NOT NULL,
                    reason TEXT DEFAULT '',
                    changed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    msg_id INTEGER NOT NULL,
                    chat_id TEXT DEFAULT 'aljeberti8',
                    sender_id TEXT DEFAULT '',
                    sender_name TEXT DEFAULT '',
                    username TEXT DEFAULT '',
                    date_iso TEXT DEFAULT '',
                    text TEXT DEFAULT '',
                    reply_to_msg_id INTEGER,
                    forwarded_from TEXT DEFAULT '',
                    media_info TEXT DEFAULT '',
                    poll_info TEXT DEFAULT '',
                    reactions TEXT DEFAULT '',
                    is_bot INTEGER DEFAULT 0,
                    is_service INTEGER DEFAULT 0,
                    UNIQUE(chat_id, msg_id)
                );

                CREATE TABLE IF NOT EXISTS students_snapshot (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    seq_no INTEGER,
                    student_id TEXT DEFAULT '',
                    full_name TEXT NOT NULL,
                    payment_method TEXT DEFAULT '',
                    paid_week_label TEXT DEFAULT '',
                    paid_weeks INTEGER DEFAULT 0,
                    paid_amount REAL DEFAULT 0.0,
                    remaining_amount REAL DEFAULT 0.0,
                    progress_pct REAL DEFAULT 0.0,
                    status TEXT DEFAULT '',
                    note TEXT DEFAULT '',
                    synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS payments_snapshot (
                    payment_id TEXT PRIMARY KEY,
                    student_id TEXT DEFAULT '',
                    student_name TEXT NOT NULL,
                    payment_date TEXT DEFAULT '',
                    week_label TEXT DEFAULT '',
                    method TEXT DEFAULT '',
                    amount REAL NOT NULL DEFAULT 0.0,
                    receiver_name TEXT DEFAULT '',
                    verification_status TEXT DEFAULT '',
                    verified_date TEXT DEFAULT '',
                    verified_by TEXT DEFAULT '',
                    income_account TEXT DEFAULT '',
                    note TEXT DEFAULT '',
                    record_hash TEXT DEFAULT '',
                    synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notification_log (
                    payment_id TEXT PRIMARY KEY,
                    student_name TEXT NOT NULL,
                    amount REAL NOT NULL,
                    week_label TEXT DEFAULT '',
                    record_hash TEXT DEFAULT '',
                    delivery_status TEXT NOT NULL, -- 'sent' | 'failed' | 'flagged_edit' | 'skipped'
                    telegram_message_id INTEGER,
                    attempts INTEGER DEFAULT 1,
                    last_error TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pending_questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    username TEXT DEFAULT '',
                    chat_id TEXT DEFAULT '',
                    question TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    reason TEXT DEFAULT '',
                    status TEXT DEFAULT 'open', -- 'open' | 'resolved' | 'dismissed'
                    admin_answer TEXT DEFAULT '',
                    resolved_by INTEGER,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS conversation_context (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope_key TEXT NOT NULL, -- 'user:<id>' or 'group:<chat_id>'
                    role TEXT NOT NULL,      -- 'user' | 'assistant'
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_ctx_scope ON conversation_context(scope_key, id);

                CREATE TABLE IF NOT EXISTS runtime_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS import_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_file TEXT NOT NULL,
                    total_found INTEGER DEFAULT 0,
                    imported INTEGER DEFAULT 0,
                    missing_content INTEGER DEFAULT 0,
                    unsupported_types INTEGER DEFAULT 0,
                    duplicates INTEGER DEFAULT 0,
                    errors INTEGER DEFAULT 0,
                    report_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS processed_updates (
                    update_id INTEGER PRIMARY KEY,
                    chat_id TEXT DEFAULT '',
                    processed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS webhook_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    source TEXT DEFAULT 'apps_script',
                    event_type TEXT DEFAULT '',
                    tab_name TEXT DEFAULT '',
                    payload_summary TEXT DEFAULT '',
                    status TEXT NOT NULL, -- 'received' | 'announced' | 'skipped' | 'rejected' | 'failed'
                    error TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_webhook_status ON webhook_events(status, id);
                """
            )

            # FTS5 virtual tables (standalone content for simplicity & portability)
            cur.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
                    fact_id UNINDEXED,
                    subject,
                    info,
                    tags
                );
                """
            )
            cur.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
                    msg_id UNINDEXED,
                    sender_name,
                    text,
                    poll_info
                );
                """
            )
            init_knowledge_schema(self._conn)
            init_part3_schema(self._conn)
            init_part4_schema(self._conn)
            init_part5_schema(self._conn)
            init_part6_schema(self._conn)
            init_part7_schema(self._conn)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -------------------- Runtime State --------------------
    def set_state(self, key: str, value: Any) -> None:
        raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO runtime_state(key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, raw, utc_now_iso()),
            )
            self._conn.commit()

    def get_state(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM runtime_state WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else default

    def get_bool_state(self, key: str, default: bool = False) -> bool:
        val = self.get_state(key)
        if val is None:
            return default
        return val.strip().lower() in {"1", "true", "yes", "on"}

    # -------------------- Facts --------------------
    def upsert_fact(
        self,
        fact_id: str,
        subject: str,
        info: str,
        source_type: str,
        source_ref: str = "",
        source_date: str = "",
        provider: str = "",
        approval_status: str = "pending",
        status: str = "UNCONFIRMED",
        priority: int = 5,
        superseded_by: str = "",
        tags: str = "",
        changed_by: str = "system",
        reason: str = "",
    ) -> None:
        norm_status = status.upper() if status.upper() in VALID_STATUSES else "UNCONFIRMED"
        now = utc_now_iso()
        with self._lock:
            existing = self._conn.execute(
                "SELECT info, status FROM facts WHERE fact_id = ?", (fact_id,)
            ).fetchone()
            if existing and (existing["info"] != info or existing["status"] != norm_status):
                self._conn.execute(
                    """
                    INSERT INTO fact_history(fact_id, previous_info, previous_status, changed_by, reason, changed_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (fact_id, existing["info"], existing["status"], changed_by, reason, now),
                )

            self._conn.execute(
                """
                INSERT INTO facts(
                    fact_id, subject, info, source_type, source_ref, source_date,
                    provider, approval_status, status, priority, superseded_by, tags,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fact_id) DO UPDATE SET
                    subject=excluded.subject,
                    info=excluded.info,
                    source_type=excluded.source_type,
                    source_ref=excluded.source_ref,
                    source_date=excluded.source_date,
                    provider=excluded.provider,
                    approval_status=excluded.approval_status,
                    status=excluded.status,
                    priority=excluded.priority,
                    superseded_by=excluded.superseded_by,
                    tags=excluded.tags,
                    updated_at=excluded.updated_at
                """,
                (
                    fact_id,
                    subject,
                    info,
                    source_type,
                    source_ref,
                    source_date,
                    provider,
                    approval_status,
                    norm_status,
                    priority,
                    superseded_by,
                    tags,
                    now,
                    now,
                ),
            )
            self._conn.execute("DELETE FROM facts_fts WHERE fact_id = ?", (fact_id,))
            self._conn.execute(
                "INSERT INTO facts_fts(fact_id, subject, info, tags) VALUES (?, ?, ?, ?)",
                (fact_id, subject, info, tags),
            )
            self._conn.commit()

    def get_fact(self, fact_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM facts WHERE fact_id = ?", (fact_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_facts(self, statuses: Optional[List[str]] = None, limit: int = 200) -> List[Dict[str, Any]]:
        with self._lock:
            if statuses:
                placeholders = ",".join("?" for _ in statuses)
                rows = self._conn.execute(
                    f"SELECT * FROM facts WHERE status IN ({placeholders}) ORDER BY priority ASC, updated_at DESC LIMIT ?",
                    (*[s.upper() for s in statuses], limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM facts ORDER BY priority ASC, updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def rebuild_fts(self) -> Dict[str, int]:
        with self._lock:
            self._conn.execute("DELETE FROM facts_fts;")
            facts = self._conn.execute(
                "SELECT fact_id, subject, info, tags FROM facts"
            ).fetchall()
            self._conn.executemany(
                "INSERT INTO facts_fts(fact_id, subject, info, tags) VALUES (?, ?, ?, ?)",
                [(r["fact_id"], r["subject"], r["info"], r["tags"]) for r in facts],
            )
            self._conn.execute("DELETE FROM messages_fts;")
            msgs = self._conn.execute(
                "SELECT msg_id, sender_name, text, poll_info FROM messages WHERE is_service = 0"
            ).fetchall()
            self._conn.executemany(
                "INSERT INTO messages_fts(msg_id, sender_name, text, poll_info) VALUES (?, ?, ?, ?)",
                [(r["msg_id"], r["sender_name"], r["text"], r["poll_info"]) for r in msgs],
            )
            self._conn.commit()
            return {"facts_indexed": len(facts), "messages_indexed": len(msgs)}

    # -------------------- Messages --------------------
    def insert_messages_bulk(self, rows: List[Dict[str, Any]]) -> Dict[str, int]:
        inserted = 0
        duplicates = 0
        with self._lock:
            for r in rows:
                try:
                    cur = self._conn.execute(
                        """
                        INSERT OR IGNORE INTO messages(
                            msg_id, chat_id, sender_id, sender_name, username,
                            date_iso, text, reply_to_msg_id, forwarded_from,
                            media_info, poll_info, reactions, is_bot, is_service
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            r["msg_id"],
                            r.get("chat_id", "aljeberti8"),
                            r.get("sender_id", ""),
                            r.get("sender_name", ""),
                            r.get("username", ""),
                            r.get("date_iso", ""),
                            r.get("text", ""),
                            r.get("reply_to_msg_id"),
                            r.get("forwarded_from", ""),
                            r.get("media_info", ""),
                            r.get("poll_info", ""),
                            r.get("reactions", ""),
                            1 if r.get("is_bot") else 0,
                            1 if r.get("is_service") else 0,
                        ),
                    )
                    if cur.rowcount == 1:
                        inserted += 1
                    else:
                        duplicates += 1
                except sqlite3.Error:
                    duplicates += 1
            self._conn.commit()
        return {"inserted": inserted, "duplicates": duplicates}

    def save_import_report(self, report: Dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO import_reports(
                    source_file, total_found, imported, missing_content,
                    unsupported_types, duplicates, errors, report_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report.get("source_file", ""),
                    report.get("total_found", 0),
                    report.get("imported", 0),
                    report.get("missing_content", 0),
                    report.get("unsupported_types", 0),
                    report.get("duplicates", 0),
                    report.get("errors", 0),
                    json.dumps(report, ensure_ascii=False),
                    utc_now_iso(),
                ),
            )
            self._conn.commit()

    # -------------------- Search --------------------
    def search_facts(self, query: str, limit: int = 12) -> List[Dict[str, Any]]:
        tokens = _fts_tokens(query)
        with self._lock:
            results: Dict[str, Dict[str, Any]] = {}
            if tokens:
                match_expr = " OR ".join(f'"{t}"' for t in tokens[:10])
                try:
                    rows = self._conn.execute(
                        """
                        SELECT f.* FROM facts_fts fts
                        JOIN facts f ON f.fact_id = fts.fact_id
                        WHERE facts_fts MATCH ?
                        ORDER BY f.priority ASC, rank
                        LIMIT ?
                        """,
                        (match_expr, limit),
                    ).fetchall()
                    for r in rows:
                        results[r["fact_id"]] = dict(r)
                except sqlite3.OperationalError:
                    pass
            # Fallback LIKE matching (helps Amharic/partial words)
            if len(results) < limit and tokens:
                for tok in tokens[:5]:
                    if len(tok) < 2:
                        continue
                    rows = self._conn.execute(
                        """
                        SELECT * FROM facts
                        WHERE subject LIKE ? OR info LIKE ? OR tags LIKE ?
                        ORDER BY priority ASC
                        LIMIT ?
                        """,
                        (f"%{tok}%", f"%{tok}%", f"%{tok}%", limit),
                    ).fetchall()
                    for r in rows:
                        results.setdefault(r["fact_id"], dict(r))
            return list(results.values())[:limit]

    def search_messages(self, query: str, limit: int = 8) -> List[Dict[str, Any]]:
        tokens = _fts_tokens(query)
        if not tokens:
            return []
        with self._lock:
            results: Dict[int, Dict[str, Any]] = {}
            match_expr = " OR ".join(f'"{t}"' for t in tokens[:8])
            try:
                rows = self._conn.execute(
                    """
                    SELECT m.* FROM messages_fts fts
                    JOIN messages m ON m.msg_id = fts.msg_id
                    WHERE messages_fts MATCH ? AND m.is_service = 0 AND m.is_bot = 0
                    ORDER BY m.date_iso DESC
                    LIMIT ?
                    """,
                    (match_expr, limit),
                ).fetchall()
                for r in rows:
                    results[r["msg_id"]] = dict(r)
            except sqlite3.OperationalError:
                pass
            if len(results) < limit:
                for tok in tokens[:3]:
                    if len(tok) < 2:
                        continue
                    rows = self._conn.execute(
                        """
                        SELECT * FROM messages
                        WHERE is_service = 0 AND is_bot = 0 AND (text LIKE ? OR poll_info LIKE ?)
                        ORDER BY date_iso DESC
                        LIMIT ?
                        """,
                        (f"%{tok}%", f"%{tok}%", limit),
                    ).fetchall()
                    for r in rows:
                        results.setdefault(r["msg_id"], dict(r))
            return list(results.values())[:limit]

    # -------------------- Sheets Snapshots --------------------
    def replace_students_snapshot(self, students: List[Dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("DELETE FROM students_snapshot;")
            self._conn.executemany(
                """
                INSERT INTO students_snapshot(
                    seq_no, student_id, full_name, payment_method, paid_week_label,
                    paid_weeks, paid_amount, remaining_amount, progress_pct,
                    status, note, synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        s.get("seq_no"),
                        s.get("student_id", ""),
                        s["full_name"],
                        s.get("payment_method", ""),
                        s.get("paid_week_label", ""),
                        int(s.get("paid_weeks", 0) or 0),
                        float(s.get("paid_amount", 0.0) or 0.0),
                        float(s.get("remaining_amount", 0.0) or 0.0),
                        float(s.get("progress_pct", 0.0) or 0.0),
                        s.get("status", ""),
                        s.get("note", ""),
                        now,
                    )
                    for s in students
                ],
            )
            self._conn.commit()

    def get_students_snapshot(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM students_snapshot ORDER BY seq_no ASC, id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def replace_payments_snapshot(self, payments: List[Dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute("DELETE FROM payments_snapshot;")
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO payments_snapshot(
                    payment_id, student_id, student_name, payment_date, week_label,
                    method, amount, receiver_name, verification_status,
                    verified_date, verified_by, income_account, note, record_hash, synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        p["payment_id"],
                        p.get("student_id", ""),
                        p["student_name"],
                        p.get("payment_date", ""),
                        p.get("week_label", ""),
                        p.get("method", ""),
                        float(p.get("amount", 0.0) or 0.0),
                        p.get("receiver_name", ""),
                        p.get("verification_status", ""),
                        p.get("verified_date", ""),
                        p.get("verified_by", ""),
                        p.get("income_account", ""),
                        p.get("note", ""),
                        p.get("record_hash", ""),
                        now,
                    )
                    for p in payments
                ],
            )
            self._conn.commit()

    def get_payments_snapshot(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM payments_snapshot ORDER BY payment_date DESC, payment_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # -------------------- Notification Log (Duplicate Prevention) --------------------
    def get_notification(self, payment_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM notification_log WHERE payment_id = ?", (payment_id,)
            ).fetchone()
            return dict(row) if row else None

    def upsert_notification(
        self,
        payment_id: str,
        student_name: str,
        amount: float,
        week_label: str,
        record_hash: str,
        delivery_status: str,
        telegram_message_id: int | None = None,
        last_error: str = "",
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            existing = self._conn.execute(
                "SELECT attempts FROM notification_log WHERE payment_id = ?", (payment_id,)
            ).fetchone()
            if existing:
                attempts = existing["attempts"] + (1 if delivery_status in {"sent", "failed"} else 0)
                self._conn.execute(
                    """
                    UPDATE notification_log
                    SET student_name=?, amount=?, week_label=?, record_hash=?,
                        delivery_status=?, telegram_message_id=COALESCE(?, telegram_message_id),
                        attempts=?, last_error=?, updated_at=?
                    WHERE payment_id=?
                    """,
                    (
                        student_name,
                        amount,
                        week_label,
                        record_hash,
                        delivery_status,
                        telegram_message_id,
                        attempts,
                        last_error,
                        now,
                        payment_id,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO notification_log(
                        payment_id, student_name, amount, week_label, record_hash,
                        delivery_status, telegram_message_id, attempts, last_error,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        payment_id,
                        student_name,
                        amount,
                        week_label,
                        record_hash,
                        delivery_status,
                        telegram_message_id,
                        last_error,
                        now,
                        now,
                    ),
                )
            self._conn.commit()

    def list_notifications(self, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM notification_log WHERE delivery_status = ? ORDER BY updated_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM notification_log ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    # -------------------- Pending Questions --------------------
    def add_pending_question(
        self,
        question: str,
        category: str = "general",
        reason: str = "",
        user_id: int | None = None,
        username: str = "",
        chat_id: str = "",
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO pending_questions(
                    user_id, username, chat_id, question, category, reason, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (user_id, username, str(chat_id), question, category, reason, utc_now_iso()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def list_pending_questions(self, status: str = "open", limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM pending_questions WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def resolve_pending_question(self, qid: int, answer: str, resolved_by: int) -> bool:
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE pending_questions
                SET status='resolved', admin_answer=?, resolved_by=?, resolved_at=?
                WHERE id=?
                """,
                (answer, resolved_by, utc_now_iso(), qid),
            )
            self._conn.commit()
            return cur.rowcount == 1

    # -------------------- Processed Updates (Dedup) --------------------
    def mark_update_processed(self, update_id: int, chat_id: str = "") -> bool:
        """Returns True if update_id is new and marked; False if already processed."""
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO processed_updates(update_id, chat_id, processed_at) VALUES (?, ?, ?)",
                (int(update_id), str(chat_id), utc_now_iso()),
            )
            # Keep table compact (retain last 5,000 update IDs)
            self._conn.execute(
                """
                DELETE FROM processed_updates
                WHERE update_id NOT IN (
                    SELECT update_id FROM processed_updates ORDER BY update_id DESC LIMIT 5000
                )
                """
            )
            self._conn.commit()
            return cur.rowcount == 1

    # -------------------- Webhook Events Audit Log --------------------
    def record_webhook_event(
        self,
        event_id: str,
        source: str,
        event_type: str,
        tab_name: str,
        payload_summary: str,
        status: str,
        error: str = "",
    ) -> bool:
        """Insert or update webhook audit record. Returns True if newly inserted."""
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT OR IGNORE INTO webhook_events(
                    event_id, source, event_type, tab_name, payload_summary, status, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, source, event_type, tab_name, payload_summary[:500], status, error[:300], utc_now_iso()),
            )
            if cur.rowcount == 0:
                self._conn.execute(
                    "UPDATE webhook_events SET status=?, error=? WHERE event_id=?",
                    (status, error[:300], event_id),
                )
            self._conn.commit()
            return cur.rowcount == 1

    def list_webhook_events(self, status: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM webhook_events WHERE status = ? ORDER BY id DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM webhook_events ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    # -------------------- Conversation Context --------------------
    def add_context(self, scope_key: str, role: str, content: str, keep_last: int = 12) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO conversation_context(scope_key, role, content, created_at) VALUES (?, ?, ?, ?)",
                (scope_key, role, content[:1500], utc_now_iso()),
            )
            self._conn.execute(
                """
                DELETE FROM conversation_context
                WHERE scope_key = ? AND id NOT IN (
                    SELECT id FROM conversation_context WHERE scope_key = ? ORDER BY id DESC LIMIT ?
                )
                """,
                (scope_key, scope_key, keep_last),
            )
            self._conn.commit()

    def get_context(self, scope_key: str, limit: int = 8) -> List[Dict[str, str]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT role, content FROM conversation_context
                WHERE scope_key = ? ORDER BY id DESC LIMIT ?
                """,
                (scope_key, limit),
            ).fetchall()
            return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def prune_expired_context(self, max_age_hours: int = 12) -> int:
        from datetime import datetime, timedelta, timezone

        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max_age_hours)).isoformat(timespec="seconds")
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM conversation_context WHERE created_at < ?", (cutoff,)
            )
            self._conn.commit()
            return cur.rowcount

    # -------------------- Stats --------------------
    def get_stats(self) -> Dict[str, Any]:
        with self._lock:
            def _count(sql: str) -> int:
                return int(self._conn.execute(sql).fetchone()[0])

            return {
                "facts_total": _count("SELECT COUNT(*) FROM facts"),
                "facts_confirmed": _count("SELECT COUNT(*) FROM facts WHERE status='CONFIRMED'"),
                "facts_disputed": _count("SELECT COUNT(*) FROM facts WHERE status='DISPUTED'"),
                "facts_historical": _count("SELECT COUNT(*) FROM facts WHERE status='HISTORICAL'"),
                "facts_unconfirmed": _count("SELECT COUNT(*) FROM facts WHERE status IN ('UNCONFIRMED','PROPOSED')"),
                "messages_total": _count("SELECT COUNT(*) FROM messages"),
                "students_synced": _count("SELECT COUNT(*) FROM students_snapshot"),
                "payments_synced": _count("SELECT COUNT(*) FROM payments_snapshot"),
                "notifications_sent": _count("SELECT COUNT(*) FROM notification_log WHERE delivery_status='sent'"),
                "notifications_failed": _count("SELECT COUNT(*) FROM notification_log WHERE delivery_status='failed'"),
                "notifications_flagged": _count("SELECT COUNT(*) FROM notification_log WHERE delivery_status='flagged_edit'"),
                "pending_questions": _count("SELECT COUNT(*) FROM pending_questions WHERE status='open'"),
                "webhook_events_total": _count("SELECT COUNT(*) FROM webhook_events"),
                "webhook_events_failed": _count("SELECT COUNT(*) FROM webhook_events WHERE status='failed'"),
                "processed_updates": _count("SELECT COUNT(*) FROM processed_updates"),
            }

    def backup_to(self, target_path: str | Path) -> Path:
        dst_path = Path(target_path)
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            dst = sqlite3.connect(str(dst_path))
            try:
                self._conn.backup(dst)
            finally:
                dst.close()
        return dst_path


def _fts_tokens(query: str) -> List[str]:
    cleaned = []
    for raw in query.split():
        tok = "".join(ch for ch in raw if ch.isalnum() or "\u1200" <= ch <= "\u137f")
        if len(tok) >= 2:
            cleaned.append(tok)
    return cleaned
