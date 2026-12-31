"""
JEBERTI AI — Part 5 Backend-Enforced Admin Dashboard, User Registry, Backups & Resumable Broadcasts
Primary administrator Telegram numeric ID: 6666443909 (strictly enforced by numeric ID ONLY).
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from bot_core.database.db import Database
from bot_core.security.privacy import mask_secrets


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_system_error(db: Database, component: str, category: str, message: str, severity: str = "ERROR") -> None:
    try:
        with db._lock:
            db._conn.execute(
                "INSERT INTO system_error_logs(component, severity, error_category, message_sanitized, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (component[:60], severity[:12], category[:40], mask_secrets(str(message))[:300], _now_iso()),
            )
            db._conn.commit()
    except Exception:
        pass


def get_admin_dashboard_overview(
    db: Database,
    gemini_status: str = "unknown",
    gemini_model: str = "",
    sheets_auth_mode: str = "public_csv",
    announcements_paused: bool = False,
) -> Dict[str, Any]:
    """Aggregate all 16 admin dashboard metrics without exposing sensitive PII."""
    cutoff_7d = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")
    with db._lock:
        c = db._conn
        stu_roster = c.execute("SELECT COUNT(*) FROM students WHERE student_id LIKE 'ROS-%'").fetchone()[0]
        stu_unm = c.execute("SELECT COUNT(*) FROM students WHERE student_id LIKE 'UNM-%'").fetchone()[0]
        stu_pending = c.execute("SELECT COUNT(*) FROM data_corrections WHERE status='PENDING_REVIEW'").fetchone()[0]
        teachers_total = c.execute("SELECT COUNT(*) FROM teachers").fetchone()[0]
        users_total = c.execute("SELECT COUNT(*) FROM bot_users WHERE has_started=1").fetchone()[0]
        users_active = c.execute(
            "SELECT COUNT(*) FROM bot_users WHERE has_started=1 AND is_blocked=0 AND last_seen_at >= ?", (cutoff_7d,)
        ).fetchone()[0]
        users_blocked = c.execute("SELECT COUNT(*) FROM bot_users WHERE is_blocked=1").fetchone()[0]
        users_inactive = max(0, users_total - users_active - users_blocked)
        links_verified = c.execute(
            "SELECT COUNT(*) FROM student_telegram_links WHERE verification_status='VERIFIED'"
        ).fetchone()[0]
        nq_sent = c.execute("SELECT COUNT(*) FROM notification_delivery_queue WHERE status='sent'").fetchone()[0]
        nq_wait = c.execute(
            "SELECT COUNT(*) FROM notification_delivery_queue WHERE status IN ('pending','retry_wait')"
        ).fetchone()[0]
        nq_fail = c.execute(
            "SELECT COUNT(*) FROM notification_delivery_queue WHERE status IN ('failed','flagged_edit')"
        ).fetchone()[0]
        b_jobs = c.execute("SELECT COUNT(*) FROM broadcast_jobs").fetchone()[0]
        ann_total = c.execute("SELECT COUNT(*) FROM announcements").fetchone()[0]
        err_total = c.execute("SELECT COUNT(*) FROM system_error_logs").fetchone()[0]
        audit_total = c.execute("SELECT COUNT(*) FROM payment_audit_log").fetchone()[0]

    backup_dir = db.db_path.parent / "backups"
    backups = sorted(backup_dir.glob("*.db")) if backup_dir.exists() else []
    return {
        "students_roster": stu_roster,
        "students_unmatched": stu_unm,
        "students_linked_tg": links_verified,
        "corrections_pending": stu_pending,
        "teachers_total": teachers_total,
        "users_total": users_total,
        "users_active_7d": users_active,
        "users_inactive": users_inactive,
        "users_blocked": users_blocked,
        "sheets_auth_mode": sheets_auth_mode,
        "sheets_last_sync": db.get_state("sheets_last_sync", "never"),
        "sheets_last_error": db.get_state("sheets_last_error", "") or "none",
        "gemini_model": gemini_model,
        "gemini_status": gemini_status,
        "auto_announce_paused": announcements_paused,
        "notif_sent": nq_sent,
        "notif_queued": nq_wait,
        "notif_failed_or_flagged": nq_fail,
        "broadcast_jobs": b_jobs,
        "announcements_total": ann_total,
        "error_logs_total": err_total,
        "audit_logs_total": audit_total,
        "backups_count": len(backups),
        "latest_backup": backups[-1].name if backups else "none",
        "bot_enabled": db.get_bool_state("bot_enabled", default=True),
    }


def get_user_stats(db: Database, active_days: int = 7) -> Dict[str, Any]:
    """Real database statistics for Telegram users who started JEBERTI AI (no fake numbers!)."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=active_days)).isoformat(timespec="seconds")
    with db._lock:
        c = db._conn
        total_started = c.execute("SELECT COUNT(*) FROM bot_users WHERE has_started=1").fetchone()[0]
        seen_only = c.execute("SELECT COUNT(*) FROM bot_users WHERE has_started=0").fetchone()[0]
        active_recent = c.execute(
            "SELECT COUNT(*) FROM bot_users WHERE has_started=1 AND is_blocked=0 AND can_receive_pm=1 AND last_seen_at >= ?",
            (cutoff,),
        ).fetchone()[0]
        blocked = c.execute("SELECT COUNT(*) FROM bot_users WHERE has_started=1 AND (is_blocked=1 OR can_receive_pm=0)").fetchone()[0]
        reachable = c.execute("SELECT COUNT(*) FROM bot_users WHERE has_started=1 AND is_blocked=0 AND can_receive_pm=1").fetchone()[0]
        inactive = max(0, total_started - active_recent - blocked)
        total_msgs = c.execute("SELECT COALESCE(SUM(total_messages), 0) FROM bot_users WHERE has_started=1").fetchone()[0]
    return {
        "total_started": total_started,
        "seen_in_group_only": seen_only,
        "active_recent_7d": active_recent,
        "inactive_7d": inactive,
        "reachable_pm": reachable,
        "blocked_or_unreachable": blocked,
        "total_interactions": total_msgs,
        "active_window_days": active_days,
    }


