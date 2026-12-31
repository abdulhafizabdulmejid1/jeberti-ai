from __future__ import annotations

import io
import json
import logging
import time
from datetime import datetime, timezone
from typing import Awaitable, Callable, Dict, Optional, Set

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot_core.admin.broadcast import (
    approve_broadcast_wording,
    cancel_broadcast_job_v2,
    create_broadcast_draft,
    execute_unified_broadcast,
    format_broadcast_confirmation,
    get_broadcast_job,
    improve_broadcast_draft,
    list_broadcast_history,
    list_failed_deliveries,
    set_broadcast_destinations,
    update_broadcast_draft_text,
)
from bot_core.admin.dashboard import (
    cancel_broadcast_job,
    create_broadcast_job,
    create_db_backup,
    execute_broadcast_job,
    format_admin_overview,
    format_user_stats,
    get_admin_dashboard_overview,
    get_user_stats,
    list_registered_groups,
    list_users_paginated,
    log_system_error,
    register_group,
    verify_student_display_name,
)
from bot_core.admin.service import AdminService
from bot_core.ai.engine import ConversationEngine
from bot_core.ai.personality import Intent, detect_intent
from bot_core.ai.tts import synthesize_amharic_voice
from bot_core.bot.formatter import (
    format_help,
    format_payment_summary,
    format_start,
    format_status,
)
from bot_core.bot.menus import (
    BTN_ABOUT,
    BTN_ANNOUNCEMENTS,
    BTN_CHAT,
    BTN_FAREWELL,
    BTN_PAYMENT,
    BTN_SCHOOL,
    BTN_STUDENTS,
    MAIN_MENU_BUTTONS,
    build_admin_inline_keyboard,
    build_main_reply_keyboard,
)
from bot_core.config.settings import Settings
from bot_core.database.db import Database
from bot_core.fun.chaos import (
    flip_coin_or_spin,
    get_crazy_debate,
    get_fortune,
    get_opt_in_roast,
    start_bluff_game,
    start_pop_emoji,
    start_story_chaos,
    start_word_chain,
)
from bot_core.fun.enka import is_enka_active, is_enka_trigger, start_enka_bot_leads
from bot_core.fun.games import (
    clear_active_game,
    format_weekly_badges,
    format_weekly_leaderboard,
    pick_fresh_joke,
    pick_wyr,
    start_bizmath_game,
    start_emoji_game,
    start_english_battle,
    start_pitch_game,
    start_riddle_game,
)
from bot_core.fun.personalizer import should_jump_in_smart_quiet, update_user_style_profile
from bot_core.knowledge.directory import (
    format_individual_payment,
    format_student_public_reply,
    format_teacher_reply,
    is_restricted_student_pii_request,
    match_sheet_student,
    restricted_pii_refusal,
    search_students,
    search_teachers,
)
from bot_core.sheets.announcer import PaymentAnnouncer
from bot_core.sheets.security import (
    format_private_payment_bundle,
    get_student_payment_bundle,
    get_verified_link,
    link_student_telegram,
    log_payment_audit,
    unlink_student_telegram,
)

logger = logging.getLogger(__name__)

SyncFn = Callable[[], Awaitable[dict]]


