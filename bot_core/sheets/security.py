"""
JEBERTI AI — Part 4 Payment Security, Trusted Identity Links & Authorized Self-Lookup

Strict Rules:
- Authorizes personal payment access ONLY via admin-verified `student_telegram_links`
  (Telegram numeric `user_id` -> `student_id` -> `sheet_full_name`).
- NEVER authorizes payment access using Telegram display name alone.
- NEVER exposes another student's financial info inside a public group chat.
- NEVER asks students to share Fayda IDs in group chats.
- Logs every access decision to `payment_audit_log` without raw TXN refs, Fayda IDs, or mothers' names.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bot_core.database.db import Database
from bot_core.sheets.parser import is_verified_payment_status


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_*.,/]+", " ", (s or "").lower()).strip()


def log_payment_audit(
    db: Database,
    actor_user_id: int | None,
    action: str,
    outcome: str,
    target_ref: str = "",
    detail: str = "",
) -> None:
    try:
        with db._lock:
            db._conn.execute(
                "INSERT INTO payment_audit_log(actor_user_id, action, target_ref, outcome, detail, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (actor_user_id, action, target_ref[:64], outcome, detail[:220], _now_iso()),
            )
            db._conn.commit()
    except Exception:
        pass


def link_student_telegram(
    db: Database,
    telegram_user_id: int,
    student_id_or_sheet: str,
    admin_user_id: int,
    notes: str = "",
) -> tuple[bool, str]:
    """Admin-only: bind a Telegram numeric user_id to a verified student record."""
    key = student_id_or_sheet.strip().upper()
    with db._lock:
        srow = db._conn.execute(
            "SELECT student_id, official_full_name, confirmed_amharic_name, sheet_student_id "
            "FROM students WHERE UPPER(student_id)=? OR UPPER(sheet_student_id)=?",
            (key, key),
        ).fetchone()
        if not srow:
            return False, f"Student ID '{student_id_or_sheet}' not found."
        sheet_name = srow["confirmed_amharic_name"] or srow["official_full_name"]
        db._conn.execute(
            """
            INSERT INTO student_telegram_links(
                telegram_user_id, student_id, sheet_full_name, verified_by_admin_id,
                verification_status, verified_at, revoked_at, notes
            ) VALUES (?, ?, ?, ?, 'VERIFIED', ?, '', ?)
            ON CONFLICT(telegram_user_id) DO UPDATE SET
                student_id=excluded.student_id,
                sheet_full_name=excluded.sheet_full_name,
                verified_by_admin_id=excluded.verified_by_admin_id,
                verification_status='VERIFIED',
                verified_at=excluded.verified_at,
                revoked_at='',
                notes=excluded.notes
            """,
            (int(telegram_user_id), srow["student_id"], sheet_name, int(admin_user_id), _now_iso(), notes[:200]),
        )
        db._conn.commit()
    log_payment_audit(db, admin_user_id, "link_verified", "allowed", target_ref=srow["student_id"], detail=f"tg={telegram_user_id}")
    return True, f"Linked Telegram ID {telegram_user_id} -> {srow['student_id']} ({sheet_name})."


def unlink_student_telegram(db: Database, telegram_user_id: int, admin_user_id: int) -> bool:
    with db._lock:
        cur = db._conn.execute(
            "UPDATE student_telegram_links SET verification_status='REVOKED', revoked_at=? WHERE telegram_user_id=?",
            (_now_iso(), int(telegram_user_id)),
        )
        db._conn.commit()
        changed = cur.rowcount > 0
    if changed:
        log_payment_audit(db, admin_user_id, "link_revoked", "allowed", target_ref=f"tg:{telegram_user_id}")
    return changed


def get_verified_link(db: Database, telegram_user_id: int | None) -> Optional[Dict[str, Any]]:
    if not telegram_user_id:
        return None
    with db._lock:
        row = db._conn.execute(
            "SELECT * FROM student_telegram_links WHERE telegram_user_id = ? AND verification_status = 'VERIFIED'",
            (int(telegram_user_id),),
        ).fetchone()
        return dict(row) if row else None


def _student_name_matches(srow: Any, candidate_name: str) -> bool:
    """Internal cross-check ONLY (never used alone for authorization!)."""
    cn = _norm(candidate_name)
    if not cn:
        return False
    allowed = {
        _norm(srow["confirmed_amharic_name"] or ""),
        _norm(srow["official_full_name"] or ""),
    }
    allowed.discard("")
    return cn in allowed


def get_link_by_verified_sheet_id(
    db: Database,
    sheet_student_id: str,
    reported_name: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Find a verified Telegram account linked to a student strictly by verified `sheet_student_id`
    (never by normalized name alone!). If `reported_name` is supplied and disagrees with the
    verified student record (e.g., STU-007/008/009 tab mismatch), refuse and log a conflict.
    """
    sid = (sheet_student_id or "").strip().upper()
    if not sid:
        return None
    with db._lock:
        srow = db._conn.execute(
            "SELECT student_id, official_full_name, confirmed_amharic_name, sheet_student_id "
            "FROM students WHERE UPPER(sheet_student_id) = ?",
            (sid,),
        ).fetchone()
        if not srow:
            return None
        if reported_name and not _student_name_matches(srow, reported_name):
            log_payment_audit(
                db, None, "id_name_mismatch_blocked", "denied",
                target_ref=sid, detail="sheet_id_disagrees_with_reported_name",
            )
            return None
        link = db._conn.execute(
            "SELECT * FROM student_telegram_links WHERE student_id = ? AND verification_status = 'VERIFIED' LIMIT 1",
            (srow["student_id"],),
        ).fetchone()
        return dict(link) if link else None