def format_user_stats(st: Dict[str, Any]) -> str:
    return (
        "📊 JEBERTI AI — Bot User Statistics\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• Total started (/start): {st['total_started']}\n"
        f"• Active (last {st['active_window_days']}d): {st['active_recent_7d']}\n"
        f"• Inactive (>{st['active_window_days']}d): {st['inactive_7d']}\n"
        f"• Reachable for private DM: {st['reachable_pm']}\n"
        f"• Blocked / unreachable: {st['blocked_or_unreachable']}\n"
        f"• Seen in group (never /start): {st['seen_in_group_only']}\n"
        f"• Total interactions: {st['total_interactions']}\n\n"
        "ℹ️ Note: Telegram does NOT provide live online-presence status for bot users — "
        "timestamps reflect last interaction only. Bots cannot DM users who never started the bot."
    )


def list_registered_groups(db: Database) -> List[Dict[str, Any]]:
    with db._lock:
        rows = db._conn.execute(
            "SELECT chat_id, title, username, is_active, bot_is_admin, can_send_messages, updated_at "
            "FROM registered_groups ORDER BY is_active DESC, chat_id ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def register_group(
    db: Database,
    chat_id: str,
    title: str,
    username: str,
    admin_user_id: int,
    bot_is_admin: bool = True,
    can_send_messages: bool = True,
) -> None:
    with db._lock:
        db._conn.execute(
            """
            INSERT INTO registered_groups(chat_id, title, username, is_active, bot_is_admin, can_send_messages, added_by_admin_id, updated_at)
            VALUES (?, ?, ?, 1, ?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                title=CASE WHEN excluded.title != '' THEN excluded.title ELSE registered_groups.title END,
                username=CASE WHEN excluded.username != '' THEN excluded.username ELSE registered_groups.username END,
                is_active=1,
                bot_is_admin=excluded.bot_is_admin,
                can_send_messages=excluded.can_send_messages,
                updated_at=excluded.updated_at
            """,
            (str(chat_id).strip(), title.strip()[:120], username.strip().lstrip("@")[:64],
             1 if bot_is_admin else 0, 1 if can_send_messages else 0, int(admin_user_id), _now_iso()),
        )
        db._conn.commit()