def build_router(
    settings: Settings,
    db: Database,
    engine: ConversationEngine,
    admin: AdminService,
    announcer: PaymentAnnouncer,
    sync_sheets_fn: SyncFn,
    bot_user_id_holder: Dict[str, int | None],
) -> Router:
    router = Router()

    last_user_ts: Dict[int, float] = {}
    last_group_ts: Dict[int, float] = {}
    seen_msg_keys: Set[tuple[int, int]] = set()

    def _is_duplicate_or_cooled(msg: Message) -> bool:
        key = (msg.chat.id, msg.message_id)
        if key in seen_msg_keys:
            return True
        if len(seen_msg_keys) > 2000:
            seen_msg_keys.clear()
        seen_msg_keys.add(key)

        now = time.monotonic()
        uid = msg.from_user.id if msg.from_user else 0
        if msg.chat.type in {"group", "supergroup"}:
            if now - last_group_ts.get(msg.chat.id, 0.0) < settings.group_cooldown_seconds:
                return True
            last_group_ts[msg.chat.id] = now
        if uid and now - last_user_ts.get(uid, 0.0) < settings.user_cooldown_seconds:
            return True
        if uid:
            last_user_ts[uid] = now
        return False

    def _track_bot_user(msg: Message, has_started: bool = False) -> None:
        if not msg.from_user or msg.from_user.is_bot:
            return
        uid = int(msg.from_user.id)
        fname = (getattr(msg.from_user, "first_name", "") or "").strip()
        dname = (getattr(msg.from_user, "full_name", "") or fname or "").strip()
        uname = (getattr(msg.from_user, "username", "") or "").strip()
        is_dm = getattr(msg.chat, "type", "") == "private"
        priv_chat_id = str(msg.chat.id) if is_dm else ""
        default_mode = "admin" if admin.is_authorized(uid) else "user"
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            with db._lock:
                db._conn.execute(
                    """
                    INSERT INTO bot_users(
                        user_id, first_name, display_name, username,
                        first_seen_at, first_started_at, last_seen_at,
                        has_started, private_chat_id, can_receive_pm, is_blocked,
                        interaction_status, total_messages, admin_mode
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'active', 1, ?)
                    ON CONFLICT(user_id) DO UPDATE SET
                        first_name=CASE WHEN excluded.first_name != '' THEN excluded.first_name ELSE COALESCE(bot_users.first_name, '') END,
                        display_name=CASE WHEN excluded.display_name != '' THEN excluded.display_name ELSE bot_users.display_name END,
                        username=CASE WHEN excluded.username != '' THEN excluded.username ELSE bot_users.username END,
                        last_seen_at=excluded.last_seen_at,
                        has_started=CASE WHEN excluded.has_started = 1 THEN 1 ELSE bot_users.has_started END,
                        first_started_at=CASE
                            WHEN (bot_users.first_started_at IS NULL OR bot_users.first_started_at = '') AND excluded.has_started = 1
                            THEN excluded.first_started_at ELSE bot_users.first_started_at END,
                        private_chat_id=CASE WHEN excluded.private_chat_id != '' THEN excluded.private_chat_id ELSE COALESCE(bot_users.private_chat_id, '') END,
                        can_receive_pm=CASE WHEN excluded.private_chat_id != '' THEN 1 ELSE bot_users.can_receive_pm END,
                        is_blocked=CASE WHEN excluded.private_chat_id != '' THEN 0 ELSE bot_users.is_blocked END,
                        interaction_status=CASE WHEN excluded.private_chat_id != '' THEN 'active' ELSE bot_users.interaction_status END,
                        total_messages=bot_users.total_messages + 1
                    """,
                    (
                        uid, fname, dname, uname,
                        now_iso, now_iso if has_started else "", now_iso,
                        1 if has_started else 0, priv_chat_id,
                        1 if is_dm else 1, default_mode,
                    ),
                )
                db._conn.commit()
        except Exception as exc:
            logger.warning("bot_users tracking failed for uid=%s: %s", uid, exc)

    def _is_real_admin(msg: Message) -> bool:
        uid = msg.from_user.id if msg.from_user else None
        return admin.is_authorized(uid)

    def _require_admin(msg: Message) -> bool:
        uid = msg.from_user.id if msg.from_user else None
        if not admin.is_authorized(uid):
            return False
        # Respect admin <-> user mode toggle for previewing user experience
        try:
            with db._lock:
                row = db._conn.execute("SELECT admin_mode FROM bot_users WHERE user_id = ?", (int(uid),)).fetchone()
                if row and row["admin_mode"] == "user":
                    return False
        except Exception:
            pass
        return True

    def _send_group_kb(draft_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="✅ Confirm & Post", callback_data=f"sg_ok:{draft_id}"),
                    InlineKeyboardButton(text="✏️ Edit", callback_data=f"sg_edit:{draft_id}"),
                ],
                [
                    InlineKeyboardButton(text="🔄 Regenerate", callback_data=f"sg_regen:{draft_id}"),
                    InlineKeyboardButton(text="❌ Cancel", callback_data=f"sg_cancel:{draft_id}"),
                ],
            ]
        )

    def _broadcast_job_kb(job_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="✅ Confirm & Send", callback_data=f"bc_ok:{job_id}"),
                    InlineKeyboardButton(text="❌ Cancel", callback_data=f"bc_cancel:{job_id}"),
                ]
            ]
        )

    def _get_admin_mode(uid: int | None) -> str:
        if not uid:
            return "user"
        try:
            with db._lock:
                row = db._conn.execute("SELECT admin_mode FROM bot_users WHERE user_id = ?", (int(uid),)).fetchone()
                if row and row["admin_mode"] in {"admin", "user"}:
                    return str(row["admin_mode"])
        except Exception:
            pass
        return "admin" if admin.is_authorized(uid) else "user"

    def _build_admin_overview_text() -> str:
        ov = get_admin_dashboard_overview(
            db,
            gemini_status=getattr(engine.llm, "last_status", "configured" if engine.llm.is_configured() else "missing_key"),
            gemini_model=settings.gemini_model,
            sheets_auth_mode=admin.sheets.auth_mode,
            announcements_paused=announcer.is_paused(),
        )
        return format_admin_overview(ov)

    def _format_users_page_text(page: int = 1, search: str = "") -> tuple[str, InlineKeyboardMarkup | None]:
        res = list_users_paginated(db, page=page, per_page=10, search=search)
        hdr = f"👥 Bot Users (/start) — Total: {res['total']} (Page {res['page']}/{res['total_pages']})"
        if search:
            hdr += f" | Search: {search}"
        if not res["users"]:
            return hdr + "\n\nNo matching users found.", None
        lines = [hdr]
        start_idx = (res["page"] - 1) * 10 + 1
        for i, r in enumerate(res["users"], start_idx):
            nm = r["display_name"] or r.get("first_name") or r["username"] or str(r["user_id"])
            st = "BLOCKED" if (r["is_blocked"] or not r.get("can_receive_pm", 1)) else "DM ok"
            uname = f" @{r['username']}" if r["username"] else ""
            last_t = str(r.get("last_seen_at") or "-")[:16].replace("T", " ")
            lines.append(f"{i}. {nm}{uname} | ID: {r['user_id']} | last: {last_t} | msgs={r['total_messages']} | {st}")
        lines.append("\nℹ️ Timestamps show last interaction (Telegram does not expose live online status).")
        nav: list[InlineKeyboardButton] = []
        if res["page"] > 1:
            nav.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"adm:users:{res['page'] - 1}"))
        if res["page"] < res["total_pages"]:
            nav.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"adm:users:{res['page'] + 1}"))
        rows = [nav] if nav else []
        rows.append([InlineKeyboardButton(text="🔙 Overview", callback_data="adm:overview")])
        return "\n".join(lines)[:4000], InlineKeyboardMarkup(inline_keyboard=rows)

    def _format_pending_text() -> str:
        data = admin.list_pending(limit=6)
        lines = ["🗂 ለአስተዳደር ግምገማ የቀረቡ:"]
        if data["disputed_facts"]:
            lines.append("\n⚠️ ግጭት/ማረጋገጫ የሚፈልጉ መረጃዎች:")
            for f in data["disputed_facts"]:
                lines.append(f"• {f['fact_id']} [{f['status']}] {f['subject']}")
        if data["open_questions"]:
            lines.append("\n❓ ያልተመለሱ/Escalate የሆኑ ጥያቄዎች:")
            for q in data["open_questions"]:
                lines.append(f"• #{q['id']} ({q['category']}): {q['question'][:90]}")
        if data["failed_notifications"]:
            lines.append("\n❌ ያልተላኩ የክፍያ ማስታወቂያዎች:")
            for n in data["failed_notifications"]:
                lines.append(f"• {n['payment_id']} ({n['student_name']}): {n['last_error'][:60]}")
        if data["flagged_edits"]:
            lines.append("\n🚩 ከማስታወቂያ በኋላ የተስተካከሉ ክፍያዎች:")
            for n in data["flagged_edits"]:
                lines.append(f"• {n['payment_id']} ({n['student_name']}, {n['amount']:,.0f} ETB)")
        if len(lines) == 1:
            lines.append("\nምንም ክፍት ጉዳይ የለም።")
        return "\n".join(lines)

    async def _send_private_payment_reply(msg: Message) -> None:
        if msg.chat.type in {"group", "supergroup"}:
            log_payment_audit(db, msg.from_user.id if msg.from_user else None, "group_lookup_redirected", "denied", detail="menu_or_cmd")
            await msg.reply("🔒 የግል የክፍያ መረጃህን ለመጠበቅ እባክህ በግል መልእክት (DM) /my_payments ብለህ ጠይቀኝ።")
            return
        uid = msg.from_user.id if msg.from_user else None
        link = get_verified_link(db, uid)
        if not link:
            log_payment_audit(db, uid, "unauthorized_denied", "denied", detail="menu_or_cmd_unlinked")
            await msg.reply(
                "🔒 መጀመሪያ የTelegram መለያህ ከተማሪ መዝገብ ጋር በአስተዳዳሪ መረጋገጥ አለበት። "
                "(በግሩፕ ውስጥ ፋይዳ ቁጥር አትላክ!)"
            )
            return
        try:
            sync_res = await sync_sheets_fn()
            if not sync_res.get("ok"):
                await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
                return
        except Exception:
            await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
            return
        bundle = get_student_payment_bundle(db, link["student_id"])
        log_payment_audit(db, uid, "self_lookup", "allowed", target_ref=link["student_id"])
        await msg.reply(format_private_payment_bundle(bundle))

    async def _improve_group_draft(raw_text: str) -> str:
        prompt = (
            "Improve this Telegram announcement for the Aljeberti Grade 8 Farewell group (@aljeberti8). "
            "Fix spelling/grammar, keep formatting clean and respectful, keep the EXACT SAME language and meaning, "
            "and use 'ሚኒስትሪ' (not 'ሚኒ'). NEVER invent dates, amounts, names, or new rules. "
            "Output ONLY the final improved announcement text.\n\nRAW DRAFT:\n" + raw_text
        )
        try:
            return await engine.llm.generate(
                "You are JEBERTI AI, an expert Amharic/English announcement editor.",
                prompt,
                temperature=0.35,
            )
        except Exception:
            return raw_text

    async def _reject_non_admin(msg: Message) -> None:
        await msg.reply("⛔ ይህ ትእዛዝ ለተረጋገጡ አስተዳዳሪዎች ብቻ የተፈቀደ ነው።")

    # ---------------- Public Commands ----------------
    @router.message(Command("start"))
    async def cmd_start(msg: Message) -> None:
        _track_bot_user(msg, has_started=True)
        kb = build_main_reply_keyboard() if msg.chat.type == "private" else None
        await msg.reply(format_start(), reply_markup=kb)

    @router.message(Command("help"))
    async def cmd_help(msg: Message) -> None:
        await msg.reply(format_help(is_admin=_require_admin(msg)))

    @router.message(Command("about"))
    async def cmd_about(msg: Message) -> None:
        fact = db.get_fact("FACT-001")
        await msg.reply(fact["info"] if fact else format_start())

    @router.message(Command("rules"))
    async def cmd_rules(msg: Message) -> None:
        f_rule = db.get_fact("FACT-015")
        f_pol = db.get_fact("FACT-011")
        f_dead = db.get_fact("FACT-008")
        parts = ["📜 የፕሮጀክቱና የግሩፑ ደንቦች:"]
        if f_rule:
            parts.append(f"\n1) {f_rule['info']}")
        if f_dead:
            parts.append(f"\n2) {f_dead['info']}")
        if f_pol:
            parts.append(f"\n3) {f_pol['info']}")
        await msg.reply("\n".join(parts))

    @router.message(Command("trip"))
    async def cmd_trip(msg: Message) -> None:
        parts = ["🚌 የሃዋሳ ጉዞ መረጃ:"]
        for fid in ("FACT-002", "FACT-003", "FACT-004", "FACT-005"):
            f = db.get_fact(fid)
            if f:
                parts.append(f"\n• {f['info']}")
        await msg.reply("\n".join(parts))

    @router.message(Command("my_payments"))
    async def cmd_my_payments(msg: Message) -> None:
        _track_bot_user(msg)
        if msg.chat.type in {"group", "supergroup"}:
            log_payment_audit(db, msg.from_user.id if msg.from_user else None, "group_lookup_redirected", "denied", detail="/my_payments")
            await msg.reply("🔒 የግል የክፍያ መረጃህን ለመጠበቅ እባክህ በግል መልእክት (DM) /my_payments ብለህ ጠይቀኝ።")
            return
        uid = msg.from_user.id if msg.from_user else None
        link = get_verified_link(db, uid)
        if not link:
            log_payment_audit(db, uid, "unauthorized_denied", "denied", detail="/my_payments_unlinked")
            await msg.reply(
                "🔒 መጀመሪያ የTelegram መለያህ ከተማሪ መዝገብ ጋር በአስተዳዳሪ መረጋገጥ አለበት። "
                "(በግሩፕ ውስጥ ፋይዳ ቁጥር አትላክ!)"
            )
            return
        try:
            sync_res = await sync_sheets_fn()
            if not sync_res.get("ok"):
                await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
                return
        except Exception:
            await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
            return
        bundle = get_student_payment_bundle(db, link["student_id"])
        log_payment_audit(db, uid, "self_lookup", "allowed", target_ref=link["student_id"])
        await msg.reply(format_private_payment_bundle(bundle))

    @router.message(Command("link_student"))
    async def cmd_link_student(msg: Message, command: CommandObject) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        parts = (command.args or "").split()
        if len(parts) < 2 or not parts[0].isdigit():
            await msg.reply("አጠቃቀም: /link_student <telegram_user_id> <ROS-002|STU-001>")
            return
        ok, text_res = link_student_telegram(db, int(parts[0]), parts[1], int(msg.from_user.id))
        await msg.reply(("✅ " if ok else "⚠️ ") + text_res)

    @router.message(Command("unlink_student"))
    async def cmd_unlink_student(msg: Message, command: CommandObject) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        arg = (command.args or "").strip()
        if not arg.isdigit():
            await msg.reply("አጠቃቀም: /unlink_student <telegram_user_id>")
            return
        changed = unlink_student_telegram(db, int(arg), int(msg.from_user.id))
        await msg.reply("✅ Link revoked." if changed else "⚠️ No link found for that ID.")

    @router.message(Command("pay_lookup"))
    async def cmd_pay_lookup(msg: Message, command: CommandObject) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        if msg.chat.type in {"group", "supergroup"}:
            await msg.reply("🔒 እባክህ /pay_lookup በግል መልእክት (DM) ብቻ ተጠቀም።")
            return
        query = (command.args or "").strip()
        if not query:
            await msg.reply("አጠቃቀም: /pay_lookup <የተማሪ ስም>")
            return
        try:
            sync_res = await sync_sheets_fn()
            if not sync_res.get("ok"):
                await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
                return
        except Exception:
            await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
            return
        students = db.get_students_snapshot()
        m_res = match_sheet_student(students, db, query)
        if m_res["status"] == "exact":
            sheet_sid = str(m_res["matches"][0].get("student_id", "")).strip().upper()
            with db._lock:
                srow = db._conn.execute(
                    "SELECT student_id FROM students WHERE UPPER(sheet_student_id) = ?", (sheet_sid,)
                ).fetchone()
            if not srow:
                await msg.reply(f"⚠️ No verified internal ROS student_id mapped to {sheet_sid}. Admin must verify mapping first.")
                return
            log_payment_audit(db, int(msg.from_user.id), "admin_lookup", "allowed", target_ref=srow["student_id"])
            await msg.reply(format_private_payment_bundle(get_student_payment_bundle(db, srow["student_id"])))
        elif m_res["status"] == "multiple":
            await msg.reply("Multiple matches:\n" + "\n".join(f"• {s['full_name']}" for s in m_res["matches"]))
        elif m_res["status"] == "suspected":
            await msg.reply("Suspected: " + ", ".join(s["full_name"] for s in m_res["suspected"]))
        else:
            await msg.reply("Not found on live dashboard.")

    @router.message(Command("payment"))
    async def cmd_payment(msg: Message, command: CommandObject) -> None:
        _track_bot_user(msg)
        query = (command.args or "").strip()
        if query:
            # Individual student payment lookup is restricted to authorized admins in DM
            # or to the linked student's own record!
            if msg.chat.type in {"group", "supergroup"}:
                log_payment_audit(db, msg.from_user.id if msg.from_user else None, "group_lookup_redirected", "denied", detail="/payment <name>")
                await msg.reply("🔒 የግል የክፍያ መረጃ በግሩፑ ውስጥ አይታይም — እባክህ በDM /my_payments ይጠቀሙ።")
                return
            if not _require_admin(msg):
                uid = msg.from_user.id if msg.from_user else None
                link = get_verified_link(db, uid)
                if not link:
                    log_payment_audit(db, uid, "unauthorized_denied", "denied", detail="/payment <name>")
                    await msg.reply("🔒 የሌላ ተማሪ የክፍያ መረጃ መመልከት አይቻልም። የራስህን ለማየት በDM /my_payments ተጠቀም።")
                    return
                await msg.reply(format_private_payment_bundle(get_student_payment_bundle(db, link["student_id"])))
                return
        try:
            sync_res = await sync_sheets_fn()
            if not sync_res.get("ok"):
                await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
                return
        except Exception as exc:
            logger.warning("Live refresh in /payment failed: %s", exc)
            await msg.reply("ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።")
            return
        students = db.get_students_snapshot()
        last_sync = db.get_state("sheets_last_sync", "") or ""
        disc = db.get_state("sheets_discrepancies", "") or ""
        if query and _require_admin(msg):
            m_res = match_sheet_student(students, db, query)
            if m_res["status"] == "exact":
                sheet_sid = str(m_res["matches"][0].get("student_id", "")).strip().upper()
                with db._lock:
                    srow = db._conn.execute(
                        "SELECT student_id FROM students WHERE UPPER(sheet_student_id) = ?", (sheet_sid,)
                    ).fetchone()
                if not srow:
                    await msg.reply(f"⚠️ No verified internal ROS student_id mapped to {sheet_sid}.")
                    return
                await msg.reply(format_private_payment_bundle(get_student_payment_bundle(db, srow["student_id"])))
                return
            if m_res["status"] == "multiple":
                opts = "\n".join(f"• {st['full_name']}" for st in m_res["matches"])
                await msg.reply(f"ተመሳሳይ ስሞች ተገኝተዋል — ሙሉ ስም ጻፍ:\n{opts}")
                return
            if m_res["status"] == "suspected":
                opts = ", ".join(st["full_name"] for st in m_res["suspected"])
                await msg.reply(f"ትክክለኛ ስም አላገኘሁም። የጠረጠርኩት: {opts}")
                return
            await msg.reply("በGoogle Sheets ውስጥ ይህ ስም አልተገኘም።")
            return
        await msg.reply(format_payment_summary(students, last_sync, disc))

    @router.message(Command("student"))
    async def cmd_student(msg: Message, command: CommandObject) -> None:
        _track_bot_user(msg)
        query = (command.args or "").strip()
        if not query:
            await msg.reply("አጠቃቀም: /student <የተማሪ ስም>")
            return
        if is_restricted_student_pii_request(query):
            await msg.reply(restricted_pii_refusal())
            return
        res = search_students(db, query, limit=4)
        if len(res["students"]) == 1:
            await msg.reply(format_student_public_reply(res["students"][0]))
        elif len(res["students"]) > 1:
            opts = "\n".join(
                f"{i+1}. {s['amharic_name'] + ' — ' if s['amharic_name'] else ''}{s['display_name']}"
                for i, s in enumerate(res["students"])
            )
            await msg.reply(f"ከአንድ በላይ ተማሪዎች ተገኝተዋል — የትኛውን ነው የጠየቅከው?\n{opts}")
        elif res["suspected"]:
            await msg.reply(f"ትክክለኛ ስም አላገኘሁም። የጠረጠርኩት: {', '.join(res['suspected'])}")
        else:
            await msg.reply("ስለዚህ ተማሪ የተረጋገጠ መረጃ አልተገኘም።")

    @router.message(Command("teacher"))
    async def cmd_teacher(msg: Message, command: CommandObject) -> None:
        _track_bot_user(msg)
        query = (command.args or "").strip()
        if not query:
            await msg.reply("አጠቃቀም: /teacher <የመምህር ስም ወይም ትምህርት> (ምሳሌ: /teacher Tagese ወይም /teacher Science)")
            return
        res = search_teachers(db, query)
        await msg.reply(format_teacher_reply(res))

    @router.message(Command("organizers"))
    async def cmd_organizers(msg: Message) -> None:
        f = db.get_fact("FACT-012")
        await msg.reply(
            f["info"] if f else "የአስተዳዳሪዎች ዝርዝር ለጊዜው በማረጋገጫ ላይ ነው።"
        )

    @router.message(Command("report"))
    async def cmd_report(msg: Message) -> None:
        await msg.reply(
            "📩 ችግር፣ ቅሬታ ወይም የሂሳብ ጥያቄ ካለዎት፦\n"
            "• እዚህ በግልጽ ይጻፉ ወይም በቀጥታ የፕሮጀክቱን አስተዳዳሪ ያነጋግሩ።\n"
            "• የግል ስልክ ቁጥር፣ የባንክ/ቴሌብር መለያ ወይም ደረሰኝ በግሩፑ ውስጥ አይለጥፉ።"
        )

    @router.message(Command("ask"))
    async def cmd_ask(msg: Message, command: CommandObject) -> None:
        if not db.get_bool_state("bot_enabled", default=True) and not _require_admin(msg):
            await msg.reply("⏸ ቦቱ ለጊዜው በአስተዳደሩ ቆሟል።")
            return
        query = (command.args or "").strip()
        if not query:
            await msg.reply("ጥያቄዎን እንደዚህ ይጻፉ: /ask ጉዞው መቼ ነው?")
            return
        res = await engine.answer(
            text=query,
            user_id=msg.from_user.id if msg.from_user else None,
            username=msg.from_user.username if msg.from_user and msg.from_user.username else "",
            chat_id=str(msg.chat.id),
            is_group=msg.chat.type in {"group", "supergroup"},
            sender_name=getattr(msg.from_user, "first_name", "") or "" if msg.from_user else "",
            replied_to_text=(getattr(msg.reply_to_message, "text", "") or "") if msg.reply_to_message else "",
        )
        await msg.reply(res["reply"])

    # ---------------- Admin Commands ----------------
    @router.message(Command("status"))
    async def cmd_status(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        await msg.reply(format_status(admin.get_status_report()))

    @router.message(Command("refresh"))
    async def cmd_refresh(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        await msg.reply("🔄 ከGoogle Sheets መረጃ በማመሳሰል ላይ...")
        res = await sync_sheets_fn()
        if res.get("ok"):
            await msg.reply(
                f"✅ Sync ተሳክቷል!\n"
                f"• ተማሪዎች: {res.get('students', 0)}\n"
                f"• የተሰበሰበ: {res.get('total_collected', 0):,.0f} ETB\n"
                f"• ክፍያዎች: {res.get('payments', 0)}\n"
                f"• አዲስ ማስታወቂያዎች: {res.get('announced', 0)}"
            )
        else:
            await msg.reply(f"⚠️ Sync አልተሳካም: {res.get('error', 'unknown')}")

    @router.message(Command("admin"))
    async def cmd_admin(msg: Message) -> None:
        # Strictly backend-enforced numeric Telegram ID check — NEVER bypassed by mode toggle!
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        if msg.chat.type in {"group", "supergroup"}:
            await msg.reply("🔐 ለደህንነት ሲባል /admin ዳሽቦርዱን በግል መልእክት (DM) ብቻ ይክፈቱ።")
            return
        _track_bot_user(msg)
        mode = _get_admin_mode(msg.from_user.id if msg.from_user else None)
        await msg.reply(_build_admin_overview_text(), reply_markup=build_admin_inline_keyboard(mode=mode))

    def _bw_review_kb(job_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="✅ Approve message", callback_data=f"bw_ok:{job_id}"),
                    InlineKeyboardButton(text="✏️ Edit message", callback_data=f"bw_edit:{job_id}"),
                ],
                [
                    InlineKeyboardButton(text="🔄 Regenerate", callback_data=f"bw_regen:{job_id}"),
                    InlineKeyboardButton(text="❌ Cancel", callback_data=f"bw_cancel:{job_id}"),
                ],
            ]
        )

    def _bw_dest_kb(job_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="📢 Registered Group(s)", callback_data=f"bw_dest:{job_id}:group")],
                [InlineKeyboardButton(text="👥 All Bot Users (/start)", callback_data=f"bw_dest:{job_id}:all")],
                [InlineKeyboardButton(text="🎯 Specific Bot Users", callback_data=f"bw_dest:{job_id}:pick")],
                [InlineKeyboardButton(text="🔀 Group + All Bot Users", callback_data=f"bw_dest:{job_id}:combo_all")],
                [InlineKeyboardButton(text="🔀 Group + Specific Users", callback_data=f"bw_dest:{job_id}:combo_pick")],
                [InlineKeyboardButton(text="❌ Cancel", callback_data=f"bw_cancel:{job_id}")],
            ]
        )

    def _bw_final_kb(job_id: int) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🚀 SEND BROADCAST", callback_data=f"bw_send:{job_id}")],
                [
                    InlineKeyboardButton(text="✏️ Edit wording", callback_data=f"bw_edit:{job_id}"),
                    InlineKeyboardButton(text="❌ Cancel", callback_data=f"bw_cancel:{job_id}"),
                ],
            ]
        )

    def _format_bw_review_text(job: dict) -> str:
        hdr = f"📝 AI Broadcast Draft (Job #{job['job_id']}" + (" | +photo" if job.get("photo_file_id") else "") + ")\n"
        return (
            hdr + "━━━━━━━━━━━━━━━━━━━━\n"
            f"ORIGINAL:\n{job.get('original_text') or job['message_text']}\n\n"
            f"IMPROVED DRAFT:\n{job.get('improved_text') or job['message_text']}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Approving wording will NOT send yet — you'll pick destinations next."
        )[:4000]

    def _format_bchist_text() -> str:
        jobs = list_broadcast_history(db, limit=10)
        if not jobs:
            return "📜 No broadcast jobs recorded yet."
        lines = ["📜 Recent Broadcast Jobs:"]
        for j in jobs:
            lines.append(
                f"• #{j['job_id']} [{j['status']}/{j['workflow_stage']}] dest={j['dest_mode'] or '-'} "
                f"sent={j['sent_count']}/{j['total_targets']} fail={j['failed_count']} blk={j['blocked_count']}\n"
                f"  {(j['preview'] or '').replace(chr(10), ' ')[:60]}"
            )
        return "\n".join(lines)[:4000]

    def _format_bcfail_text(job_id: int | None = None) -> str:
        fails = list_failed_deliveries(db, job_id=job_id, limit=15)
        if not fails:
            return "✅ No failed or blocked broadcast deliveries recorded."
        lines = ["⚠️ Failed / Blocked Deliveries:"]
        for f in fails:
            lines.append(
                f"• Job #{f['job_id']} | {f['target_type']}:{f['target_id']} [{f['status']}] "
                f"att={f['attempts']} — {(f['error_text'] or '')[:60]}"
            )
        return "\n".join(lines)[:4000]

    def _format_groups_text() -> str:
        grps = list_registered_groups(db)
        if not grps:
            return "📢 No registered groups configured. Use /register_group <chat_id> <title>"
        lines = ["📢 Registered Broadcast Groups:"]
        for g in grps:
            st = "ACTIVE (can send)" if (g["is_active"] and g["can_send_messages"]) else "DISABLED/NO-SEND"
            uname = f" @{g['username']}" if g["username"] else ""
            lines.append(f"• {g['title'] or g['chat_id']}{uname} | ID: {g['chat_id']} | {st}")
        lines.append("\nℹ️ Only configured groups where JEBERTI AI can send messages are eligible.")
        return "\n".join(lines)[:4000]

    @router.callback_query(F.data.startswith("adm:"))
    async def handle_admin_cb(cb: CallbackQuery) -> None:
        uid = cb.from_user.id if cb.from_user else None
        if not admin.is_authorized(uid):
            await cb.answer("⛔ Authorized admins only.", show_alert=True)
            return
        data = cb.data or ""
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else "overview"

        if action == "overview":
            mode = _get_admin_mode(uid)
            await cb.message.edit_text(_build_admin_overview_text(), reply_markup=build_admin_inline_keyboard(mode=mode))
            await cb.answer("Overview refreshed")
            return

        if action == "users":
            page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1
            txt, kb = _format_users_page_text(page=page)
            await cb.message.edit_text(txt, reply_markup=kb or build_admin_inline_keyboard(mode=_get_admin_mode(uid)))
            await cb.answer()
            return

        if action == "ustats":
            await cb.message.edit_text(
                format_user_stats(get_user_stats(db)),
                reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)),
            )
            await cb.answer()
            return

        if action == "groups":
            await cb.message.edit_text(
                _format_groups_text(),
                reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)),
            )
            await cb.answer()
            return

        if action == "bchist":
            await cb.message.edit_text(
                _format_bchist_text(),
                reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)),
            )
            await cb.answer()
            return

        if action == "bcfail":
            await cb.message.edit_text(
                _format_bcfail_text(),
                reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)),
            )
            await cb.answer()
            return

        if action == "sync":
            await cb.answer("Syncing Google Sheets...")
            res = await sync_sheets_fn()
            if res.get("ok"):
                note = (
                    f"✅ Sheets Sync OK!\n"
                    f"Students: {res.get('students', 0)} | Collected: {res.get('total_collected', 0):,.0f} ETB | "
                    f"Payments: {res.get('payments', 0)} | New Alerts: {res.get('announced', 0)}"
                )
            else:
                note = f"⚠️ Sheets Sync Failed: {res.get('error', 'unknown')}"
                log_system_error(db, "admin_ui", "sheets_sync_error", str(res.get("error", "")))
            await cb.message.edit_text(note, reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)))
            return

        if action == "backup":
            try:
                dest = create_db_backup(db, label="admin")
                await cb.message.edit_text(
                    f"✅ WAL-safe SQLite backup created:\n{dest.name}",
                    reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)),
                )
                await cb.answer("Backup created!")
            except Exception as exc:
                log_system_error(db, "admin_ui", "backup_error", str(exc))
                await cb.answer(f"Backup failed: {str(exc)[:100]}", show_alert=True)
            return

        if action == "logs":
            with db._lock:
                errs = db._conn.execute(
                    "SELECT component, severity, error_category, message_sanitized, created_at "
                    "FROM system_error_logs ORDER BY id DESC LIMIT 6"
                ).fetchall()
                audits = db._conn.execute(
                    "SELECT action, result, target_ref, created_at "
                    "FROM payment_audit_log ORDER BY id DESC LIMIT 6"
                ).fetchall()
            lines = ["📋 Recent System Errors & Payment Audit (Sanitized)"]
            lines.append("\nErrors:")
            if errs:
                for e in errs:
                    lines.append(f"• [{e['severity']}] {e['component']}/{e['error_category']}: {e['message_sanitized'][:80]}")
            else:
                lines.append("• None recorded.")
            lines.append("\nPayment Audit:")
            if audits:
                for a in audits:
                    lines.append(f"• {a['action']} -> {a['result']} ({a['target_ref'] or '-'})")
            else:
                lines.append("• None recorded.")
            await cb.message.edit_text("\n".join(lines)[:4000], reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)))
            await cb.answer()
            return

        if action == "dm":
            txt = (
                "✉️ Direct DM & Personal Broadcast\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "• Send 1-on-1 message by @username or ID:\n"
                "  /message_@username <message>\n"
                "  /message_<telegram_id> <message>\n"
                "  (also: /dm <@username|id> <message>)\n\n"
                "• Personal / multi-user AI broadcast:\n"
                "  1. /new_broadcast <draft text>\n"
                "  2. Approve wording -> Specific Users\n"
                "  3. Or add ANY numeric ID directly:\n"
                "     /pick_user <job_id> <telegram_id>"
            )
            await cb.message.edit_text(txt, reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)))
            await cb.answer()
            return

        if action == "roast":
            with db._lock:
                rows = db._conn.execute("SELECT word FROM playful_banter_words ORDER BY word").fetchall()
            words = [r["word"] for r in rows] if rows else []
            txt = (
                "🔥 Playful Banter Words (" + str(len(words)) + ")\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                + (", ".join(words) if words else "(none)")
                + "\n\n• Add: /add_roast <word>\n• Remove: /del_roast <word>\n• List: /roast_words"
            )
            await cb.message.edit_text(txt[:3900], reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)))
            await cb.answer()
            return

        if action == "pending":
            await cb.message.edit_text(_format_pending_text()[:4000], reply_markup=build_admin_inline_keyboard(mode=_get_admin_mode(uid)))
            await cb.answer()
            return

        if action == "mode" and len(parts) > 2 and parts[2] in {"admin", "user"}:
            new_mode = parts[2]
            with db._lock:
                db._conn.execute("UPDATE bot_users SET admin_mode = ? WHERE user_id = ?", (new_mode, int(uid)))
                db._conn.commit()
            lbl = "🔐 Admin Mode" if new_mode == "admin" else "👤 User Mode (backend admin auth still active for /admin)"
            await cb.message.edit_text(
                f"✅ Mode updated: {lbl}\n\n" + _build_admin_overview_text(),
                reply_markup=build_admin_inline_keyboard(mode=new_mode),
            )
            await cb.answer(f"Mode: {new_mode}")
            return

        await cb.answer("Unknown action.", show_alert=True)

    @router.message(Command("search_user"))
    async def cmd_search_user(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        q = (command.args or "").strip()
        if not q:
            await msg.reply("አጠቃቀም: /search_user <telegram_id_or_username>")
            return
        txt, kb = _format_users_page_text(page=1, search=q)
        await msg.reply(txt, reply_markup=kb)

    @router.message(Command("verify_student"))
    async def cmd_verify_student(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        parts = (command.args or "").strip().split(maxsplit=1)
        if len(parts) < 2:
            await msg.reply("አጠቃቀም: /verify_student <ROS-xxx> <የተስተካከለ ሙሉ ስም>")
            return
        ok, res_msg = verify_student_display_name(db, parts[0].upper(), parts[1], int(msg.from_user.id))
        await msg.reply(("✅ " if ok else "⚠️ ") + res_msg)

    @router.message(Command("pending"))
    async def cmd_pending(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        await msg.reply(_format_pending_text())

    @router.message(Command("users"))
    async def cmd_users(msg: Message) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        txt, kb = _format_users_page_text(page=1)
        await msg.reply(txt, reply_markup=kb)

    @router.message(Command("mode"))
    async def cmd_mode(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        _track_bot_user(msg)
        arg = (command.args or "").strip().lower()
        uid = int(msg.from_user.id)
        if arg not in {"admin", "user"}:
            await msg.reply("አጠቃቀም: /mode admin ወይም /mode user")
            return
        with db._lock:
            db._conn.execute("UPDATE bot_users SET admin_mode = ? WHERE user_id = ?", (arg, uid))
            db._conn.commit()
        label = "🔐 Admin Mode (ሙሉ ትእዛዞች ክፍት ናቸው)" if arg == "admin" else "👤 User Mode (እንደ ተራ ተማሪ መሞከር ትችላለህ)"
        await msg.reply(f"✅ ሁኔታ ተቀይሯል: {label}")

    @router.message(Command("user_stats"))
    async def cmd_user_stats(msg: Message) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        await msg.reply(format_user_stats(get_user_stats(db)))

    @router.message(Command("groups"))
    async def cmd_groups(msg: Message) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        await msg.reply(_format_groups_text())

    @router.message(Command("register_group"))
    async def cmd_register_group(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        parts = (command.args or "").strip().split(maxsplit=1)
        if len(parts) < 2:
            await msg.reply("አጠቃቀም: /register_group <chat_id> <title>")
            return
        register_group(db, parts[0], parts[1], "", int(msg.from_user.id))
        await msg.reply(f"✅ Registered group {parts[1]} ({parts[0]})")

    @router.message(Command("broadcast_history"))
    async def cmd_broadcast_history(msg: Message) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        await msg.reply(_format_bchist_text())

    @router.message(Command("failed_deliveries"))
    async def cmd_failed_deliveries(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        arg = (command.args or "").strip()
        jid = int(arg) if arg.isdigit() else None
        await msg.reply(_format_bcfail_text(job_id=jid))

    @router.message(Command("cancel_broadcast"))
    async def cmd_cancel_broadcast(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        arg = (command.args or "").strip()
        if not arg.isdigit():
            await msg.reply("አጠቃቀም: /cancel_broadcast <job_id>")
            return
        ok = cancel_broadcast_job_v2(db, int(arg))
        await msg.reply(f"✅ Broadcast #{arg} cancelled." if ok else f"⚠️ Broadcast #{arg} could not be cancelled.")

    @router.message(Command("resume_broadcast"))
    async def cmd_resume_broadcast(msg: Message, command: CommandObject, bot: Bot) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        arg = (command.args or "").strip()
        if not arg.isdigit():
            await msg.reply("አጠቃቀም: /resume_broadcast <job_id>")
            return
        job_id = int(arg)
        async def _send_target(ttype: str, tid: str, text_body: str, photo_fid: str) -> None:
            if photo_fid:
                await bot.send_photo(chat_id=tid, photo=photo_fid, caption=text_body[:1024])
            else:
                await bot.send_message(chat_id=tid, text=text_body)
        res = await execute_unified_broadcast(db, job_id, _send_target)
        await msg.reply(
            f"✅ Resumed Job #{job_id}: status={res.get('status')} sent={res.get('sent', 0)}/{res.get('total', 0)} "
            f"fail={res.get('failed', 0)} blocked={res.get('blocked', 0)}"
            if res.get("ok") else f"⚠️ Cannot resume #{job_id}: {res.get('error')}"
        )

    @router.message(Command("roast_words"))
    async def cmd_roast_words(msg: Message) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        with db._lock:
            rows = db._conn.execute("SELECT word FROM playful_banter_words ORDER BY word").fetchall()
        words = [r["word"] for r in rows] if rows else []
        await msg.reply(
            f"🔥 Playful banter words ({len(words)}):\n"
            + (", ".join(words) if words else "(empty)")
            + "\n\nAdd: /add_roast <word>\nRemove: /del_roast <word>"
        )

    @router.message(Command("add_roast"))
    async def cmd_add_roast(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        word = (command.args or "").strip()
        if not word or len(word) > 40 or "\n" in word:
            await msg.reply("አጠቃቀም: /add_roast <word> (1–40 ፊደላት)\nምሳሌ: /add_roast ቆዳ")
            return
        with db._lock:
            db._conn.execute(
                "INSERT OR IGNORE INTO playful_banter_words(word, added_by, created_at) VALUES (?, ?, datetime('now'))",
                (word, int(msg.from_user.id) if msg.from_user else None),
            )
            db._conn.commit()
        await msg.reply(f"✅ '{word}' ወደ ቀልድ/ተጫዋች ቃላት ዝርዝር ታክሏል።")

    @router.message(Command("del_roast"))
    async def cmd_del_roast(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        word = (command.args or "").strip()
        if not word:
            await msg.reply("አጠቃቀም: /del_roast <word>")
            return
        with db._lock:
            cur = db._conn.execute("DELETE FROM playful_banter_words WHERE word = ?", (word,))
            db._conn.commit()
        if cur.rowcount > 0:
            await msg.reply(f"🗑️ '{word}' ከዝርዝሩ ተወግዷል።")
        else:
            await msg.reply(f"'{word}' በዝርዝሩ ውስጥ አልተገኘም።")

    @router.message(Command("voice"))
    async def cmd_voice_toggle(msg: Message, command: CommandObject) -> None:
        is_grp = msg.chat.type in {"group", "supergroup"}
        if is_grp and not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        key = f"voice_mode:group:{msg.chat.id}" if is_grp else f"voice_mode:user:{msg.from_user.id if msg.from_user else 0}"
        arg = (command.args or "").strip().lower()
        if arg in {"on", "enable", "true", "1", "ክፈት"}:
            db.set_state(key, "true")
            await msg.reply("🎙️ የአማርኛ ድምጽ መልስ (Ameha) **በርቷል**! አሁን የጽሁፍ ጥያቄዎችም በድምጽ ይመለሳሉ። (ለማጥፋት: /voice off)")
        elif arg in {"off", "disable", "false", "0", "ዝጋ"}:
            db.set_state(key, "false")
            await msg.reply("🔇 የሁልጊዜ ድምጽ መልስ **ጠፍቷል**። (የድምጽ መልእክት ሲላክ ወይም 'በድምጽ ንገረኝ' ሲባል አሁንም በድምጽ ይመልሳል!)")
        else:
            cur = "ON 🎙️" if db.get_bool_state(key, default=False) else "OFF 🔇"
            await msg.reply(
                f"Voice replies: **{cur}**\n"
                "• /voice on — Reply to text in male Amharic voice\n"
                "• /voice off — Voice reply only when you send voice or say 'በድምጽ ንገረኝ'"
            )

    async def _send_direct_admin_message(msg: Message, bot: Bot, target_ref: str, text_body: str) -> None:
        """Resolve @username (from bot_users) or numeric Telegram ID and deliver a 1-on-1 admin DM."""
        ref = (target_ref or "").strip()
        body = (text_body or "").strip()
        if not ref or not body:
            await msg.reply(
                "አጠቃቀም:\n"
                "• /message_@username <መልእክት>\n"
                "• /message_<telegram_id> <መልእክት>\n"
                "• /dm <@username|telegram_id> <መልእክት>"
            )
            return

        target_id: Optional[int] = None
        label = ref
        if ref.lstrip("-").isdigit():
            target_id = int(ref)
        else:
            uname = ref.lstrip("@").strip().lower()
            with db._lock:
                row = db._conn.execute(
                    "SELECT user_id, private_chat_id, username, display_name FROM bot_users WHERE lower(username) = ? LIMIT 1",
                    (uname,),
                ).fetchone()
            if not row:
                await msg.reply(
                    f"⚠️ @{uname} በተመዘገቡ የቦቱ ተጠቃሚዎች ውስጥ አልተገኘም (ቦቱን /start ገና አልተጫነም ወይም username ተቀይሯል)።\n"
                    f"ቁጥር Telegram ID ካወቅክ ቀጥታ ላክ: /message_<id> {body[:40]}"
                )
                return
            target_id = int(row["private_chat_id"] or row["user_id"])
            label = f"@{row['username']} ({row['user_id']})"

        try:
            await bot.send_message(chat_id=target_id, text=body)
            with db._lock:
                db._conn.execute(
                    "UPDATE bot_users SET is_blocked = 0, can_receive_pm = 1 WHERE user_id = ?",
                    (target_id,),
                )
                db._conn.commit()
            await msg.reply(f"✅ መልእክቱ ለ {label} ተልኳል!")
        except Exception as exc:
            err = str(exc)
            low_e = err.lower()
            if any(m in low_e for m in ("blocked", "deactivated", "forbidden", "chat not found", "initiate")):
                with db._lock:
                    db._conn.execute(
                        "UPDATE bot_users SET is_blocked = 1, can_receive_pm = 0 WHERE user_id = ?",
                        (target_id,),
                    )
                    db._conn.commit()
                await msg.reply(
                    f"⚠️ ለ {label} መላክ አልተቻለም። ተጠቃሚው ቦቱን /start አልተጫነም ወይም ቦቱን አግዷል (blocked)።\n({err[:140]})"
                )
            else:
                await msg.reply(f"❌ መላክ አልተሳካም ({label}): {err[:180]}")

    @router.message(F.text.regexp(r"^/message(?:_(@?[A-Za-z0-9_]+)|\s+(@?[A-Za-z0-9_]+))(?:\s+([\s\S]+))?$"))
    async def cmd_message_target(msg: Message, bot: Bot) -> None:
        """Admin-only: /message_@username <text> or /message_<id> <text> (also space-separated)."""
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        import re as _re
        m = _re.match(r"^/message(?:_(@?[A-Za-z0-9_]+)|\s+(@?[A-Za-z0-9_]+))(?:\s+([\s\S]+))?$", (msg.text or "").strip())
        if not m:
            await _send_direct_admin_message(msg, bot, "", "")
            return
        target_ref = m.group(1) or m.group(2) or ""
        body = m.group(3) or ""
        await _send_direct_admin_message(msg, bot, target_ref, body)

    @router.message(Command("dm"))
    @router.message(Command("send_user"))
    async def cmd_dm_user(msg: Message, command: CommandObject, bot: Bot) -> None:
        """Admin-only direct message to any individual user by @username or numeric Telegram ID."""
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        parts = (command.args or "").strip().split(maxsplit=1)
        if len(parts) < 2:
            await _send_direct_admin_message(msg, bot, "", "")
            return
        await _send_direct_admin_message(msg, bot, parts[0], parts[1])

    @router.message(Command("pick_user"))
    async def cmd_pick_user(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        parts = (command.args or "").strip().split(maxsplit=1)
        if len(parts) < 2 or not parts[0].isdigit():
            await msg.reply("አጠቃቀም: /pick_user <job_id> <name|username|ID>")
            return
        job_id, query = int(parts[0]), parts[1].strip()
        res = list_users_paginated(db, page=1, per_page=10, search=query)
        users_found = list(res["users"])
        # Allow admin to add ANY known numeric Telegram ID directly (even if missing from bot_users!)
        if not users_found and query.isdigit():
            users_found.append({"user_id": int(query), "display_name": f"Direct ID", "username": ""})
        if not users_found:
            await msg.reply("No matching started bot users found. You can pass a numeric Telegram ID directly!")
            return
        sel_raw = db.get_state(f"bw_sel:{job_id}", "[]") or "[]"
        sel_set = set(json.loads(sel_raw))
        btns = []
        for u in users_found:
            uid = int(u["user_id"])
            mark = "✅ " if uid in sel_set else "⬜ "
            nm = (u["display_name"] or u["username"] or str(uid))[:26]
            btns.append([InlineKeyboardButton(text=f"{mark}{nm} ({uid})", callback_data=f"bw_sel:{job_id}:{uid}")])
        btns.append([InlineKeyboardButton(text=f"➡️ Done Selecting ({len(sel_set)})", callback_data=f"bw_done_pick:{job_id}")])
        await msg.reply(f"🎯 Tap users to toggle for Job #{job_id}:", reply_markup=InlineKeyboardMarkup(inline_keyboard=btns))

    @router.message(Command("new_broadcast"))
    @router.message(Command("broadcast_users"))
    async def cmd_broadcast_users(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        if msg.chat.type in {"group", "supergroup"}:
            await msg.reply("🔐 ለደህንነት ሲባል /new_broadcast በግል መልእክት (DM) ብቻ ይጠቀሙ።")
            return
        raw_text = (command.args or "").strip()
        photo_id = ""
        if msg.reply_to_message:
            if not raw_text:
                raw_text = (msg.reply_to_message.caption or msg.reply_to_message.text or "").strip()
            if msg.reply_to_message.photo:
                photo_id = msg.reply_to_message.photo[-1].file_id
        if not raw_text:
            await msg.reply("አጠቃቀም: /new_broadcast <መልእክት> (ወይም በፎቶ ላይ Reply አድርገው ይጻፉ)")
            return
        improved = await improve_broadcast_draft(engine.llm, raw_text)
        job_id = create_broadcast_draft(db, int(msg.from_user.id), raw_text, improved, photo_file_id=photo_id)
        job = get_broadcast_job(db, job_id)
        await msg.reply(_format_bw_review_text(job), reply_markup=_bw_review_kb(job_id))

    @router.callback_query(F.data.startswith("bw_"))
    async def handle_bw_wizard_cb(cb: CallbackQuery, bot: Bot) -> None:
        uid = cb.from_user.id if cb.from_user else None
        if not admin.is_authorized(uid):
            await cb.answer("⛔ Authorized admins only.", show_alert=True)
            return
        parts = (cb.data or "").split(":")
        action = parts[0]
        if len(parts) < 2 or not parts[1].isdigit():
            await cb.answer("Invalid job.", show_alert=True)
            return
        job_id = int(parts[1])
        job = get_broadcast_job(db, job_id)
        if not job:
            await cb.answer("Broadcast job not found.", show_alert=True)
            return

        if action == "bw_cancel":
            cancel_broadcast_job_v2(db, job_id)
            db.set_state(f"editing_bw_job:{uid}", "")
            await cb.message.edit_text(f"❌ Broadcast Job #{job_id} cancelled.")
            await cb.answer("Cancelled")
            return

        if action == "bw_edit":
            db.set_state(f"editing_bw_job:{uid}", str(job_id))
            await cb.message.reply(f"✏️ Send the edited wording for Broadcast Job #{job_id} in your next DM reply.\n(Send /cancel to stop editing.)")
            await cb.answer("Waiting for edited text")
            return

        if action == "bw_regen":
            new_txt = await improve_broadcast_draft(engine.llm, job.get("original_text") or job["message_text"])
            update_broadcast_draft_text(db, job_id, new_txt)
            await cb.message.edit_text(_format_bw_review_text(get_broadcast_job(db, job_id)), reply_markup=_bw_review_kb(job_id))
            await cb.answer("Regenerated!")
            return

        if action == "bw_ok":
            approve_broadcast_wording(db, job_id)
            await cb.message.edit_text(
                f"✅ Wording approved for Job #{job_id} (NOT sent yet!).\n\n"
                "Choose broadcast destination:\n"
                "ℹ️ Telegram bots cannot DM group members who never started the bot.",
                reply_markup=_bw_dest_kb(job_id),
            )
            await cb.answer("Approved — choose destination")
            return

        if action == "bw_dest" and len(parts) >= 3:
            mode = parts[2]
            active_grps = [g["chat_id"] for g in list_registered_groups(db) if g["is_active"] and g["can_send_messages"]]
            if mode == "group":
                set_broadcast_destinations(db, job_id, "group", group_chat_ids=active_grps)
            elif mode == "all":
                set_broadcast_destinations(db, job_id, "all_users", include_all_users=True)
            elif mode == "combo_all":
                set_broadcast_destinations(db, job_id, "combined_all", group_chat_ids=active_grps, include_all_users=True)
            elif mode in {"pick", "combo_pick"}:
                db.set_state(f"bw_combo:{job_id}", "1" if mode == "combo_pick" else "0")
                db.set_state(f"bw_sel:{job_id}", "[]")
                u_page = list_users_paginated(db, page=1, per_page=10)
                btns = [
                    [InlineKeyboardButton(text=f"⬜ {(u['display_name'] or str(u['user_id']))[:26]} ({u['user_id']})", callback_data=f"bw_sel:{job_id}:{u['user_id']}")]
                    for u in u_page["users"]
                ]
                btns.append([InlineKeyboardButton(text="➡️ Done Selecting (0)", callback_data=f"bw_done_pick:{job_id}")])
                await cb.message.edit_text(
                    f"🎯 Select specific users for Job #{job_id} (or use /pick_user {job_id} <name/ID> to search):",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=btns),
                )
                await cb.answer("Select users")
                return
            else:
                await cb.answer("Unknown destination.", show_alert=True)
                return
            await cb.message.edit_text(format_broadcast_confirmation(db, job_id), reply_markup=_bw_final_kb(job_id))
            await cb.answer("Review & confirm")
            return

        if action == "bw_sel" and len(parts) >= 3 and parts[2].isdigit():
            sel_uid = int(parts[2])
            sel_raw = db.get_state(f"bw_sel:{job_id}", "[]") or "[]"
            sel_list = list(json.loads(sel_raw))
            if sel_uid in sel_list:
                sel_list.remove(sel_uid)
            else:
                sel_list.append(sel_uid)
            db.set_state(f"bw_sel:{job_id}", json.dumps(sel_list))
            await cb.answer(f"Selected: {len(sel_list)} user(s)")
            return

        if action == "bw_done_pick":
            sel_raw = db.get_state(f"bw_sel:{job_id}", "[]") or "[]"
            sel_list = [int(x) for x in json.loads(sel_raw)]
            is_combo = db.get_state(f"bw_combo:{job_id}", "0") == "1"
            active_grps = [g["chat_id"] for g in list_registered_groups(db) if g["is_active"] and g["can_send_messages"]] if is_combo else []
            dmode = "combined_specific" if is_combo else "specific_users"
            set_broadcast_destinations(db, job_id, dmode, group_chat_ids=active_grps, specific_user_ids=sel_list)
            await cb.message.edit_text(format_broadcast_confirmation(db, job_id), reply_markup=_bw_final_kb(job_id))
            await cb.answer("Review & confirm")
            return

        if action == "bw_send":
            await cb.answer("Starting broadcast delivery...")
            async def _send_target(ttype: str, tid: str, text_body: str, photo_fid: str) -> None:
                if photo_fid:
                    await bot.send_photo(chat_id=tid, photo=photo_fid, caption=text_body[:1024])
                else:
                    await bot.send_message(chat_id=tid, text=text_body)
            res = await execute_unified_broadcast(db, job_id, _send_target)
            if res.get("ok"):
                await cb.message.edit_text(
                    f"✅ Broadcast #{job_id} — {res.get('status', 'completed').upper()}\n"
                    f"• Targets: {res.get('total', 0)}\n"
                    f"• Sent: {res.get('sent', 0)}\n"
                    f"• Failed: {res.get('failed', 0)}\n"
                    f"• Blocked/unreachable: {res.get('blocked', 0)}"
                )
            else:
                log_system_error(db, "broadcast", "execute_error", str(res.get("error", "")))
                await cb.message.edit_text(f"⚠️ Broadcast #{job_id} error: {res.get('error', 'unknown')}")
            return

        await cb.answer("Unknown action.", show_alert=True)

    @router.callback_query(F.data.startswith("bc_"))
    async def handle_broadcast_job_cb(cb: CallbackQuery, bot: Bot) -> None:
        uid = cb.from_user.id if cb.from_user else None
        if not admin.is_authorized(uid):
            await cb.answer("⛔ Authorized admins only.", show_alert=True)
            return
        parts = (cb.data or "").split(":", 1)
        if len(parts) != 2 or not parts[1].isdigit():
            await cb.answer("Invalid job.", show_alert=True)
            return
        action, job_id = parts[0], int(parts[1])
        if action == "bc_cancel":
            ok = cancel_broadcast_job(db, job_id)
            await cb.message.edit_text("❌ Broadcast cancelled." if ok else "⚠️ Broadcast cannot be cancelled (already processed).")
            await cb.answer("Cancelled" if ok else "Already handled")
            return
        if action == "bc_ok":
            await cb.answer("Sending broadcast...")
            async def _send_one(target_id: int, text_body: str, photo_fid: str) -> None:
                if photo_fid:
                    await bot.send_photo(chat_id=target_id, photo=photo_fid, caption=text_body[:1024])
                else:
                    await bot.send_message(chat_id=target_id, text=text_body)
            res = await execute_broadcast_job(db, job_id, _send_one)
            if res.get("ok"):
                await cb.message.edit_text(
                    f"✅ Broadcast #{job_id} completed!\n"
                    f"• Target: {res.get('total', 0)}\n"
                    f"• Sent: {res.get('sent', 0)}\n"
                    f"• Failed: {res.get('failed', 0)}\n"
                    f"• Blocked: {res.get('blocked', 0)}"
                )
            else:
                log_system_error(db, "broadcast", "execute_error", str(res.get("error", "")))
                await cb.message.edit_text(f"⚠️ Broadcast #{job_id} error: {res.get('error', 'unknown')}")

    @router.message(Command("broadcast_users_confirm"))
    async def cmd_broadcast_users_confirm(msg: Message, bot: Bot) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        job_raw = db.get_state("broadcast_users_draft_job", "") or ""
        if not job_raw.isdigit():
            await msg.reply("የተዘጋጀ መልእክት የለም። መጀመሪያ /broadcast_users <መልእክት> ይጠቀሙ።")
            return
        job_id = int(job_raw)
        async def _send_one(target_id: int, text_body: str, photo_fid: str) -> None:
            if photo_fid:
                await bot.send_photo(chat_id=target_id, photo=photo_fid, caption=text_body[:1024])
            else:
                await bot.send_message(chat_id=target_id, text=text_body)
        res = await execute_broadcast_job(db, job_id, _send_one)
        db.set_state("broadcast_users_draft_job", "")
        if res.get("ok"):
            await msg.reply(
                f"✅ መልእክቱ ተልኳል (Job #{job_id}) — የተሳኩ: {res['sent']} | ያልተሳኩ: {res['failed']} | Block: {res['blocked']}"
            )
        else:
            await msg.reply(f"⚠️ Broadcast failed: {res.get('error', 'unknown')}")

    @router.message(Command("send_group"))
    async def cmd_send_group(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        raw_text = (command.args or "").strip()
        photo_id = ""
        if msg.reply_to_message:
            if not raw_text:
                raw_text = (msg.reply_to_message.caption or msg.reply_to_message.text or "").strip()
            if msg.reply_to_message.photo:
                photo_id = msg.reply_to_message.photo[-1].file_id
        if not raw_text:
            await msg.reply("አጠቃቀም: /send_group <መልእክት> (ወይም በፎቶ ላይ Reply አድርገህ /send_group <ጽሁፍ> ጻፍ)")
            return
        improved = await _improve_group_draft(raw_text)
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with db._lock:
            cur = db._conn.execute(
                "INSERT INTO admin_broadcast_drafts(admin_user_id, original_text, improved_text, photo_file_id, status, created_at) "
                "VALUES (?, ?, ?, ?, 'pending', ?)",
                (int(msg.from_user.id), raw_text, improved, photo_id, now_iso),
            )
            db._conn.commit()
            draft_id = int(cur.lastrowid)
        header = "📝 JEBERTI AI ያሻሻለው የግሩፕ ማስታወቂያ" + (" (ከፎቶ ጋር)" if photo_id else "") + ":\n\n"
        await msg.reply(header + improved, reply_markup=_send_group_kb(draft_id))

    @router.callback_query(F.data.startswith("sg_"))
    async def handle_send_group_cb(cb: CallbackQuery, bot: Bot) -> None:
        uid = cb.from_user.id if cb.from_user else None
        if not admin.is_authorized(uid):
            await cb.answer("⛔ Authorized admins only.", show_alert=True)
            return
        parts = (cb.data or "").split(":", 1)
        if len(parts) != 2 or not parts[1].isdigit():
            await cb.answer("Invalid action.", show_alert=True)
            return
        action, draft_id = parts[0], int(parts[1])
        with db._lock:
            row = db._conn.execute(
                "SELECT * FROM admin_broadcast_drafts WHERE draft_id = ?", (draft_id,)
            ).fetchone()
        if not row:
            await cb.answer("Draft not found.", show_alert=True)
            return
        if row["status"] != "pending":
            await cb.answer(f"Draft already {row['status']}.", show_alert=True)
            return

        if action == "sg_cancel":
            with db._lock:
                db._conn.execute("UPDATE admin_broadcast_drafts SET status='cancelled' WHERE draft_id=?", (draft_id,))
                db._conn.commit()
            if db.get_state(f"editing_sg_draft:{uid}", "") == str(draft_id):
                db.set_state(f"editing_sg_draft:{uid}", "")
            await cb.message.edit_text("❌ የግሩፕ ማስታወቂያው ተሰርዟል።")
            await cb.answer("Cancelled")
            return

        if action == "sg_edit":
            db.set_state(f"editing_sg_draft:{uid}", str(draft_id))
            await cb.message.reply(
                f"✏️ Draft #{draft_id} ለማስተካከል አዲሱን የማስታወቂያ ጽሁፍ በሚቀጥለው መልእክት ላክ።\n"
                "(ለመተው /cancel ይጻፉ)"
            )
            await cb.answer("Send updated text")
            return

        if action == "sg_regen":
            new_text = await _improve_group_draft(row["original_text"])
            with db._lock:
                db._conn.execute(
                    "UPDATE admin_broadcast_drafts SET improved_text=? WHERE draft_id=?", (new_text, draft_id)
                )
                db._conn.commit()
            hdr = "🔄 እንደገና የተዘጋጀ ማስታወቂያ" + (" (ከፎቶ ጋር)" if row["photo_file_id"] else "") + ":\n\n"
            await cb.message.edit_text(hdr + new_text, reply_markup=_send_group_kb(draft_id))
            await cb.answer("Regenerated!")
            return

        if action == "sg_ok":
            try:
                if row["photo_file_id"]:
                    await bot.send_photo(
                        chat_id=settings.telegram_group_chat_id,
                        photo=row["photo_file_id"],
                        caption=row["improved_text"][:1024],
                    )
                else:
                    await bot.send_message(
                        chat_id=settings.telegram_group_chat_id,
                        text=row["improved_text"],
                    )
                now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
                with db._lock:
                    db._conn.execute(
                        "UPDATE admin_broadcast_drafts SET status='sent', sent_at=? WHERE draft_id=?",
                        (now_iso, draft_id),
                    )
                    try:
                        db._conn.execute(
                            "INSERT OR IGNORE INTO announcements("
                            "announcement_id, date_iso, sender_name, category, title, body_sanitized, is_pinned, classification, source_ref"
                            ") VALUES (?, ?, ?, 'admin_broadcast', ?, ?, 0, 'USER_CONFIRMED', ?)",
                            (
                                f"ANN-TG-{draft_id}",
                                now_iso,
                                f"admin:{uid}",
                                row["improved_text"][:60],
                                row["improved_text"],
                                f"admin_broadcast_drafts:{draft_id}",
                            ),
                        )
                    except Exception:
                        pass
                    db._conn.commit()
                await cb.message.edit_text("✅ ማስታወቂያው ወደ ግሩፑ ተልኳል!\n\n" + row["improved_text"])
                await cb.answer("Posted to group!")
            except Exception as exc:
                log_system_error(db, "announcement", "publish_error", str(exc))
                await cb.answer(f"Failed: {str(exc)[:120]}", show_alert=True)

    @router.message(Command("broadcast"))
    async def cmd_broadcast(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        text = (command.args or "").strip()
        if not text:
            await msg.reply("ማስታወቂያውን ለማዘጋጀት: /broadcast <መልእክት>")
            return
        admin.save_broadcast_draft(text, msg.from_user.id if msg.from_user else 0)
        await msg.reply(
            f"📝 ማስታወቂያው ተዘጋጅቷል (ገና አልተላከም):\n\n{text}\n\n"
            "ወደ ግሩፑ ለመላክ /broadcast_confirm ይጫኑ።"
        )

    @router.message(Command("broadcast_confirm"))
    async def cmd_broadcast_confirm(msg: Message, bot: Bot) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        draft = admin.get_broadcast_draft()
        if not draft:
            await msg.reply("የተዘጋጀ ማስታወቂያ የለም። መጀመሪያ /broadcast <መልእክት> ይጠቀሙ።")
            return
        try:
            await bot.send_message(chat_id=settings.telegram_group_chat_id, text=draft)
            admin.clear_broadcast_draft()
            await msg.reply("✅ ማስታወቂያው ወደ ግሩፑ ተልኳል።")
        except Exception as exc:
            await msg.reply(f"⚠️ ማስታወቂያውን መላክ አልተቻለም: {exc}")

    @router.message(Command("reindex"))
    async def cmd_reindex(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        res = db.rebuild_fts()
        await msg.reply(
            f"✅ የፍለጋ መረጃ ጠቋሚ ታድሷል! (Facts: {res['facts_indexed']}, Messages: {res['messages_indexed']})"
        )

    @router.message(Command("pause_announce"))
    async def cmd_pause_announce(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        announcer.pause()
        await msg.reply("⏸ ራስ-ሰር የክፍያ ማስታወቂያ ቆሟል።")

    @router.message(Command("resume_announce"))
    async def cmd_resume_announce(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        announcer.resume()
        await msg.reply("✅ ራስ-ሰር የክፍያ ማስታወቂያ ቀጥሏል።")

    @router.message(Command("retry_failed"))
    async def cmd_retry_failed(msg: Message, bot: Bot) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        failed = db.list_notifications(status="failed", limit=20)
        if not failed:
            await msg.reply("እንደገና የሚሞከር ያልተላከ ማስታወቂያ የለም።")
            return
        students = db.get_students_snapshot()
        payments_map = {p["payment_id"]: p for p in db.get_payments_snapshot(limit=200)}
        retried = 0

        async def _send(text: str) -> int:
            sent = await bot.send_message(chat_id=settings.telegram_group_chat_id, text=text)
            return sent.message_id

        for item in failed:
            p = payments_map.get(item["payment_id"])
            if not p:
                continue
            r = await announcer.process_payment(p, students, send_fn=_send, seed_only=False)
            if r.get("action") == "announced":
                retried += 1
        await msg.reply(f"🔁 {retried}/{len(failed)} ማስታወቂያዎች በተሳካ ሁኔታ ተልከዋል።")

    @router.message(Command("approve"))
    async def cmd_approve(msg: Message, command: CommandObject) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        args = (command.args or "").strip()
        if not args:
            await msg.reply("አጠቃቀም: /approve FACT-006 [አዲስ የተረጋገጠ ጽሁፍ]")
            return
        parts = args.split(maxsplit=1)
        fid = parts[0].upper()
        new_info = parts[1] if len(parts) > 1 else None
        ok = admin.approve_fact(fid, msg.from_user.id if msg.from_user else 0, new_info=new_info)
        if ok:
            await msg.reply(f"✅ {fid} እንደ CONFIRMED ጸድቋል።")
        else:
            await msg.reply(f"⚠️ {fid} አልተገኘም።")

    @router.message(Command("pause_greetings"))
    async def cmd_pause_greetings(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        db.set_state("greetings_enabled", "false")
        await msg.reply("⏸ ዕለታዊ የጠዋት/የማታ ሰላምታ ቆሟል።")

    @router.message(Command("resume_greetings"))
    async def cmd_resume_greetings(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        db.set_state("greetings_enabled", "true")
        await msg.reply("✅ ዕለታዊ የጠዋት/የማታ ሰላምታ ቀጥሏል።")

    @router.message(Command("test_ai"))
    async def cmd_test_ai(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        try:
            reply = await engine.llm.generate(
                "You are an Ethiopian Grade 8 classmate. Reply briefly in Amharic.",
                "ሰላም፣ እየሰራህ ነው?",
            )
            model_used = getattr(engine.llm, "last_model_used", "unknown")
            await msg.reply(f"✅ Gemini LIVE ({model_used}):\n{reply}")
        except Exception as exc:
            err = getattr(engine.llm, "last_error", "") or str(exc)
            await msg.reply(f"❌ Gemini FAILED:\n{err}")

    @router.message(Command("webhooks"))
    async def cmd_webhooks(msg: Message) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        events = db.list_webhook_events(limit=10)
        if not events:
            await msg.reply("ምንም የተመዘገበ የwebhook event የለም።")
            return
        lines = ["🔗 የመጨረሻ 10 Webhook Events:"]
        for ev in events:
            lines.append(
                f"• [{ev['status']}] {ev['event_type']} ({ev['tab_name'] or '-'}) — {ev['payload_summary'][:60]}"
            )
            if ev.get("error"):
                lines.append(f"  ⚠️ {ev['error'][:80]}")
        await msg.reply("\n".join(lines))

    @router.message(Command("cancel"))
    async def cmd_cancel(msg: Message) -> None:
        if msg.from_user and _is_real_admin(msg):
            edit_key = f"editing_sg_draft:{msg.from_user.id}"
            bw_key = f"editing_bw_job:{msg.from_user.id}"
            if db.get_state(bw_key, ""):
                db.set_state(bw_key, "")
                await msg.reply("✅ Broadcast edit cancelled.")
                return
            if db.get_state(edit_key, ""):
                db.set_state(edit_key, "")
                await msg.reply("✅ የማስታወቂያ ማስተካከያው ተሰርዟል።")
                return
        await msg.reply("ምንም የሚሰረዝ ንቁ ተግባር የለም።")

    # ---------------- Fun Mini-Games & Challenges ----------------
    def _game_scope(msg: Message) -> str:
        is_grp = msg.chat.type in {"group", "supergroup"}
        return f"group:{msg.chat.id}" if is_grp else f"user:{msg.from_user.id if msg.from_user else 0}"

    @router.message(Command("riddle"))
    async def cmd_riddle(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        update_user_style_profile(db, uid, "/riddle", favorite_game="riddle")
        await msg.reply(start_riddle_game(db, _game_scope(msg), uid))

    @router.message(Command("bizmath"))
    async def cmd_bizmath(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        update_user_style_profile(db, uid, "/bizmath", favorite_game="bizmath")
        await msg.reply(start_bizmath_game(db, _game_scope(msg), uid))

    @router.message(Command("emoji"))
    async def cmd_emoji(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        update_user_style_profile(db, uid, "/emoji", favorite_game="emoji")
        await msg.reply(start_emoji_game(db, _game_scope(msg), uid))

    @router.message(Command("english_battle"))
    async def cmd_english_battle(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        update_user_style_profile(db, uid, "/english_battle", favorite_game="english")
        await msg.reply(start_english_battle(db, _game_scope(msg), uid))

    @router.message(Command("wyr"))
    async def cmd_wyr(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        update_user_style_profile(db, uid, "/wyr", favorite_game="wyr")
        await msg.reply(pick_wyr())

    @router.message(Command("pitch"))
    async def cmd_pitch(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        update_user_style_profile(db, uid, "/pitch", favorite_game="pitch")
        await msg.reply(start_pitch_game(db, _game_scope(msg), uid))

    @router.message(Command("joke"))
    async def cmd_joke(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        await msg.reply(pick_fresh_joke(db, uid))

    @router.message(Command("leaderboard"))
    async def cmd_leaderboard(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(format_weekly_leaderboard(db))

    @router.message(Command("badges"))
    async def cmd_badges(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(format_weekly_badges(db))

    @router.message(Command("story"))
    async def cmd_story(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(start_story_chaos(db, _game_scope(msg), msg.from_user.id if msg.from_user else 0))

    @router.message(Command("bluff"))
    async def cmd_bluff(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(start_bluff_game(db, _game_scope(msg), msg.from_user.id if msg.from_user else 0))

    @router.message(Command("chain"))
    async def cmd_chain(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(start_word_chain(db, _game_scope(msg), msg.from_user.id if msg.from_user else 0))

    @router.message(Command("pop_emoji"))
    async def cmd_pop_emoji(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(start_pop_emoji(db, _game_scope(msg), msg.from_user.id if msg.from_user else 0))

    @router.message(Command("debate"))
    async def cmd_debate(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(get_crazy_debate())

    @router.message(Command("roast"))
    async def cmd_roast(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else None
        paused = db.get_bool_state(f"teasing_paused:{uid}", default=False) if uid else False
        await msg.reply(get_opt_in_roast(teasing_allowed=not paused))

    @router.message(Command("fortune"))
    async def cmd_fortune(msg: Message) -> None:
        _track_bot_user(msg)
        await msg.reply(get_fortune())

    @router.message(Command("spin"))
    async def cmd_spin(msg: Message, command: CommandObject) -> None:
        _track_bot_user(msg)
        await msg.reply(flip_coin_or_spin(command.args or ""))

    @router.message(Command("enka"))
    async def cmd_enka(msg: Message) -> None:
        _track_bot_user(msg)
        uid = msg.from_user.id if msg.from_user else 0
        update_user_style_profile(db, uid, "/enka", favorite_game="enka")
        await msg.reply(start_enka_bot_leads(db, _game_scope(msg), uid))

    @router.message(Command("cancel_game"))
    async def cmd_cancel_game(msg: Message) -> None:
        clear_active_game(db, _game_scope(msg))
        await msg.reply("ጨዋታው ቆሟል — ሌላ ጊዜ እንደገና እንጫወት! 😄")

    @router.message(Command("quiet"))
    async def cmd_quiet(msg: Message, command: CommandObject) -> None:
        if not _is_real_admin(msg):
            await _reject_non_admin(msg)
            return
        arg = (command.args or "").strip().lower()
        if arg not in {"on", "off"}:
            st = "ON" if db.get_bool_state("smart_quiet_enabled", default=False) else "OFF"
            await msg.reply(f"Smart Quiet Mode: {st}\nአጠቃቀም: /quiet on ወይም /quiet off")
            return
        db.set_state("smart_quiet_enabled", "true" if arg == "on" else "false")
        await msg.reply(
            "🤫 Smart Quiet Mode: ON (በግሩፕ ውስጥ ስጠራ/Reply ስደረግ ብቻ እመልሳለሁ!)"
            if arg == "on"
            else "😄 Smart Quiet Mode: OFF (በተፈጥሮ ወሬ ውስጥ እሳተፋለሁ!)"
        )

    @router.message(Command("toggle_bot"))
    async def cmd_toggle_bot(msg: Message, command: CommandObject) -> None:
        if not _require_admin(msg):
            await _reject_non_admin(msg)
            return
        arg = (command.args or "").strip().lower()
        if arg not in {"on", "off"}:
            await msg.reply("አጠቃቀም: /toggle_bot on ወይም /toggle_bot off")
            return
        db.set_state("bot_enabled", "true" if arg == "on" else "false")
        await msg.reply(f"✅ ቦት ምላሽ: {'በርቷል' if arg == 'on' else 'ቆሟል'}")

    # ---------------- Natural Conversation Handler ----------------
    _NAME_TRIGGERS = ("አሚር", "amir", "ቦት", "bot", "aljeberti", "አልጀብርቲ", "አል-ጀበርቲ")
    _SMART_INTENTS = {
        Intent.GREETING,
        Intent.CASUAL_CONVERSATION,
        Intent.JOKE,
        Intent.PROJECT_INFORMATION,
        Intent.PAYMENT_INFORMATION,
        Intent.STUDENT_REGISTRATION,
        Intent.TRIP_INFORMATION,
        Intent.ORGANIZER_INFORMATION,
        Intent.PROJECT_DECISION,
        Intent.SCHOOL_EDUCATION,
        Intent.STUDENT_INFO,
        Intent.TEACHER_INFO,
        Intent.RESTRICTED_PII,
        Intent.COMPLAINT,
    }

    @router.message(F.text)
    async def handle_text(msg: Message) -> None:
        # Never respond to bots (prevents Oct 28 flood loops!)
        if msg.from_user and msg.from_user.is_bot:
            return
        _track_bot_user(msg)
        text = (msg.text or "").strip()
        if not text or text.startswith("/"):
            return

        is_group = msg.chat.type in {"group", "supergroup"}
        bot_uid = bot_user_id_holder.get("id")
        bot_username = (bot_user_id_holder.get("username") or settings.telegram_bot_username).lower()
        lower = text.lower()

        # Admin broadcast wizard / announcement edit-reply interception (DM follow-up after pressing Edit)
        if not is_group and _is_real_admin(msg):
            bw_key = f"editing_bw_job:{msg.from_user.id}"
            bw_editing = db.get_state(bw_key, "") or ""
            if bw_editing.isdigit():
                job_id = int(bw_editing)
                db.set_state(bw_key, "")
                update_broadcast_draft_text(db, job_id, text)
                job = get_broadcast_job(db, job_id)
                if job and job["workflow_stage"] == "ready_confirm":
                    await msg.reply(format_broadcast_confirmation(db, job_id), reply_markup=_bw_final_kb(job_id))
                elif job:
                    await msg.reply(_format_bw_review_text(job), reply_markup=_bw_review_kb(job_id))
                return
            edit_key = f"editing_sg_draft:{msg.from_user.id}"
            editing_id = db.get_state(edit_key, "") or ""
            if editing_id.isdigit():
                draft_id = int(editing_id)
                db.set_state(edit_key, "")
                with db._lock:
                    db._conn.execute(
                        "UPDATE admin_broadcast_drafts SET improved_text=? WHERE draft_id=? AND status='pending'",
                        (text, draft_id),
                    )
                    db._conn.commit()
                await msg.reply(
                    f"✏️ የተስተካከለው ማስታወቂያ (Draft #{draft_id}) — ገና አልተላከም:\n\n{text}",
                    reply_markup=_send_group_kb(draft_id),
                )
                return

        # Clean 7-button Main Menu keyboard routing (normal free text ALWAYS works without buttons!)
        if not is_group and text in MAIN_MENU_BUTTONS:
            if text == BTN_CHAT:
                await msg.reply("💬 JEBERTI AI ዝግጁ ነው! በአማርኛ፣ በእንግሊዝኛ ወይም በላቲን ፊደል ማንኛውንም ጥያቄ ይጻፉ።")
            elif text == BTN_PAYMENT:
                await _send_private_payment_reply(msg)
            elif text == BTN_STUDENTS:
                await msg.reply("🎓 የተማሪ መረጃ ለመፈለግ /student <ሙሉ ስም> ይጻፉ (ምሳሌ: /student ABDULSELAM) — የግል ፋይዳ/እናት ስም አይጋራም።")
            elif text == BTN_SCHOOL:
                await msg.reply(
                    "🏫 Aljeberti School — Grade 8 (Halaba Qulito, Ethiopia)\n"
                    "• መምህራንን ለመፈለግ: /teacher <ስም ወይም ትምህርት> (ምሳሌ: /teacher Tagese ወይም /teacher Science)\n"
                    "• ስለ ሚኒስትሪ ፈተናና ትምህርት በቀጥታ ይጠይቁ!"
                )
            elif text == BTN_FAREWELL:
                parts = ["🚌 የአልጀብርቲ 8ኛ ክፍል ስንብትና የሃዋሳ ጉዞ:"]
                for fid in ("FACT-002", "FACT-003", "FACT-006", "FACT-012"):
                    f = db.get_fact(fid)
                    if f:
                        parts.append(f"\n• {f['info']}")
                await msg.reply("\n".join(parts))
            elif text == BTN_ANNOUNCEMENTS:
                with db._lock:
                    rows = db._conn.execute(
                        "SELECT title, body_sanitized, date_iso FROM announcements ORDER BY rowid DESC LIMIT 3"
                    ).fetchall()
                if not rows:
                    await msg.reply("📢 እስካሁን የታተመ ማስታወቂያ የለም።")
                else:
                    out = ["📢 የቅርብ ጊዜ ማስታወቂያዎች:"]
                    for r in rows:
                        out.append(f"\n• {(r['body_sanitized'] or r['title'])[:240]}")
                    await msg.reply("\n".join(out)[:3900])
            elif text == BTN_ABOUT:
                await msg.reply(format_start())
            return

        if is_group:
            mentioned = f"@{bot_username}" in lower or "@aljeberti8bot" in lower
            replied_to_bot = bool(
                msg.reply_to_message
                and msg.reply_to_message.from_user
                and (
                    (bot_uid and msg.reply_to_message.from_user.id == bot_uid)
                    or (
                        msg.reply_to_message.from_user.username
                        and msg.reply_to_message.from_user.username.lower() == bot_username
                    )
                )
            )
            called_by_name = any(trig in lower for trig in _NAME_TRIGGERS)
            is_question = "?" in text or "؟" in text
            mode = settings.group_reply_mode
            enka_passthrough = is_enka_trigger(text) or is_enka_active(db, _game_scope(msg))

            is_addressed = mentioned or replied_to_bot or called_by_name or enka_passthrough
            if not should_jump_in_smart_quiet(db, text, is_group=True, is_addressed=is_addressed, group_reply_mode=mode):
                return

            should_reply = False
            reason = "ignored"
            if enka_passthrough:
                should_reply, reason = True, "enka_game"
            elif mentioned:
                should_reply, reason = True, "mention"
            elif replied_to_bot:
                should_reply, reason = True, "reply_to_bot"
            elif called_by_name:
                should_reply, reason = True, "called_by_name"
            elif mode == "all":
                should_reply, reason = True, "mode_all"
            elif mode == "smart":
                intent = detect_intent(text)
                if is_question or intent in _SMART_INTENTS:
                    should_reply, reason = True, f"smart:{intent.value}"

            if not should_reply:
                logger.debug(
                    "Group msg skipped chat=%s mode=%s text=%r",
                    msg.chat.id, mode, text[:60],
                )
                return

            logger.info(
                "Group msg accepted (%s) chat=%s thread=%s user=%s text=%r",
                reason,
                msg.chat.id,
                getattr(msg, "message_thread_id", None),
                msg.from_user.id if msg.from_user else None,
                text[:80],
            )

        if not db.get_bool_state("bot_enabled", default=True) and not _require_admin(msg):
            return

        if _is_duplicate_or_cooled(msg):
            logger.info("Msg skipped due to cooldown/duplicate chat=%s msg=%s", msg.chat.id, msg.message_id)
            return

        # Strip @bot_username mentions for cleaner retrieval
        cleaned = (
            text.replace(f"@{bot_username}", "")
            .replace(f"@{settings.telegram_bot_username}", "")
            .replace("@aljeberti8bot", "")
            .strip()
        )
        if not cleaned:
            cleaned = "ሰላም"

        # Check on-demand voice request ("በድምጽ ንገረኝ") OR persistent /voice on mode!
        _voice_triggers = (
            "በድምጽ ንገረኝ", "በድምፅ ንገረኝ", "በድምጽ መልስ", "በድምፅ መልስ",
            "በድምጽ አንብበው", "በድምጽ አውራ", "say it in voice", "reply in voice", "voice reply",
        )
        low_cl = cleaned.lower()
        wants_voice_once = any(vt in low_cl for vt in _voice_triggers)
        if wants_voice_once:
            for vt in _voice_triggers:
                cleaned = cleaned.replace(vt, "").replace(vt.title(), "")
            cleaned = cleaned.strip(" ,.!?;:።፣") or "ሰላም"
        _v_key = f"voice_mode:group:{msg.chat.id}" if is_group else f"voice_mode:user:{msg.from_user.id if msg.from_user else 0}"
        send_voice_reply = wants_voice_once or db.get_bool_state(_v_key, default=False)

        res = await engine.answer(
            text=cleaned,
            user_id=msg.from_user.id if msg.from_user else None,
            username=msg.from_user.username if msg.from_user and msg.from_user.username else "",
            chat_id=str(msg.chat.id),
            is_group=is_group,
            sender_name=getattr(msg.from_user, "first_name", "") or "" if msg.from_user else "",
            replied_to_text=(getattr(msg.reply_to_message, "text", "") or "") if msg.reply_to_message else "",
        )
        try:
            voice_poem = (res.get("voice_text") or "").strip()
            auto_voice = bool(voice_poem) or send_voice_reply
            if auto_voice:
                speak_body = voice_poem if (voice_poem and not send_voice_reply) else res["reply"]
                tts_res = await synthesize_amharic_voice(speak_body)
                if tts_res:
                    tts_bytes, ext, is_ogg_voice = tts_res
                    vf = BufferedInputFile(tts_bytes, filename=f"jeberti_reply.{ext}")
                    cap = res["reply"][:1000] if (voice_poem or not is_ogg_voice) else None
                    if is_ogg_voice:
                        await msg.reply_voice(voice=vf, caption=cap)
                    else:
                        await msg.reply_audio(audio=vf, title="ጀበርቲ AI", performer="JEBERTI AI", caption=cap)
                else:
                    await msg.reply(res["reply"])
            else:
                await msg.reply(res["reply"])
            logger.info(
                "Replied chat=%s intent=%s voice=%s fallback=%s model=%s",
                msg.chat.id,
                res.get("intent"),
                auto_voice,
                res.get("used_fallback"),
                getattr(engine.llm, "last_model_used", ""),
            )
        except Exception as exc:
            logger.warning("Failed to send reply in chat=%s: %s", msg.chat.id, exc)
            log_system_error(db, "telegram_reply", "send_error", str(exc))

    async def _download_tg_file_bytes(bot: Bot, file_id: str, max_bytes: int = 8 * 1024 * 1024) -> Optional[bytes]:
        try:
            tg_file = await bot.get_file(file_id)
            if tg_file.file_size and tg_file.file_size > max_bytes:
                return None
            if not tg_file.file_path:
                return None
            buf = io.BytesIO()
            await bot.download_file(tg_file.file_path, destination=buf)
            data = buf.getvalue()
            return data if (data and len(data) <= max_bytes) else None
        except Exception as exc:
            logger.warning("Failed to download Telegram file %s: %s", file_id[:16], exc)
            return None

    def _should_answer_media_in_group(msg: Message) -> bool:
        bot_uid = bot_user_id_holder.get("id")
        bot_username = (bot_user_id_holder.get("username") or settings.telegram_bot_username).lower()
        cap = (msg.caption or "").lower()
        replied_to_bot = bool(
            msg.reply_to_message
            and msg.reply_to_message.from_user
            and (
                (bot_uid and msg.reply_to_message.from_user.id == bot_uid)
                or (
                    msg.reply_to_message.from_user.username
                    and msg.reply_to_message.from_user.username.lower() == bot_username
                )
            )
        )
        mentioned = f"@{bot_username}" in cap or "@aljeberti8bot" in cap
        if replied_to_bot or mentioned:
            return True
        if settings.group_reply_mode == "all":
            return should_jump_in_smart_quiet(db, cap or "media", is_group=True, is_addressed=False, group_reply_mode="all")
        return False

    # Vision handler — genuinely sees stickers (.webp + animated thumbnails) & photos via Gemini Vision!
    @router.message(F.sticker | F.photo)
    async def handle_visual_media(msg: Message, bot: Bot) -> None:
        if msg.from_user and msg.from_user.is_bot:
            return
        _track_bot_user(msg)
        is_group = msg.chat.type in {"group", "supergroup"}
        if is_group and not _should_answer_media_in_group(msg):
            return
        if not db.get_bool_state("bot_enabled", default=True) and not _require_admin(msg):
            return
        if _is_duplicate_or_cooled(msg):
            return

        media_bytes: Optional[bytes] = None
        mime_type = "image/jpeg"
        sticker_emoji = ""
        sticker_set = ""
        kind = "photo"

        if msg.sticker:
            kind = "sticker"
            st = msg.sticker
            sticker_emoji = st.emoji or ""
            sticker_set = st.set_name or ""
            if not st.is_animated and not st.is_video:
                media_bytes = await _download_tg_file_bytes(bot, st.file_id, max_bytes=4 * 1024 * 1024)
                mime_type = "image/webp"
            elif st.thumbnail:
                media_bytes = await _download_tg_file_bytes(bot, st.thumbnail.file_id, max_bytes=2 * 1024 * 1024)
                mime_type = "image/jpeg"
        elif msg.photo:
            kind = "photo"
            # Pick highest resolution within 8MB
            chosen_photo = msg.photo[-1]
            if chosen_photo.file_size and chosen_photo.file_size > 8 * 1024 * 1024 and len(msg.photo) > 1:
                chosen_photo = msg.photo[-2]
            media_bytes = await _download_tg_file_bytes(bot, chosen_photo.file_id, max_bytes=8 * 1024 * 1024)
            mime_type = "image/jpeg"

        res = await engine.answer_media(
            media_kind=kind,
            media_bytes=media_bytes,
            mime_type=mime_type,
            caption=msg.caption or "",
            sticker_emoji=sticker_emoji,
            sticker_set=sticker_set,
            user_id=msg.from_user.id if msg.from_user else None,
            username=msg.from_user.username if msg.from_user and msg.from_user.username else "",
            chat_id=str(msg.chat.id),
            is_group=is_group,
            sender_name=getattr(msg.from_user, "first_name", "") or "" if msg.from_user else "",
            replied_to_text=(getattr(msg.reply_to_message, "text", "") or "") if msg.reply_to_message else "",
        )
        try:
            await msg.reply(res["reply"])
            logger.info("Replied to %s chat=%s fallback=%s model=%s", kind, msg.chat.id, res.get("used_fallback"), getattr(engine.llm, "last_model_used", ""))
        except Exception as exc:
            logger.warning("Failed to send %s reply in chat=%s: %s", kind, msg.chat.id, exc)
            log_system_error(db, "telegram_reply", f"{kind}_send_error", str(exc))

    # Voice handler — hears Amharic/English voice notes via Gemini & replies in male Amharic voice (edge-tts)!
    @router.message(F.voice | F.audio)
    async def handle_voice_media(msg: Message, bot: Bot) -> None:
        if msg.from_user and msg.from_user.is_bot:
            return
        _track_bot_user(msg)
        is_group = msg.chat.type in {"group", "supergroup"}
        if is_group and not _should_answer_media_in_group(msg):
            return
        if not db.get_bool_state("bot_enabled", default=True) and not _require_admin(msg):
            return
        if _is_duplicate_or_cooled(msg):
            return

        if msg.voice:
            media_obj = msg.voice
            mime_type = msg.voice.mime_type or "audio/ogg"
        else:
            media_obj = msg.audio
            mime_type = (msg.audio.mime_type if msg.audio and msg.audio.mime_type else "audio/mpeg")

        if media_obj and getattr(media_obj, "duration", 0) and media_obj.duration > 120:
            await msg.reply("ይቅርታ ብሮ፣ ድምጹ ከ2 ደቂቃ በላይ ረዝሟል — አጠር አድርገህ ላከውና ልስማው! 🎙️")
            return

        try:
            await bot.send_chat_action(chat_id=msg.chat.id, action="record_voice")
        except Exception:
            pass

        audio_bytes = await _download_tg_file_bytes(bot, media_obj.file_id, max_bytes=10 * 1024 * 1024) if media_obj else None
        if not audio_bytes:
            await msg.reply("ይቅርታ ብሮ፣ ድምጹን ማውረድ አልቻልኩም — ቆይ እንደገና ላከው!")
            return

        res = await engine.answer_media(
            media_kind="voice",
            media_bytes=audio_bytes,
            mime_type=mime_type,
            caption=msg.caption or "",
            user_id=msg.from_user.id if msg.from_user else None,
            username=msg.from_user.username if msg.from_user and msg.from_user.username else "",
            chat_id=str(msg.chat.id),
            is_group=is_group,
            sender_name=getattr(msg.from_user, "first_name", "") or "" if msg.from_user else "",
            replied_to_text=(getattr(msg.reply_to_message, "text", "") or "") if msg.reply_to_message else "",
        )
        reply_text = res["reply"]
        tts_res = await synthesize_amharic_voice(reply_text)
        try:
            if tts_res:
                tts_bytes, ext, is_ogg_voice = tts_res
                voice_file = BufferedInputFile(tts_bytes, filename=f"jeberti_reply.{ext}")
                if is_ogg_voice:
                    await msg.reply_voice(voice=voice_file)
                else:
                    await msg.reply_audio(audio=voice_file, title="ጀበርቲ AI", performer="JEBERTI AI", caption=reply_text[:900])
            else:
                await msg.reply(reply_text)
            logger.info("Replied to voice chat=%s tts=%s fallback=%s", msg.chat.id, bool(tts_res), res.get("used_fallback"))
        except Exception as exc:
            logger.warning("Voice send failed (%s); falling back to text.", exc)
            try:
                await msg.reply(reply_text)
            except Exception as exc2:
                log_system_error(db, "telegram_reply", "voice_send_error", str(exc2))

    # Videos still get an honest reply (no heavy video download on free tier)
    @router.message(F.video)
    async def handle_video_media(msg: Message) -> None:
        if msg.from_user and msg.from_user.is_bot:
            return
        _track_bot_user(msg)
        is_group = msg.chat.type in {"group", "supergroup"}
        if is_group and not _should_answer_media_in_group(msg):
            return
        await msg.reply("ቪዲዮውን ማየት አልችልም — ስለ ምን እንደሆነ በጽሁፍ ወይም በድምጽ ንገረኝ 🙂")

    return router