def get_student_payment_bundle_by_id(
    db: Database,
    verified_student_id: str,
) -> Dict[str, Any]:
    """
    STRICT ID-BASED payment lookup.
    - Requires a verified internal `student_id` (ROS-xxx) with a mapped `sheet_student_id`.
    - Matches dashboard summary row by `sheet_student_id` AND cross-checks name consistency.
    - Matches detailed payment log rows by BOTH `sheet_student_id` AND name consistency.
    - NEVER authorizes or returns records based on normalized name alone!
    - Quarantines any payment row with an ID↔name mismatch (e.g. STU-007/008/009 tab conflict).
    """
    sid = (verified_student_id or "").strip().upper()
    if not sid:
        return {"error": "missing_verified_student_id", "summary": None, "verified_history": [], "unreconciled_conflicts": 0}

    with db._lock:
        srow = db._conn.execute(
            "SELECT student_id, official_full_name, confirmed_amharic_name, sheet_student_id "
            "FROM students WHERE UPPER(student_id) = ?",
            (sid,),
        ).fetchone()
    if not srow:
        return {"error": "student_not_found", "summary": None, "verified_history": [], "unreconciled_conflicts": 0}

    sheet_sid = str(srow["sheet_student_id"] or "").strip().upper()
    if not sheet_sid:
        return {"error": "missing_sheet_student_id", "summary": None, "verified_history": [], "unreconciled_conflicts": 0}

    students = db.get_students_snapshot()
    summary_row = next(
        (s for s in students if str(s.get("student_id", "")).strip().upper() == sheet_sid),
        None,
    )
    id_name_conflict = False
    if summary_row and not _student_name_matches(srow, summary_row.get("full_name", "")):
        log_payment_audit(
            db, None, "dashboard_id_name_mismatch", "denied",
            target_ref=f"{srow['student_id']}:{sheet_sid}",
            detail="summary_row_name_mismatch",
        )
        summary_row = None
        id_name_conflict = True

    payments = db.get_payments_snapshot(limit=300)
    history: List[Dict[str, Any]] = []
    unreconciled_conflicts = 0
    for p in payments:
        if not is_verified_payment_status(p.get("verification_status", "")):
            continue
        p_sid = str(p.get("student_id", "")).strip().upper()
        p_name_ok = _student_name_matches(srow, p.get("student_name", ""))
        if p_sid == sheet_sid and p_name_ok:
            history.append(
                {
                    "payment_id": p["payment_id"],
                    "payment_date": p.get("payment_date", ""),
                    "week_label": p.get("week_label", ""),
                    "method": p.get("method", ""),
                    "amount": float(p.get("amount", 0.0) or 0.0),
                    "status": p.get("verification_status", ""),
                }
            )
        elif (p_sid == sheet_sid) != p_name_ok:
            # Either the ID belongs to this student with a different name, OR name matches under a conflicting ID!
            unreconciled_conflicts += 1

    if unreconciled_conflicts > 0:
        log_payment_audit(
            db, None, "payment_log_id_mismatch", "flagged",
            target_ref=f"{srow['student_id']}:{sheet_sid}",
            detail=f"quarantined_rows={unreconciled_conflicts}",
        )

    return {
        "student_id": srow["student_id"],
        "sheet_student_id": sheet_sid,
        "summary": summary_row,
        "verified_history": history,
        "unreconciled_conflicts": unreconciled_conflicts,
        "id_name_conflict": id_name_conflict,
        "last_sync": db.get_state("sheets_last_sync", "") or "",
        "weekly_rate_etb": 100.0,
        "late_penalty_etb": 0.0,
    }


def get_student_payment_bundle(
    db: Database,
    verified_student_id: str,
) -> Dict[str, Any]:
    """Deprecated alias — strictly delegates to ID-based `get_student_payment_bundle_by_id`."""
    return get_student_payment_bundle_by_id(db, verified_student_id)


