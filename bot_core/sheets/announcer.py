from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional

from datetime import datetime, timedelta, timezone

from bot_core.database.db import Database
from bot_core.sheets.parser import compute_payment_hash, is_verified_payment_status
from bot_core.sheets.security import get_link_by_verified_sheet_id, log_payment_audit

logger = logging.getLogger(__name__)

SendFn = Callable[[str], Awaitable[Optional[int]]]


def format_payment_announcement(student_name: str, amount: float, week_label: str, total_paid: float | None = None) -> str:
    amt_str = f"{amount:,.0f}" if amount == int(amount) else f"{amount:,.2f}"
    lines = [
        "💰 አዲስ ክፍያ ተመዝግቧል!",
        f"👤 ተማሪ: {student_name}",
        f"💵 የተከፈለው: {amt_str} ብር",
    ]
    if total_paid is not None and total_paid > 0:
        tot_str = f"{total_paid:,.0f}" if total_paid == int(total_paid) else f"{total_paid:,.2f}"
        lines.append(f"📊 ጠቅላላ ክፍያ: {tot_str} ብር")
    elif week_label.strip():
        lines.append(f"📅 የክፍያ ሳምንት: {week_label.strip()}")
    lines.append("👏 መረጃው ከክፍያ ሰንጠረዡ ተረጋግጧል።")
    return "\n".join(lines)


