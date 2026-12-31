from __future__ import annotations

import asyncio
import logging
import sys
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher
from aiohttp import web

from bot_core.admin.dashboard import log_system_error
from bot_core.admin.service import AdminService
from bot_core.ai.engine import ConversationEngine
from bot_core.ai.provider import GeminiProvider
from bot_core.bot.handlers import build_router
from bot_core.config.settings import load_settings
from bot_core.database.db import Database
from bot_core.knowledge.retriever import KnowledgeRetriever
from bot_core.knowledge.seed_data import seed_initial_knowledge
from bot_core.security.privacy import SecretRedactingFilter
from bot_core.services.scheduler import DailyGreetingScheduler
from bot_core.sheets.announcer import PaymentAnnouncer
from bot_core.sheets.client import GoogleSheetsClient
from bot_core.web.server import create_web_app


def setup_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(SecretRedactingFilter())
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    )
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(handler)


async def run() -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    logger = logging.getLogger("aljeberti")

    if not settings.telegram_bot_token or "YOUR_TELEGRAM" in settings.telegram_bot_token:
        logger.error("TELEGRAM_BOT_TOKEN is missing! Set it in .env or SillyDev environment variables.")
        sys.exit(1)

    db = Database(settings.db_path)
    seeded = seed_initial_knowledge(db)
    logger.info("Initialized SQLite DB at %s (%d initial facts seeded).", settings.db_path, seeded)

    llm = GeminiProvider(settings)
    if not llm.is_configured():
        logger.warning("GEMINI_API_KEY is not configured; bot will use grounded knowledge fallback.")
    else:
        logger.info("Gemini configured | primary=%s | candidates=%s", settings.gemini_model, llm._model_candidates())

    retriever = KnowledgeRetriever(db)
    sheets = GoogleSheetsClient(settings)
    announcer = PaymentAnnouncer(db)
    admin = AdminService(settings, db, sheets, announcer)
    engine = ConversationEngine(settings, db, llm, retriever)

    bot = Bot(token=settings.telegram_bot_token)
    dp = Dispatcher()
    bot_user_id_holder: dict[str, int | None] = {"id": None}

    async def send_group_message(text: str) -> int:
        sent = await bot.send_message(chat_id=settings.telegram_group_chat_id, text=text)
        return sent.message_id

    async def send_chat_message(chat_id: str, text: str) -> int:
        sent = await bot.send_message(chat_id=chat_id, text=text)
        return sent.message_id

    async def sync_sheets() -> dict:
        try:
            data = await sheets.fetch_all()
            students = data["summary"]["students"]
            payments = data["payments"]
            discrepancies = data["discrepancies"]

            # Detect first-ever sync so we baseline historical records instead of spamming old ones!
            is_first_sync = db.get_state("sheets_baselined") != "true"
            previous_students = db.get_students_snapshot()

            # 1. Detect verified payment increases on 'ዋና ማጠቃለያ' dashboard (after baseline)
            announced = 0
            if settings.auto_announce_payments and not is_first_sync and previous_students:
                dash_results = await announcer.process_summary_diff(
                    previous_students=previous_students,
                    current_students=students,
                    send_fn=send_group_message,
                )
                announced += sum(1 for r in dash_results if r.get("action") == "announced")

            # 2. Persist updated snapshots
            db.replace_students_snapshot(students)
            db.replace_payments_snapshot(payments)
            db.set_state("sheets_last_sync", datetime.now(timezone.utc).isoformat(timespec="seconds"))
            db.set_state("sheets_last_error", "")
            db.set_state("sheets_discrepancies", " | ".join(discrepancies))

            # 2b. Cross-check ID<->name conflicts:
            #     - ALWAYS DM admin immediately for conflicts on authoritative 'ዋና ማጠቃለያ'.
            #     - Secondary legacy tabs ('የተማሪዎች መዝገብ' / 'የክፍያ መዝገብ') are still logged &
            #       quarantined in security.py, but do NOT spam admin DMs unless explicitly enabled
            #       via runtime_state key `sheet_secondary_alerts=true`.
            import hashlib as _hashlib
            primary_conflicts: list[str] = []
            secondary_conflicts: list[str] = list(discrepancies)
            try:
                from bot_core.sheets.security import _student_name_matches
                with db._lock:
                    roster_rows = db._conn.execute(
                        "SELECT student_id, official_full_name, confirmed_amharic_name, sheet_student_id "
                        "FROM students WHERE sheet_student_id IS NOT NULL AND TRIM(sheet_student_id) != ''"
                    ).fetchall()
                roster_by_sheet = {str(r["sheet_student_id"]).strip().upper(): r for r in roster_rows}
                for st in students:
                    sid = str(st.get("student_id", "")).strip().upper()
                    rrow = roster_by_sheet.get(sid)
                    if rrow and not _student_name_matches(rrow, st.get("full_name", "")):
                        primary_conflicts.append(
                            f"ዋና ማጠቃለያ ግጭት: መለያ {sid} ({st.get('full_name', '')}) ከመዝገቡ ({rrow['confirmed_amharic_name'] or rrow['official_full_name']}) ጋር አይመሳሰልም"
                        )
                for p in payments:
                    sid = str(p.get("student_id", "")).strip().upper()
                    rrow = roster_by_sheet.get(sid)
                    if rrow and not _student_name_matches(rrow, p.get("student_name", "")):
                        secondary_conflicts.append(
                            f"የክፍያ መዝገብ ግጭት: መለያ {sid} ({p.get('student_name', '')}) ከመዝገቡ ({rrow['confirmed_amharic_name'] or rrow['official_full_name']}) ጋር አይመሳሰልም"
                        )
            except Exception as exc_chk:
                logger.debug("Conflict cross-check skipped: %s", exc_chk)

            include_secondary = db.get_bool_state("sheet_secondary_alerts", default=False)
            conflict_items = list(dict.fromkeys(primary_conflicts + (secondary_conflicts if include_secondary else [])))
            if secondary_conflicts and not include_secondary:
                logger.debug("Secondary Sheet tab discrepancies logged (%d items); DM muted.", len(secondary_conflicts))
            if conflict_items:
                c_hash = _hashlib.sha256("||".join(sorted(conflict_items)).encode("utf-8")).hexdigest()[:16]
                prev_hash = db.get_state("sheets_last_conflict_hash", "")
                if c_hash != prev_hash and settings.owner_user_id:
                    bullets = "\n".join(f"• {c[:160]}" for c in conflict_items[:6])
                    extra = f"\n...እና ሌሎች {len(conflict_items) - 6} ግጭቶች" if len(conflict_items) > 6 else ""
                    alert_msg = (
                        "⚠️ የGoogle Sheet መለያ ግጭት ማስጠንቀቂያ!\n"
                        "ይህ መለያ ተጋጭቷል — እባክህ ታቦቹን አጣራ:\n\n"
                        f"{bullets}{extra}\n\n"
                        "🔒 እስኪስተካከል ድረስ የተጋጩት መለያዎች አውቶማቲክ ማስታወቂያ አይላክላቸውም።"
                    )
                    try:
                        await bot.send_message(chat_id=settings.owner_user_id, text=alert_msg)
                        db.set_state("sheets_last_conflict_hash", c_hash)
                        logger.info("Sent Sheet conflict DM alert to admin (hash=%s, count=%d).", c_hash, len(conflict_items))
                    except Exception as exc_dm:
                        logger.warning("Could not DM admin about Sheet conflict: %s", exc_dm)
            else:
                if db.get_state("sheets_last_conflict_hash", ""):
                    db.set_state("sheets_last_conflict_hash", "")

            # 3. Also process detailed 'የክፍያ መዝገብ' rows (idempotent via payment_id)
            if settings.auto_announce_payments and payments:
                results = await announcer.process_batch(
                    payments=payments,
                    known_students=students,
                    send_fn=send_group_message,
                    seed_only=is_first_sync,
                )
                announced += sum(1 for r in results if r.get("action") == "announced")

            if is_first_sync:
                db.set_state("sheets_baselined", "true")
                logger.info(
                    "Baseline sync complete (%d students, %d payments marked as historical).",
                    len(students), len(payments),
                )

            # 4. Enqueue verified private DM alerts strictly by verified sheet_student_id + name cross-check!
            if settings.auto_announce_payments and not is_first_sync and payments:
                from bot_core.sheets.security import get_link_by_verified_sheet_id
                for p in payments:
                    lnk = get_link_by_verified_sheet_id(
                        db,
                        p.get("student_id", ""),
                        reported_name=p.get("student_name", ""),
                    )
                    if lnk:
                        announcer.enqueue_private_notification(
                            payment=p,
                            target_tg_user_id=int(lnk["telegram_user_id"]),
                            student_id=lnk["student_id"],
                        )
            if settings.auto_announce_payments and not announcer.is_paused():
                await announcer.flush_delivery_queue(send_chat_message)

            return {
                "ok": True,
                "students": len(students),
                "total_collected": data["summary"]["total_collected"],
                "payments": len(payments),
                "announced": announced,
                "discrepancies": discrepancies,
            }
        except Exception as exc:
            logger.warning("Google Sheets sync failed: %s", exc)
            db.set_state("sheets_last_error", str(exc)[:250])
            log_system_error(db, "sheets_sync", "sync_error", str(exc))
            return {"ok": False, "error": str(exc)}

    engine.refresh_sheets_fn = sync_sheets

    async def reconciliation_loop() -> None:
        # Initial sync shortly after boot
        await sync_sheets()
        interval = max(30, settings.sheets_sync_interval_seconds)
        while True:
            await asyncio.sleep(interval)
            await sync_sheets()

    # Persistent Telegram update_id deduplication middleware
    @dp.update.outer_middleware()
    async def dedup_update_middleware(handler, event, data):
        uid = getattr(event, "update_id", None)
        if uid is not None:
            chat_id = ""
            msg = getattr(event, "message", None)
            if msg and getattr(msg, "chat", None):
                chat_id = str(msg.chat.id)
            if not db.mark_update_processed(int(uid), chat_id=chat_id):
                logger.info("Skipped duplicate update_id=%s", uid)
                return None
        return await handler(event, data)

    dp.include_router(
        build_router(
            settings=settings,
            db=db,
            engine=engine,
            admin=admin,
            announcer=announcer,
            sync_sheets_fn=sync_sheets,
            bot_user_id_holder=bot_user_id_holder,
        )
    )

    runner: web.AppRunner | None = None
    if settings.enable_web_server:
        web_app = create_web_app(settings, db, announcer, send_group_message, sync_sheets)
        runner = web.AppRunner(web_app)
        await runner.setup()
        site = web.TCPSite(runner, settings.web_host, settings.web_port)
        await site.start()
        logger.info("Webhook & /health server listening on %s:%d", settings.web_host, settings.web_port)

    me = await bot.get_me()
    bot_user_id_holder["id"] = me.id
    bot_user_id_holder["username"] = me.username or settings.telegram_bot_username
    logger.info(
        "Started @%s (id=%s) for group %s | group_reply_mode=%s",
        me.username,
        me.id,
        settings.telegram_group_chat_id,
        settings.group_reply_mode,
    )
    try:
        await bot.delete_webhook(drop_pending_updates=False)
    except Exception as exc:
        logger.warning("Could not delete webhook before polling: %s", exc)

    sync_task = asyncio.create_task(reconciliation_loop())
    scheduler = DailyGreetingScheduler(settings=settings, db=db, send_group_fn=send_group_message, llm=engine.llm)
    greeting_task = asyncio.create_task(scheduler.run_forever())
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        logger.info("Graceful shutdown initiated for JEBERTI AI.")
        sync_task.cancel()
        greeting_task.cancel()
        if runner:
            await runner.cleanup()
        await bot.session.close()
        db.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