def get_link_by_student_name(db: Database, student_name: str) -> Optional[Dict[str, Any]]:
    """
    DISABLED for security: payment authorization and private DM notifications MUST NEVER
    match through normalized names alone. Use `get_link_by_verified_sheet_id()` instead.
    """
    log_payment_audit(db, None, "name_only_lookup_blocked", "denied", detail="use_verified_sheet_id")
    return None


def format_private_payment_bundle(bundle: Dict[str, Any], lang: str = "amharic") -> str:
    if bundle.get("id_name_conflict"):
        return (
            "የተማሪ መለያ ቁጥርና ስም በGoogle Sheets መዝገብ ላይ ስላልተጣጣሙ ለደህንነት ሲባል የክፍያ መረጃው ተይዟል። "
            "እባክህ አስተዳዳሪውን አነጋግር።"
            if lang != "english"
            else "Payment details are temporarily held because the student ID and name do not match on the Google Sheet. Please contact an administrator."
        )
    if bundle.get("error") == "missing_sheet_student_id":
        return (
            "በዋናው የክፍያ መዝገብ ላይ ለዚህ ተማሪ የተረጋገጠ የክፍያ መለያ/መዝገብ አልተገኘም። "
            "ይህ 0 ብር ከፍሏል ማለት አይደለም — መዝገቡን ለማረጋገጥ አስተዳዳሪውን ያነጋግሩ።"
            if lang != "english"
            else "No verified payment-sheet record/ID is mapped for this student. "
            "This does NOT mean 0 ETB paid — please verify with an administrator."
        )
    s = bundle.get("summary")
    if not s:
        return (
            "ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።"
            if lang != "english"
            else "Sorry, I could not find a verified payment record for that student ID right now. Please try again after admin verification."
        )
    paid = float(s.get("paid_amount", 0.0) or 0.0)
    rem = float(s.get("remaining_amount", 0.0) or 0.0)
    weeks = int(s.get("paid_weeks", 0) or 0)
    pct = float(s.get("progress_pct", 0.0) or 0.0)
    method = s.get("payment_method", "") or "-"
    status = s.get("status", "") or "-"
    hist = bundle.get("verified_history") or []
    quarantined = int(bundle.get("unreconciled_conflicts", 0) or 0)
    sync_ts = bundle.get("last_sync") or "n/a"

    if lang == "english":
        lines = [
            f"💰 Your Live Payment Status — {s['full_name']} ({bundle.get('sheet_student_id', '')})",
            f"• Total Paid: {paid:,.0f} ETB ({weeks} weeks paid)",
            f"• Remaining Balance: {rem:,.0f} ETB ({pct:.1f}% of 3,500 ETB)",
            "• Weekly Rate: 100 ETB (no late fee — 30 ETB penalty removed)",
            f"• Status: {status} | Method: {method}",
            f"• Verified ID-matched log entries: {len(hist)}",
        ]
        if hist:
            lines.append("\n🧾 Recorded Payment History (no private TXN IDs shown):")
            for h in hist[-8:]:
                lines.append(f"  - {h['payment_date']} | {h['week_label']} | {h['amount']:,.0f} ETB ({h['method']})")
        if quarantined > 0:
            lines.append(f"\n⚠️ Note: {quarantined} detailed log row(s) have a student ID/name mismatch and are held pending admin reconciliation.")
        lines.append(f"\n🕒 Last Google Sheets sync: {sync_ts}")
        return "\n".join(lines)

    lines = [
        f"💰 የአንተ ቀጥታ የክፍያ መረጃ — {s['full_name']} ({bundle.get('sheet_student_id', '')})",
        f"• የተከፈለ ድምር: {paid:,.0f} ብር ({weeks} ሳምንታት)",
        f"• ቀሪ ሂሳብ: {rem:,.0f} ብር (ከ3,500 ብር {pct:.1f}%)",
        "• ሳምንታዊ መዋጮ: 100 ብር (ቅጣት የለም — የ30 ብር ቅጣት ተነስቷል)",
        f"• ሁኔታ: {status} | መንገድ: {method}",
        f"• በመለያ የተረጋገጡ ዝርዝር ክፍያዎች: {len(hist)}",
    ]
    if hist:
        lines.append("\n🧾 የክፍያ ታሪክ (የግብይት ቁጥር አይታይም):")
        for h in hist[-8:]:
            lines.append(f"  - {h['payment_date']} | {h['week_label']} | {h['amount']:,.0f} ብር ({h['method']})")
    if quarantined > 0:
        lines.append(f"\n⚠️ ማሳሰቢያ: {quarantined} የዝርዝር መዝገብ መስመር(ሮች) የመለያ ቁጥርና ስም ልዩነት ስላላቸው ለአስተዳዳሪ ማረጋገጫ ተይዘዋል።")
    lines.append(f"\n🕒 መጨረሻ Sync: {sync_ts}")
    return "\n".join(lines)