class PaymentAnnouncer:
    """
    Verifies payment records and delivers duplicate-safe Telegram announcements.
    - Never announces pending/rejected payments.
    - Never announces the same payment_id twice (persisted in SQLite).
    - Flags already-announced payments that are later edited for admin review.
    - Never exposes private transaction IDs or receipt numbers.
    """

    def __init__(self, db: Database) -> None:
        self.db = db

    def is_paused(self) -> bool:
        return self.db.get_bool_state("announcements_paused", default=False)

    def pause(self) -> None:
        self.db.set_state("announcements_paused", "true")

    def resume(self) -> None:
        self.db.set_state("announcements_paused", "false")

    def _student_exists(self, student_name: str, student_id: str, known_students: List[Dict[str, Any]]) -> bool:
        """Require verified student_id AND matching name (reject ID↔name mismatches like STU-007/008/009!)."""
        if not known_students:
            return False
        norm = student_name.replace("*", "").strip().lower()
        sid = (student_id or "").strip().lower()
        if not sid or not norm:
            return False
        for s in known_students:
            s_sid = str(s.get("student_id", "")).strip().lower()
            s_name = str(s.get("full_name", "")).replace("*", "").strip().lower()
            if s_sid == sid and s_name == norm:
                return True
        return False

    def validate_payment(
        self,
        payment: Dict[str, Any],
        known_students: List[Dict[str, Any]],
    ) -> tuple[bool, str]:
        pid = str(payment.get("payment_id", "")).strip()
        name = str(payment.get("student_name", "")).strip()
        amount = float(payment.get("amount", 0.0) or 0.0)
        week = str(payment.get("week_label", "")).strip()
        vstatus = str(payment.get("verification_status", "")).strip()
        student_id = str(payment.get("student_id", "")).strip()

        if not pid:
            return False, "missing_payment_id"
        if not name:
            return False, "missing_student_name"
        if amount <= 0:
            return False, "invalid_amount"
        if not week:
            return False, "missing_week"
        if not is_verified_payment_status(vstatus):
            return False, f"not_verified:{vstatus or 'empty'}"
        if not self._student_exists(name, student_id, known_students):
            return False, "student_not_in_registry"
        return True, "ok"

    async def process_payment(
        self,
        payment: Dict[str, Any],
        known_students: List[Dict[str, Any]],
        send_fn: Optional[SendFn] = None,
        seed_only: bool = False,
    ) -> Dict[str, Any]:
        pid = str(payment.get("payment_id", "")).strip()
        name = str(payment.get("student_name", "")).strip()
        amount = float(payment.get("amount", 0.0) or 0.0)
        week = str(payment.get("week_label", "")).strip()
        vstatus = str(payment.get("verification_status", "")).strip()
        rhash = payment.get("record_hash") or compute_payment_hash(pid, name, amount, week, vstatus)

        valid, reason = self.validate_payment(payment, known_students)
        if not valid:
            return {"payment_id": pid, "action": "rejected", "reason": reason}

        existing = self.db.get_notification(pid)
        if existing:
            if existing["delivery_status"] == "sent":
                if existing["record_hash"] and existing["record_hash"] != rhash:
                    self.db.upsert_notification(
                        payment_id=pid,
                        student_name=name,
                        amount=amount,
                        week_label=week,
                        record_hash=rhash,
                        delivery_status="flagged_edit",
                        last_error="Payment record modified after announcement; flagged for admin review.",
                    )
                    self.db.add_pending_question(
                        question=f"Payment {pid} ({name}, {amount:,.0f} ETB, {week}) was edited after announcement.",
                        category="payment_edit",
                        reason="record_hash_changed",
                    )
                    return {"payment_id": pid, "action": "flagged_edit"}
                return {"payment_id": pid, "action": "duplicate_skipped"}
            if existing["delivery_status"] == "flagged_edit":
                return {"payment_id": pid, "action": "already_flagged"}
            if existing["delivery_status"] == "skipped" and not seed_only:
                return {"payment_id": pid, "action": "already_baselined"}

        if seed_only:
            self.db.upsert_notification(
                payment_id=pid,
                student_name=name,
                amount=amount,
                week_label=week,
                record_hash=rhash,
                delivery_status="skipped",
                last_error="Historical baseline record imported before live announcements started.",
            )
            return {"payment_id": pid, "action": "baselined"}

        if self.is_paused():
            return {"payment_id": pid, "action": "paused"}

        if send_fn is None:
            return {"payment_id": pid, "action": "no_sender"}

        msg_text = format_payment_announcement(name, amount, week)
        try:
            tg_msg_id = await send_fn(msg_text)
            self.db.upsert_notification(
                payment_id=pid,
                student_name=name,
                amount=amount,
                week_label=week,
                record_hash=rhash,
                delivery_status="sent",
                telegram_message_id=tg_msg_id,
                last_error="",
            )
            return {"payment_id": pid, "action": "announced", "telegram_message_id": tg_msg_id}
        except Exception as exc:
            logger.exception("Failed to send announcement for %s", pid)
            self.db.upsert_notification(
                payment_id=pid,
                student_name=name,
                amount=amount,
                week_label=week,
                record_hash=rhash,
                delivery_status="failed",
                last_error=str(exc)[:300],
            )
            return {"payment_id": pid, "action": "failed", "error": str(exc)}

    # -------- Part 4 Persistent Private DM Delivery Queue & Restart Recovery --------
    def enqueue_private_notification(
        self,
        payment: Dict[str, Any],
        target_tg_user_id: int,
        student_id: str = "",
    ) -> Dict[str, Any]:
        """Enqueue a verified payment private DM notification (strictly rejects pending/rejected)."""
        pid = str(payment.get("payment_id", "")).strip()
        name = str(payment.get("student_name", "")).strip()
        amount = float(payment.get("amount", 0.0) or 0.0)
        week = str(payment.get("week_label", "")).strip()
        pdate = str(payment.get("payment_date", "")).strip()
        vstatus = str(payment.get("verification_status", "")).strip()
        rhash = payment.get("record_hash") or compute_payment_hash(pid, name, amount, week, vstatus)

        if not pid or not name or amount <= 0 or not is_verified_payment_status(vstatus):
            log_payment_audit(self.db, None, "payment_rejected", "skipped", target_ref=pid, detail=f"status={vstatus}")
            return {"action": "rejected", "reason": f"not_verified:{vstatus or 'empty'}"}

        delivery_id = f"private_dm:{pid}:{target_tg_user_id}"
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.db._lock:
            existing = self.db._conn.execute(
                "SELECT * FROM notification_delivery_queue WHERE delivery_id = ?", (delivery_id,)
            ).fetchone()
            if existing:
                if existing["status"] == "sent" and existing["record_hash"] and existing["record_hash"] != rhash:
                    self.db._conn.execute(
                        "UPDATE notification_delivery_queue SET status='flagged_edit', last_error=?, updated_at=? WHERE delivery_id=?",
                        ("Payment edited after private confirmation; flagged for admin review.", now_iso, delivery_id),
                    )
                    self.db._conn.commit()
                    log_payment_audit(self.db, None, "edit_flagged", "flagged", target_ref=pid)
                    return {"action": "flagged_edit", "delivery_id": delivery_id}
                return {"action": "duplicate_skipped", "delivery_id": delivery_id}

            msg_text = (
                f"✅ ክፍያህ ተረጋግጧል!\n\n"
                f"• መጠን: {amount:,.0f} ብር\n"
                f"• ቀን: {pdate or 'n/a'}\n"
                f"• ሳምንት: {week or '-'}\n"
                f"• ማጣቀሻ መለያ: {pid}\n\n"
                "መረጃው ከተረጋገጠው Google Sheets መዝገብ ተልኳል።"
            )
            self.db._conn.execute(
                """
                INSERT INTO notification_delivery_queue(
                    delivery_id, payment_id, channel, target_chat_id, student_id,
                    message_text, record_hash, status, attempts, max_attempts,
                    next_retry_at, created_at, updated_at
                ) VALUES (?, ?, 'private_dm', ?, ?, ?, ?, 'pending', 0, 5, ?, ?, ?)
                """,
                (delivery_id, pid, str(target_tg_user_id), student_id, msg_text, rhash, now_iso, now_iso, now_iso),
            )
            self.db._conn.commit()
        return {"action": "enqueued", "delivery_id": delivery_id}

    async def flush_delivery_queue(
        self,
        send_to_chat_fn: Callable[[str, str], Awaitable[Optional[int]]],
        limit: int = 20,
    ) -> Dict[str, int]:
        """Deliver pending/due retry_wait notifications with exponential backoff & restart recovery."""
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat(timespec="seconds")
        with self.db._lock:
            rows = self.db._conn.execute(
                """
                SELECT * FROM notification_delivery_queue
                WHERE status IN ('pending', 'retry_wait') AND (next_retry_at = '' OR next_retry_at <= ?)
                ORDER BY created_at ASC LIMIT ?
                """,
                (now_iso, limit),
            ).fetchall()

        stats = {"sent": 0, "retry_wait": 0, "failed": 0}
        for r in rows:
            attempts = int(r["attempts"]) + 1
            try:
                tg_msg_id = await send_to_chat_fn(str(r["target_chat_id"]), str(r["message_text"]))
                with self.db._lock:
                    self.db._conn.execute(
                        "UPDATE notification_delivery_queue SET status='sent', attempts=?, telegram_message_id=?, last_error='', updated_at=? WHERE delivery_id=?",
                        (attempts, tg_msg_id, now_iso, r["delivery_id"]),
                    )
                    self.db._conn.commit()
                log_payment_audit(self.db, None, "notify_sent", "sent", target_ref=r["payment_id"])
                stats["sent"] += 1
            except Exception as exc:
                max_att = int(r["max_attempts"] or 5)
                if attempts >= max_att:
                    new_status = "failed"
                    next_retry = ""
                    log_payment_audit(self.db, None, "notify_failed", "error", target_ref=r["payment_id"], detail=str(exc)[:120])
                    stats["failed"] += 1
                else:
                    backoff_sec = min(3600, 30 * (2 ** (attempts - 1)))
                    new_status = "retry_wait"
                    next_retry = (now_dt + timedelta(seconds=backoff_sec)).isoformat(timespec="seconds")
                    log_payment_audit(self.db, None, "notify_retry", "error", target_ref=r["payment_id"], detail=f"attempt={attempts}")
                    stats["retry_wait"] += 1
                with self.db._lock:
                    self.db._conn.execute(
                        "UPDATE notification_delivery_queue SET status=?, attempts=?, next_retry_at=?, last_error=?, updated_at=? WHERE delivery_id=?",
                        (new_status, attempts, next_retry, str(exc)[:250], now_iso, r["delivery_id"]),
                    )
                    self.db._conn.commit()
        return stats

    async def process_batch(
        self,
        payments: List[Dict[str, Any]],
        known_students: List[Dict[str, Any]],
        send_fn: Optional[SendFn] = None,
        seed_only: bool = False,
    ) -> List[Dict[str, Any]]:
        results = []
        for p in payments:
            results.append(await self.process_payment(p, known_students, send_fn=send_fn, seed_only=seed_only))
        return results

    async def process_summary_diff(
        self,
        previous_students: List[Dict[str, Any]],
        current_students: List[Dict[str, Any]],
        send_fn: Optional[SendFn] = None,
    ) -> List[Dict[str, Any]]:
        """
        Detect verified payment increases on the authoritative 'ዋና ማጠቃለያ' dashboard.
        Uses deterministic event IDs (DASH:<student_id>:<old_paid>-><new_paid>) in
        notification_log so restarts, duplicate webhooks, or repeated syncs NEVER
        announce the same payment twice.
        """
        if not previous_students or not current_students:
            return []

        prev_by_key: Dict[str, Dict[str, Any]] = {}
        for s in previous_students:
            norm = s.get("full_name", "").replace("*", "").strip().lower()
            if norm:
                prev_by_key[norm] = s
            sid = str(s.get("student_id", "")).strip().lower()
            if sid:
                prev_by_key[f"id:{sid}"] = s

        results: List[Dict[str, Any]] = []
        for cur in current_students:
            name = str(cur.get("full_name", "")).replace("*", "").strip()
            if not name:
                continue
            sid = str(cur.get("student_id", "")).strip()
            prev = prev_by_key.get(name.lower()) or prev_by_key.get(f"id:{sid.lower()}")
            if not prev:
                # Newly added student who already has paid_amount > 0
                old_paid, old_weeks = 0.0, 0
            else:
                old_paid = float(prev.get("paid_amount", 0.0) or 0.0)
                old_weeks = int(prev.get("paid_weeks", 0) or 0)

            new_paid = float(cur.get("paid_amount", 0.0) or 0.0)
            new_weeks = int(cur.get("paid_weeks", 0) or 0)
            week_label = str(cur.get("paid_week_label", "")).strip()
            delta = round(new_paid - old_paid, 2)

            if delta == 0:
                continue

            event_id = f"DASH:{sid or name}:w{old_weeks}->{new_weeks}:{new_paid:.0f}"
            rhash = compute_payment_hash(event_id, name, delta, week_label, "ተረጋግጧል")

            if delta < 0:
                # Payment decreased / corrected — flag for admin, do NOT announce
                if not self.db.get_notification(event_id):
                    self.db.upsert_notification(
                        payment_id=event_id,
                        student_name=name,
                        amount=delta,
                        week_label=week_label,
                        record_hash=rhash,
                        delivery_status="flagged_edit",
                        last_error=f"Dashboard paid amount decreased from {old_paid:,.0f} to {new_paid:,.0f} ETB.",
                    )
                    self.db.add_pending_question(
                        question=f"Dashboard correction: {name} changed {old_paid:,.0f} -> {new_paid:,.0f} ETB ({week_label}).",
                        category="payment_edit",
                        reason="dashboard_decrease",
                    )
                results.append({"payment_id": event_id, "action": "flagged_decrease", "student_name": name, "delta": delta})
                continue

            if self.db.get_notification(event_id):
                results.append({"payment_id": event_id, "action": "duplicate_skipped", "student_name": name})
                continue

            if self.is_paused():
                results.append({"payment_id": event_id, "action": "paused", "student_name": name})
                continue

            if send_fn is None:
                results.append({"payment_id": event_id, "action": "no_sender", "student_name": name})
                continue

            msg_text = format_payment_announcement(name, delta, week_label, total_paid=new_paid)
            try:
                tg_msg_id = await send_fn(msg_text)
                self.db.upsert_notification(
                    payment_id=event_id,
                    student_name=name,
                    amount=delta,
                    week_label=week_label,
                    record_hash=rhash,
                    delivery_status="sent",
                    telegram_message_id=tg_msg_id,
                    last_error="",
                )
                results.append(
                    {
                        "payment_id": event_id,
                        "action": "announced",
                        "student_name": name,
                        "delta": delta,
                        "new_total": new_paid,
                        "telegram_message_id": tg_msg_id,
                    }
                )
            except Exception as exc:
                logger.warning("Failed to send dashboard payment announcement %s: %s", event_id, exc)
                self.db.upsert_notification(
                    payment_id=event_id,
                    student_name=name,
                    amount=delta,
                    week_label=week_label,
                    record_hash=rhash,
                    delivery_status="failed",
                    last_error=str(exc)[:300],
                )
                results.append({"payment_id": event_id, "action": "failed", "error": str(exc)})

        return results
