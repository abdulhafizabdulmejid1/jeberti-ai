from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Awaitable, Callable, Optional

from aiohttp import web

from bot_core.config.settings import Settings
from bot_core.database.db import Database
from bot_core.security.privacy import verify_webhook_secret
from bot_core.sheets.announcer import PaymentAnnouncer

logger = logging.getLogger(__name__)

SendFn = Callable[[str], Awaitable[Optional[int]]]
SyncFn = Callable[..., Awaitable[dict]]


def create_web_app(
    settings: Settings,
    db: Database,
    announcer: PaymentAnnouncer,
    send_group_fn: SendFn,
    sync_sheets_fn: SyncFn,
) -> web.Application:
    """Lightweight aiohttp server providing /health and authenticated /webhook/payment."""
    app = web.Application()

    async def health_handler(_request: web.Request) -> web.Response:
        stats = db.get_stats()
        return web.json_response(
            {
                "status": "ok",
                "service": "aljeberti-ai-secretary",
                "sheets_last_sync": db.get_state("sheets_last_sync", "never"),
                "announcements_paused": announcer.is_paused(),
                "bot_enabled": db.get_bool_state("bot_enabled", default=True),
                "stats": stats,
            }
        )

    async def payment_webhook_handler(request: web.Request) -> web.Response:
        provided_secret = request.headers.get("X-Webhook-Secret", "")
        if not verify_webhook_secret(provided_secret, settings.webhook_secret):
            logger.warning("Rejected unauthorized webhook request from %s", request.remote)
            db.record_webhook_event(
                event_id=f"unauth-{hashlib.sha256(str(request.remote).encode()).hexdigest()[:10]}-{id(request)}",
                source="webhook",
                event_type="unauthorized",
                tab_name="",
                payload_summary="invalid X-Webhook-Secret",
                status="rejected",
                error="unauthorized",
            )
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)

        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "invalid_json"}, status=400)

        event_type = str(payload.get("event", "payment_updated")).lower()
        tab_name = str(payload.get("tab", "")).strip()
        raw_eid = str(payload.get("event_id", "")).strip()
        if not raw_eid:
            raw_eid = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]

        is_new = db.record_webhook_event(
            event_id=raw_eid,
            source=str(payload.get("source", "apps_script")),
            event_type=event_type,
            tab_name=tab_name,
            payload_summary=f"event={event_type} tab={tab_name}",
            status="received",
        )
        if not is_new:
            logger.info("Skipped duplicate webhook event_id=%s", raw_eid)
            return web.json_response({"ok": True, "duplicate": True, "event_id": raw_eid})

        # Dashboard edit / sheet_edited / sync: wait briefly for formula recalculation, then re-fetch & diff
        if event_type in {"sync", "sheet_edited", "summary_updated"} or tab_name == "ዋና ማጠቃለያ":
            delay = float(payload.get("verify_delay_seconds", 2.0))
            if delay > 0:
                await asyncio.sleep(min(delay, 10.0))
            try:
                res = await sync_sheets_fn()
                status = "announced" if (res.get("announced", 0) > 0) else ("failed" if not res.get("ok") else "skipped")
                db.record_webhook_event(raw_eid, "apps_script", event_type, tab_name, f"students={res.get('students')} announced={res.get('announced')}", status, str(res.get("error", "")))
                return web.json_response({"ok": bool(res.get("ok")), "event": event_type, "result": res})
            except Exception as exc:
                db.record_webhook_event(raw_eid, "apps_script", event_type, tab_name, "sync_exception", "failed", str(exc))
                return web.json_response({"ok": False, "error": str(exc)}, status=500)

        payment = payload.get("payment") if isinstance(payload.get("payment"), dict) else payload
        if not isinstance(payment, dict) or not payment.get("payment_id"):
            db.record_webhook_event(raw_eid, "apps_script", event_type, tab_name, "missing_payment_id", "rejected", "missing_payment_id")
            return web.json_response({"ok": False, "error": "missing_payment_id"}, status=400)

        students = db.get_students_snapshot()
        if not students:
            try:
                await sync_sheets_fn()
                students = db.get_students_snapshot()
            except Exception as exc:
                logger.warning("Pre-webhook sync failed: %s", exc)

        result = await announcer.process_payment(
            payment=payment,
            known_students=students,
            send_fn=send_group_fn,
            seed_only=False,
        )
        act = result.get("action", "skipped")
        evt_status = "announced" if act == "announced" else ("failed" if act == "failed" else "skipped")
        db.record_webhook_event(
            raw_eid,
            "apps_script",
            event_type,
            tab_name or "የክፍያ መዝገብ",
            f"pid={payment.get('payment_id')} action={act}",
            evt_status,
            str(result.get("error", "")),
        )
        return web.json_response({"ok": True, "result": result})

    app.router.add_get("/health", health_handler)
    app.router.add_get("/", health_handler)
    app.router.add_post("/webhook/payment", payment_webhook_handler)
    return app
