"""
JEBERTI AI — Part 2 Complete AI-Assisted Multi-Destination Broadcast System

Workflow stages (NEVER sends before final explicit 'SEND BROADCAST' confirmation!):
  1. draft_review         -> Original + Gemini-improved draft (Approve / Edit / Regenerate / Cancel)
  2. approved_select_dest -> Admin chooses: Group(s) / All bot users / Specific users / Combined
  3. ready_confirm        -> Final summary with counts & excluded blocked count -> '🚀 SEND BROADCAST'
  4. running              -> Persistent per-recipient delivery (resumable, rate-limited, backoff retries)
  5. completed / cancelled / failed
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from bot_core.database.db import Database
from bot_core.security.privacy import mask_secrets

SendTargetFn = Callable[[str, str, str, str], Awaitable[None]]  # (target_type, target_id, text, photo_file_id)

_BLOCKED_MARKERS = (
    "blocked by the user",
    "bot was blocked",
    "forbidden",
    "user is deactivated",
    "chat not found",
    "bot was kicked",
    "have no rights to send",
)

_RETRY_AFTER_RE = re.compile(r"retry\s*(?:after|in)\s*(\d+)", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


async def improve_broadcast_draft(llm: Any, raw_text: str) -> str:
    """
    Ask Gemini to polish Amharic or English draft wording while strictly preserving
    every fact, amount, name, date, deadline, link, and instruction.
    """
    prompt = (
        "Improve this Telegram broadcast draft for the Aljeberti Grade 8 Farewell community.\n"
        "RULES:\n"
        "1. Keep the EXACT SAME language as the input (Amharic -> pure Ge'ez Amharic, English -> English).\n"
        "2. Fix spelling and grammar and make wording natural, clear, and professional.\n"
        "3. Add at most 2-4 light, tasteful emojis (do NOT overuse emojis).\n"
        "4. Preserve EVERY SINGLE fact, number, money amount, name, date, deadline, URL/link, and instruction verbatim.\n"
        "5. NEVER invent a new promise, price, event, date, deadline, or extra announcement.\n"
        "6. Always write 'ሚኒስትሪ' (never 'ሚኒ').\n"
        "7. Output ONLY the improved message text (no preamble or notes).\n\n"
        f"ORIGINAL MESSAGE:\n{raw_text}"
    )
    try:
        out = await llm.generate(
            "You are JEBERTI AI, a careful, accurate Amharic/English broadcast editor.",
            prompt,
            temperature=0.25,
        )
        cleaned = (out or "").strip()
        return cleaned if cleaned else raw_text
    except Exception:
        return raw_text


def create_broadcast_draft(
    db: Database,
    admin_user_id: int,
    original_text: str,
    improved_text: str,
    photo_file_id: str = "",
) -> int:
    """Create a persistent draft in `draft_review` stage (NO recipients populated, NO sends!)."""
    now = _now_iso()
    with db._lock:
        cur = db._conn.execute(
            """
            INSERT INTO broadcast_jobs(
                admin_user_id, message_text, original_text, improved_text, photo_file_id,
                status, workflow_stage, total_targets, created_at
            ) VALUES (?, ?, ?, ?, ?, 'draft', 'draft_review', 0, ?)
            """,
            (int(admin_user_id), improved_text, original_text, improved_text, photo_file_id, now),
        )
        db._conn.commit()
        return int(cur.lastrowid)


def get_broadcast_job(db: Database, job_id: int) -> Optional[Dict[str, Any]]:
    with db._lock:
        row = db._conn.execute("SELECT * FROM broadcast_jobs WHERE job_id = ?", (int(job_id),)).fetchone()
        return dict(row) if row else None


def update_broadcast_draft_text(db: Database, job_id: int, new_text: str) -> bool:
    clean = (new_text or "").strip()
    if not clean:
        return False
    with db._lock:
        cur = db._conn.execute(
            """
            UPDATE broadcast_jobs
            SET message_text = ?, improved_text = ?
            WHERE job_id = ? AND status = 'draft' AND workflow_stage IN ('draft_review', 'approved_select_dest')
            """,
            (clean, clean, int(job_id)),
        )
        db._conn.commit()
        return cur.rowcount > 0


def approve_broadcast_wording(db: Database, job_id: int) -> bool:
    """
    Approve wording -> moves to `approved_select_dest`.
    CRITICAL: Approving wording does NOT send the broadcast!
    """
    now = _now_iso()
    with db._lock:
        cur = db._conn.execute(
            """
            UPDATE broadcast_jobs
            SET workflow_stage = 'approved_select_dest', approved_at = ?
            WHERE job_id = ? AND status = 'draft' AND workflow_stage = 'draft_review'
            """,
            (now, int(job_id)),
        )
        db._conn.commit()
        return cur.rowcount > 0


def cancel_broadcast_job_v2(db: Database, job_id: int) -> bool:
    """Cancel a draft, pending, or even mid-flight running broadcast job safely."""
    with db._lock:
        cur = db._conn.execute(
            """
            UPDATE broadcast_jobs
            SET status = 'cancelled', workflow_stage = 'cancelled', completed_at = ?
            WHERE job_id = ? AND status IN ('draft', 'running')
            """,
            (_now_iso(), int(job_id)),
        )
        db._conn.commit()
        return cur.rowcount > 0


def _stable_group_key(chat_id: str) -> int:
    """Negative synthetic int ID for broadcast_recipients.telegram_user_id UNIQUE legacy constraint."""
    try:
        return int(chat_id)
    except ValueError:
        return -abs(hash(chat_id)) % (10 ** 12)


def set_broadcast_destinations(
    db: Database,
    job_id: int,
    dest_mode: str,
    group_chat_ids: Optional[List[str]] = None,
    include_all_users: bool = False,
    specific_user_ids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """
    Build exact deduplicated recipient list for groups, all started bot users,
    specific selected users, or combined destinations. Transitions to `ready_confirm`
    WITHOUT sending any messages!
    """
    group_chat_ids = list(dict.fromkeys(str(g).strip() for g in (group_chat_ids or []) if str(g).strip()))
    specific_user_ids = list(dict.fromkeys(int(u) for u in (specific_user_ids or [])))
    now = _now_iso()

    with db._lock:
        job = db._conn.execute("SELECT * FROM broadcast_jobs WHERE job_id = ?", (int(job_id),)).fetchone()
        if not job or job["status"] != "draft":
            return {"ok": False, "error": "job_not_editable"}

        # Clear any previously staged recipients for this draft
        db._conn.execute("DELETE FROM broadcast_recipients WHERE job_id = ?", (int(job_id),))

        targets: List[tuple[str, str, int]] = []  # (target_type, target_id, legacy_int_id)
        excluded_blocked = 0
        group_count = 0
        user_count = 0

        # 1. Verified active registered groups only
        for gid in group_chat_ids:
            grow = db._conn.execute(
                "SELECT chat_id, is_active, can_send_messages FROM registered_groups WHERE chat_id = ?",
                (gid,),
            ).fetchone()
            if grow and grow["is_active"] == 1 and grow["can_send_messages"] == 1:
                targets.append(("group", str(grow["chat_id"]), _stable_group_key(str(grow["chat_id"]))))
                group_count += 1
            else:
                excluded_blocked += 1

        # 2. All bot users who have started JEBERTI AI & are reachable
        selected_uid_set: set[int] = set()
        if include_all_users:
            rows = db._conn.execute(
                "SELECT user_id, private_chat_id, is_blocked, can_receive_pm FROM bot_users WHERE has_started = 1"
            ).fetchall()
            for r in rows:
                if r["is_blocked"] == 1 or r["can_receive_pm"] == 0:
                    excluded_blocked += 1
                    continue
                uid = int(r["user_id"])
                if uid not in selected_uid_set:
                    selected_uid_set.add(uid)
                    tid = str(r["private_chat_id"] or uid)
                    targets.append(("user", tid, uid))
                    user_count += 1

        # 3. Specific selected bot users (deduplicated against all_users if combined!)
        #    Also allow admin to target a known numeric Telegram ID directly even if missing from bot_users!
        for uid in specific_user_ids:
            if uid in selected_uid_set:
                continue
            r = db._conn.execute(
                "SELECT user_id, private_chat_id, has_started, is_blocked, can_receive_pm FROM bot_users WHERE user_id = ?",
                (uid,),
            ).fetchone()
            if r and (r["is_blocked"] == 1 or r["can_receive_pm"] == 0):
                excluded_blocked += 1
                continue
            selected_uid_set.add(uid)
            tid = str((r["private_chat_id"] if r else None) or uid)
            targets.append(("user", tid, uid))
            user_count += 1

        for ttype, tid, legacy_id in targets:
            db._conn.execute(
                """
                INSERT OR IGNORE INTO broadcast_recipients(
                    job_id, telegram_user_id, target_type, target_id, status, attempts, updated_at
                ) VALUES (?, ?, ?, ?, 'pending', 0, ?)
                """,
                (int(job_id), legacy_id, ttype, tid, now),
            )

        db._conn.execute(
            """
            UPDATE broadcast_jobs
            SET workflow_stage = 'ready_confirm',
                dest_mode = ?,
                selected_groups_json = ?,
                selected_users_json = ?,
                total_targets = ?,
                excluded_blocked_count = ?
            WHERE job_id = ?
            """,
            (
                dest_mode,
                json.dumps(group_chat_ids),
                json.dumps(specific_user_ids),
                len(targets),
                excluded_blocked,
                int(job_id),
            ),
        )
        db._conn.commit()

    return {
        "ok": True,
        "job_id": int(job_id),
        "dest_mode": dest_mode,
        "group_count": group_count,
        "user_count": user_count,
        "total_targets": len(targets),
        "excluded_blocked": excluded_blocked,
    }


def format_broadcast_confirmation(db: Database, job_id: int) -> str:
    """Build exact final confirmation card shown BEFORE '🚀 SEND BROADCAST'."""
    job = get_broadcast_job(db, job_id)
    if not job:
        return "Broadcast job not found."
    with db._lock:
        g_cnt = db._conn.execute(
            "SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND target_type='group'", (int(job_id),)
        ).fetchone()[0]
        u_cnt = db._conn.execute(
            "SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND target_type='user'", (int(job_id),)
        ).fetchone()[0]
    return (
        f"🚨 FINAL BROADCAST CONFIRMATION (Job #{job_id})\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"{job['message_text']}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• Destination: {job.get('dest_mode') or 'unselected'}\n"
        f"• Group destinations: {g_cnt}\n"
        f"• Individual bot users: {u_cnt}\n"
        f"• Excluded (blocked/unreachable/not started): {job.get('excluded_blocked_count', 0)}\n\n"
        "⚠️ Note: Telegram bots CANNOT message group members privately unless they have started JEBERTI AI first.\n"
        "Nothing has been sent yet. Press 🚀 SEND BROADCAST to start delivery."
    )


async def execute_unified_broadcast(
    db: Database,
    job_id: int,
    send_fn: SendTargetFn,
    rate_limit_sec: float = 0.08,
    max_retries: int = 3,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Dict[str, Any]:
    """
    Execute or resume a CONFIRMED broadcast job.
    - Refuses to run drafts that have NOT passed final confirmation (`ready_confirm` or `running`).
    - Skips already-sent recipients (zero duplicate deliveries after crash/restart!).
    - Retries temporary failures with controlled backoff & Telegram retry_after support.
    - Detects blocked/unreachable users and marks `bot_users.is_blocked=1, can_receive_pm=0`.
    """
    now = _now_iso()
    with db._lock:
        job = db._conn.execute("SELECT * FROM broadcast_jobs WHERE job_id = ?", (int(job_id),)).fetchone()
        if not job:
            return {"ok": False, "error": "job_not_found"}
        if job["status"] == "cancelled":
            return {"ok": False, "error": "job_cancelled"}
        if job["status"] == "completed":
            return {
                "ok": True,
                "already_completed": True,
                "sent": job["sent_count"],
                "failed": job["failed_count"],
                "blocked": job["blocked_count"],
            }
        if job["workflow_stage"] not in {"ready_confirm", "running"}:
            return {"ok": False, "error": f"not_confirmed_stage:{job['workflow_stage']}"}

        db._conn.execute(
            """
            UPDATE broadcast_jobs
            SET status = 'running',
                workflow_stage = 'running',
                confirmed_at = CASE WHEN confirmed_at = '' THEN ? ELSE confirmed_at END,
                started_at = CASE WHEN started_at = '' THEN ? ELSE started_at END
            WHERE job_id = ?
            """,
            (now, now, int(job_id)),
        )
        db._conn.commit()
        pending = db._conn.execute(
            """
            SELECT id, target_type, target_id, telegram_user_id, attempts
            FROM broadcast_recipients
            WHERE job_id = ? AND status = 'pending'
            ORDER BY id ASC
            """,
            (int(job_id),),
        ).fetchall()

    msg_text = str(job["message_text"])
    photo_fid = str(job["photo_file_id"] or "")

    for rec in pending:
        # Check if admin cancelled mid-flight!
        with db._lock:
            st_row = db._conn.execute("SELECT status FROM broadcast_jobs WHERE job_id = ?", (int(job_id),)).fetchone()
            if st_row and st_row["status"] == "cancelled":
                return _finalize_counts(db, int(job_id), cancelled=True)

        ttype = str(rec["target_type"] or "user")
        tid = str(rec["target_id"] or rec["telegram_user_id"])
        attempts = int(rec["attempts"] or 0)
        delivered = False
        final_status = "failed"
        err_txt = ""

        while attempts < max_retries and not delivered:
            attempts += 1
            try:
                await send_fn(ttype, tid, msg_text, photo_fid)
                delivered = True
                final_status = "sent"
                err_txt = ""
            except Exception as exc:
                err_txt = mask_secrets(str(exc))[:180]
                low = err_txt.lower()
                if any(m in low for m in _BLOCKED_MARKERS):
                    final_status = "blocked"
                    if ttype == "user" and tid.isdigit():
                        with db._lock:
                            db._conn.execute(
                                "UPDATE bot_users SET is_blocked=1, can_receive_pm=0, interaction_status='blocked', last_error=? WHERE user_id=?",
                                (err_txt, int(tid)),
                            )
                            db._conn.commit()
                    break
                # Rate-limit / temporary error backoff
                m_ra = _RETRY_AFTER_RE.search(err_txt)
                if attempts < max_retries:
                    delay = float(m_ra.group(1)) if m_ra else (0.5 * (2 ** (attempts - 1)))
                    await sleep_fn(min(delay, 30.0))

        with db._lock:
            db._conn.execute(
                "UPDATE broadcast_recipients SET status=?, attempts=?, error_text=?, updated_at=? WHERE id=?",
                (final_status, attempts, err_txt, _now_iso(), int(rec["id"])),
            )
            db._conn.commit()

        if rate_limit_sec > 0:
            await sleep_fn(rate_limit_sec)

    return _finalize_counts(db, int(job_id), cancelled=False)


def _finalize_counts(db: Database, job_id: int, cancelled: bool = False) -> Dict[str, Any]:
    with db._lock:
        s_tot = db._conn.execute("SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND status='sent'", (job_id,)).fetchone()[0]
        f_tot = db._conn.execute("SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND status='failed'", (job_id,)).fetchone()[0]
        b_tot = db._conn.execute("SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND status='blocked'", (job_id,)).fetchone()[0]
        p_tot = db._conn.execute("SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND status='pending'", (job_id,)).fetchone()[0]
        total = db._conn.execute("SELECT total_targets FROM broadcast_jobs WHERE job_id=?", (job_id,)).fetchone()[0]
        final_st = "cancelled" if cancelled else "completed"
        db._conn.execute(
            """
            UPDATE broadcast_jobs
            SET status=?, workflow_stage=?, sent_count=?, failed_count=?, blocked_count=?, completed_at=?
            WHERE job_id=?
            """,
            (final_st, final_st, s_tot, f_tot, b_tot, _now_iso(), job_id),
        )
        # Persist sent group broadcasts into announcements log cleanly
        if not cancelled and s_tot > 0:
            g_sent = db._conn.execute(
                "SELECT COUNT(*) FROM broadcast_recipients WHERE job_id=? AND target_type='group' AND status='sent'",
                (job_id,),
            ).fetchone()[0]
            if g_sent > 0:
                jrow = db._conn.execute("SELECT message_text, admin_user_id FROM broadcast_jobs WHERE job_id=?", (job_id,)).fetchone()
                try:
                    db._conn.execute(
                        """
                        INSERT OR IGNORE INTO announcements(
                            announcement_id, date_iso, sender_name, category, title, body_sanitized, is_pinned, classification, source_ref
                        ) VALUES (?, ?, ?, 'admin_broadcast', ?, ?, 0, 'USER_CONFIRMED', ?)
                        """,
                        (
                            f"ANN-BC-{job_id}",
                            _now_iso(),
                            f"admin:{jrow['admin_user_id']}",
                            str(jrow["message_text"])[:60],
                            str(jrow["message_text"]),
                            f"broadcast_jobs:{job_id}",
                        ),
                    )
                except Exception:
                    pass
        db._conn.commit()
    return {
        "ok": True,
        "job_id": job_id,
        "status": final_st,
        "total": total,
        "sent": s_tot,
        "failed": f_tot,
        "blocked": b_tot,
        "pending": p_tot,
    }


def list_broadcast_history(db: Database, limit: int = 10) -> List[Dict[str, Any]]:
    with db._lock:
        rows = db._conn.execute(
            """
            SELECT job_id, status, workflow_stage, dest_mode, total_targets,
                   sent_count, failed_count, blocked_count, excluded_blocked_count,
                   created_at, completed_at, substr(message_text, 1, 80) AS preview
            FROM broadcast_jobs ORDER BY job_id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def list_failed_deliveries(db: Database, job_id: Optional[int] = None, limit: int = 20) -> List[Dict[str, Any]]:
    with db._lock:
        if job_id is not None:
            rows = db._conn.execute(
                "SELECT job_id, target_type, target_id, status, attempts, error_text, updated_at "
                "FROM broadcast_recipients WHERE job_id=? AND status IN ('failed','blocked') LIMIT ?",
                (int(job_id), limit),
            ).fetchall()
        else:
            rows = db._conn.execute(
                "SELECT job_id, target_type, target_id, status, attempts, error_text, updated_at "
                "FROM broadcast_recipients WHERE status IN ('failed','blocked') ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
