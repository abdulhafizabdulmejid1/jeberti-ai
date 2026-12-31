from __future__ import annotations

from typing import Any, Dict, List

from bot_core.config.settings import Settings
from bot_core.database.db import Database
from bot_core.sheets.announcer import PaymentAnnouncer
from bot_core.sheets.client import GoogleSheetsClient


class AdminService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        sheets: GoogleSheetsClient,
        announcer: PaymentAnnouncer,
    ) -> None:
        self.settings = settings
        self.db = db
        self.sheets = sheets
        self.announcer = announcer

    def is_authorized(self, user_id: int | None) -> bool:
        return self.settings.is_admin(user_id)

    def get_status_report(self) -> Dict[str, Any]:
        stats = self.db.get_stats()
        return {
            **stats,
            "bot_enabled": self.db.get_bool_state("bot_enabled", default=True),
            "greetings_enabled": self.db.get_bool_state("greetings_enabled", default=self.settings.greetings_enabled),
            "announcements_paused": self.announcer.is_paused(),
            "sheets_auth_mode": self.sheets.auth_mode,
            "sheets_last_sync": self.db.get_state("sheets_last_sync", "never"),
            "sheets_last_error": self.db.get_state("sheets_last_error", ""),
            "sheets_discrepancies": self.db.get_state("sheets_discrepancies", ""),
            "gemini_model": self.settings.gemini_model,
            "admin_count": len(self.settings.admin_user_ids),
        }

    def list_pending(self, limit: int = 10) -> Dict[str, List[Dict[str, Any]]]:
        return {
            "open_questions": self.db.list_pending_questions(status="open", limit=limit),
            "disputed_facts": self.db.list_facts(statuses=["DISPUTED", "PROPOSED"], limit=limit),
            "failed_notifications": self.db.list_notifications(status="failed", limit=limit),
            "flagged_edits": self.db.list_notifications(status="flagged_edit", limit=limit),
        }

    def approve_fact(self, fact_id: str, admin_id: int, new_info: str | None = None) -> bool:
        fact = self.db.get_fact(fact_id)
        if not fact:
            return False
        self.db.upsert_fact(
            fact_id=fact_id,
            subject=fact["subject"],
            info=new_info if new_info else fact["info"],
            source_type=fact["source_type"],
            source_ref=fact["source_ref"],
            source_date=fact["source_date"],
            provider=fact["provider"],
            approval_status="approved",
            status="CONFIRMED",
            priority=min(int(fact.get("priority", 2)), 2),
            tags=fact.get("tags", ""),
            changed_by=f"admin:{admin_id}",
            reason="Approved via /approve command",
        )
        return True

    def save_broadcast_draft(self, text: str, author_id: int) -> None:
        self.db.set_state("broadcast_draft", {"text": text, "author_id": author_id})

    def get_broadcast_draft(self) -> str | None:
        import json

        raw = self.db.get_state("broadcast_draft")
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return str(data.get("text", "")).strip() or None
        except Exception:
            return None

    def clear_broadcast_draft(self) -> None:
        self.db.set_state("broadcast_draft", "")