def list_users_paginated(
    db: Database,
    page: int = 1,
    per_page: int = 10,
    search: str = "",
) -> Dict[str, Any]:
    page = max(1, page)
    per_page = max(1, min(per_page, 30))
    offset = (page - 1) * per_page
    q = (search or "").strip()
    with db._lock:
        if q:
            like = f"%{q}%"
            total = db._conn.execute(
                "SELECT COUNT(*) FROM bot_users WHERE has_started=1 AND "
                "(CAST(user_id AS TEXT) LIKE ? OR username LIKE ? OR display_name LIKE ? OR COALESCE(first_name,'') LIKE ?)",
                (like, like, like, like),
            ).fetchone()[0]
            rows = db._conn.execute(
                "SELECT user_id, first_name, display_name, username, first_seen_at, first_started_at, last_seen_at, "
                "total_messages, is_blocked, can_receive_pm, interaction_status "
                "FROM bot_users WHERE has_started=1 AND "
                "(CAST(user_id AS TEXT) LIKE ? OR username LIKE ? OR display_name LIKE ? OR COALESCE(first_name,'') LIKE ?) "
                "ORDER BY last_seen_at DESC LIMIT ? OFFSET ?",
                (like, like, like, like, per_page, offset),
            ).fetchall()
        else:
            total = db._conn.execute("SELECT COUNT(*) FROM bot_users WHERE has_started=1").fetchone()[0]
            rows = db._conn.execute(
                "SELECT user_id, first_name, display_name, username, first_seen_at, first_started_at, last_seen_at, "
                "total_messages, is_blocked, can_receive_pm, interaction_status "
                "FROM bot_users WHERE has_started=1 ORDER BY last_seen_at DESC LIMIT ? OFFSET ?",
                (per_page, offset),
            ).fetchall()
    total_pages = max(1, (total + per_page - 1) // per_page)
    return {"page": page, "total_pages": total_pages, "total": total, "users": [dict(r) for r in rows]}


def create_db_backup(db: Database, label: str = "manual") -> Path:
    """Create a consistent WAL-safe SQLite backup using sqlite3.backup()."""
    backup_dir = db.db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_label = "".join(ch for ch in label if ch.isalnum() or ch in "_-")[:24] or "manual"
    dest = backup_dir / f"jeberti_{safe_label}_{ts}.db"
    with db._lock:
        dst_conn = sqlite3.connect(str(dest))
        try:
            db._conn.backup(dst_conn)
        finally:
            dst_conn.close()
    return dest


def create_broadcast_job(
    db: Database,
    admin_user_id: int,
    message_text: str,
    photo_file_id: str = "",
) -> int:
    """Create a draft broadcast job targeting all non-blocked users who started the bot."""
    now = _now_iso()
    with db._lock:
        users = db._conn.execute(
            "SELECT user_id FROM bot_users WHERE has_started=1 AND is_blocked=0"
        ).fetchall()
        cur = db._conn.execute(
            "INSERT INTO broadcast_jobs(admin_user_id, message_text, photo_file_id, status, total_targets, created_at) "
            "VALUES (?, ?, ?, 'draft', ?, ?)",
            (int(admin_user_id), message_text, photo_file_id, len(users), now),
        )
        job_id = int(cur.lastrowid)
        for u in users:
            db._conn.execute(
                "INSERT OR IGNORE INTO broadcast_recipients(job_id, telegram_user_id, status, updated_at) "
                "VALUES (?, ?, 'pending', ?)",
                (job_id, int(u["user_id"]), now),
            )
        db._conn.commit()
    return job_id


def cancel_broadcast_job(db: Database, job_id: int) -> bool:
    with db._lock:
        cur = db._conn.execute(
            "UPDATE broadcast_jobs SET status='cancelled' WHERE job_id=? AND status='draft'", (job_id,)
        )
        db._conn.commit()
        return cur.rowcount > 0


async def execute_broadcast_job(
    db: Database,
    job_id: int,
    send_fn: Callable[[int, str, str], Awaitable[None]],
    rate_limit_sec: float = 0.08,
) -> Dict[str, Any]:
    """
    Execute (or resume) a confirmed broadcast job with rate limiting, blocked-user detection,
    and per-recipient persistent delivery tracking. NEVER call before explicit admin confirmation!
    """
    now = _now_iso()
    with db._lock:
        job = db._conn.execute("SELECT * FROM broadcast_jobs WHERE job_id=?", (job_id,)).fetchone()
        if not job:
            return {"ok": False, "error": "job_not_found"}
        if job["status"] == "cancelled":
            return {"ok": False, "error": "job_cancelled"}
        if job["status"] == "completed":
            return {"ok": True, "already_completed": True, "sent": job["sent_count"], "failed": job["failed_count"], "blocked": job["blocked_count"]}
        db._conn.execute(
            "UPDATE broadcast_jobs SET status='running', started_at=CASE WHEN started_at='' THEN ? ELSE started_at END WHERE job_id=?",
            (now, job_id),
        )
        db._conn.commit()
        pending = db._conn.execute(
            "SELECT telegram_user_id FROM broadcast_recipients WHERE job_id=? AND status='pending' ORDER BY id ASC",
            (job_id,),
        ).fetchall()

    sent = failed = blocked = 0
    for rec in pending:
        uid = int(rec["telegram_user_id"])
        ts = _now_iso()
        try:
            await send_fn(uid, str(job["message_text"]), str(job["photo_file_id"] or ""))
            status = "sent"
            err_txt = ""
            sent += 1
        except Exception as exc:
            err_txt = mask_secrets(str(exc))[:180]
            low = err_txt.lower()
            if "blocked" in low or "forbidden" in low or "deactivated" in low or "chat not found" in low:
                status = "blocked"
                blocked += 1
                with db._lock:
                    db._conn.execute(
                        "UPDATE bot_users SET is_blocked=1, interaction_status='blocked', last_error=? WHERE user_id=?",
                        (err_txt, uid),
                    )
            else:
                status = "failed"
                failed += 1
        with db._lock:
            db._conn.execute(
                "UPDATE broadcast_recipients SET status=?, error_text=?, updated_at=? WHERE job_id=? AND telegram_user_id=?",
                (status, err_txt, ts, job_id, uid),
            )
            db._conn.commit()
        if rate_limit_sec > 0:
            await asyncio.sleep(rate_limit_sec)

    with db._lock:
        s_tot = db._conn.execute("SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND status='sent'", (job_id,)).fetchone()[0]
        f_tot = db._conn.execute("SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND status='failed'", (job_id,)).fetchone()[0]
        b_tot = db._conn.execute("SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND status='blocked'", (job_id,)).fetchone()[0]
        db._conn.execute(
            "UPDATE broadcast_jobs SET status='completed', sent_count=?, failed_count=?, blocked_count=?, completed_at=? WHERE job_id=?",
            (s_tot, f_tot, b_tot, _now_iso(), job_id),
        )
        db._conn.commit()
    return {"ok": True, "job_id": job_id, "total": job["total_targets"], "sent": s_tot, "failed": f_tot, "blocked": b_tot}


def verify_student_display_name(
    db: Database,
    student_id: str,
    new_display_name: str,
    admin_user_id: int,
    reason: str = "Admin update via JEBERTI AI",
) -> tuple[bool, str]:
    """Update a student's display name WITHOUT overwriting original_printed_name!"""
    clean_name = " ".join((new_display_name or "").strip().split())
    if len(clean_name) < 2:
        return False, "Invalid display name."
    with db._lock:
        row = db._conn.execute("SELECT official_full_name, original_printed_name FROM students WHERE student_id=?", (student_id,)).fetchone()
        if not row:
            return False, f"Student {student_id} not found."
        now = _now_iso()
        db._conn.execute(
            "UPDATE students SET official_full_name=?, verification_status='USER_CONFIRMED', needs_review=0, updated_at=? WHERE student_id=?",
            (clean_name, now, student_id),
        )
        db._conn.execute(
            "UPDATE student_registration_records SET corrected_display_name=?, name_correction_status='CORRECTED', updated_at=? WHERE student_id=?",
            (clean_name, now, student_id),
        )
        db._conn.execute(
            "INSERT INTO verification_history(entity_type, entity_id, previous_status, new_status, verified_by, reason, verified_at) "
            "VALUES ('student_name', ?, ?, ?, ?, ?, ?)",
            (student_id, row["official_full_name"], clean_name, f"admin:{admin_user_id}", reason[:200], now),
        )
        db._conn.commit()
    return True, f"Updated {student_id}: '{clean_name}' (original '{row['original_printed_name']}' preserved)."


def format_admin_overview(ov: Dict[str, Any]) -> str:
    return (
        "🛠 JEBERTI AI — Admin Dashboard\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• Bot: {'ON' if ov['bot_enabled'] else 'PAUSED'} | Mode: Backend-enforced ID auth\n"
        f"• Students (roster): {ov['students_roster']} (unmatched: {ov['students_unmatched']} | TG linked: {ov['students_linked_tg']})\n"
        f"• Pending Corrections: {ov['corrections_pending']}\n"
        f"• Teachers: {ov['teachers_total']}\n"
        f"• Bot Users (/start): {ov['users_total']} (active 7d: {ov['users_active_7d']} | inactive: {ov['users_inactive']} | blocked: {ov['users_blocked']})\n"
        f"• Google Sheets: {ov['sheets_auth_mode']} (last sync: {ov['sheets_last_sync']})\n"
        f"• Sheets Error: {ov['sheets_last_error']}\n"
        f"• Gemini: {ov['gemini_model']} ({ov['gemini_status']})\n"
        f"• Notifications: {'PAUSED' if ov['auto_announce_paused'] else 'ACTIVE'} | sent={ov['notif_sent']} queued={ov['notif_queued']} fail/flag={ov['notif_failed_or_flagged']}\n"
        f"• Broadcast Jobs: {ov['broadcast_jobs']} | Announcements: {ov['announcements_total']}\n"
        f"• Error Logs: {ov['error_logs_total']} | Audit Logs: {ov['audit_logs_total']}\n"
        f"• DB Backups: {ov['backups_count']} (latest: {ov['latest_backup']})"
    )
