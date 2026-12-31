from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Set

from dotenv import load_dotenv


def _parse_bool(val: str | None, default: bool = False) -> bool:
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int_set(val: str | None) -> Set[int]:
    result: Set[int] = set()
    if not val:
        return result
    for part in val.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            result.add(int(part))
        except ValueError:
            continue
    return result


def _parse_list(val: str | None, default: List[str]) -> List[str]:
    if not val or not val.strip():
        return list(default)
    return [x.strip() for x in val.split(",") if x.strip()]


@dataclass
class Settings:
    # Telegram
    telegram_bot_token: str = ""
    telegram_bot_username: str = "aljeberti8bot"
    telegram_group_chat_id: str = "@aljeberti8"
    admin_user_ids: Set[int] = field(default_factory=set)
    owner_user_id: int | None = None

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_models: List[str] = field(
        default_factory=lambda: ["gemini-3.8-flash"]
    )
    gemini_timeout_seconds: int = 25

    # Google Sheets
    google_sheet_id: str = "1ZkHyATVOShWuoLXkwKyAmrib1-Q6AoIn1e2890IUwC0"
    google_service_account_file: str = ""
    google_service_account_json: str = ""
    sheets_sync_interval_seconds: int = 120
    auto_announce_payments: bool = True

    # Webhook server
    enable_web_server: bool = True
    web_host: str = "0.0.0.0"
    web_port: int = 8080
    webhook_secret: str = ""

    # Storage
    db_path: Path = Path("data/aljeberti.db")

    # Bot behavior
    group_cooldown_seconds: float = 1.5
    user_cooldown_seconds: float = 1.5
    group_reply_mode: str = "all"  # 'all' (every text goes to Gemini) | 'smart' | 'mention'
    max_context_messages: int = 8
    log_level: str = "INFO"

    # Daily scheduled greetings (Africa/Addis_Ababa time)
    greetings_enabled: bool = True
    goodnight_hour_eat: int = 22   # 4:00 Ethiopian night time
    goodnight_minute: int = 0
    goodmorning_hour_eat: int = 7  # 1:00 Ethiopian morning time
    goodmorning_minute: int = 0

    def is_admin(self, user_id: int | None) -> bool:
        if user_id is None:
            return False
        if self.owner_user_id is not None and user_id == self.owner_user_id:
            return True
        return user_id in self.admin_user_ids

    def is_owner(self, user_id: int | None) -> bool:
        return user_id is not None and self.owner_user_id is not None and user_id == self.owner_user_id


def load_settings(env_path: str | Path | None = None) -> Settings:
    if env_path:
        load_dotenv(env_path, override=False)
    else:
        load_dotenv(override=False)

    owner_raw = os.getenv("OWNER_USER_ID", "6666443909").strip()
    owner_id = int(owner_raw) if owner_raw.isdigit() else 6666443909

    admin_ids = _parse_int_set(os.getenv("ADMIN_USER_IDS"))
    if owner_id is not None:
        admin_ids.add(owner_id)

    db_path = Path(os.getenv("DB_PATH", "data/aljeberti.db"))
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # SillyDev / PaaS often provides SERVER_PORT or PORT
    port_raw = os.getenv("WEB_PORT") or os.getenv("PORT") or os.getenv("SERVER_PORT") or "8080"
    try:
        web_port = int(port_raw)
    except ValueError:
        web_port = 8080

    group_reply_mode = os.getenv("GROUP_REPLY_MODE", "all").strip().lower()
    if group_reply_mode not in {"smart", "mention", "all"}:
        group_reply_mode = "smart"

    return Settings(
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_bot_username=os.getenv("TELEGRAM_BOT_USERNAME", "aljeberti8bot").strip().lstrip("@"),
        telegram_group_chat_id=os.getenv("TELEGRAM_GROUP_CHAT_ID", "@aljeberti8").strip(),
        admin_user_ids=admin_ids,
        owner_user_id=owner_id,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        gemini_fallback_models=_parse_list(
            os.getenv("GEMINI_FALLBACK_MODELS"),
            ["gemini-3.8-flash"],
        ),
        gemini_timeout_seconds=int(os.getenv("GEMINI_TIMEOUT_SECONDS", "25")),
        google_sheet_id=os.getenv(
            "GOOGLE_SHEET_ID", "1ZkHyATVOShWuoLXkwKyAmrib1-Q6AoIn1e2890IUwC0"
        ).strip(),
        google_service_account_file=os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip(),
        google_service_account_json=os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip(),
        sheets_sync_interval_seconds=int(os.getenv("SHEETS_SYNC_INTERVAL_SECONDS", "120")),
        auto_announce_payments=_parse_bool(os.getenv("AUTO_ANNOUNCE_PAYMENTS"), True),
        enable_web_server=_parse_bool(os.getenv("ENABLE_WEB_SERVER"), True),
        web_host=os.getenv("WEB_HOST", "0.0.0.0").strip(),
        web_port=web_port,
        webhook_secret=os.getenv("WEBHOOK_SECRET", "").strip(),
        db_path=db_path,
        group_cooldown_seconds=float(os.getenv("GROUP_COOLDOWN_SECONDS", "1.5")),
        user_cooldown_seconds=float(os.getenv("USER_COOLDOWN_SECONDS", "1.5")),
        group_reply_mode=group_reply_mode,
        max_context_messages=int(os.getenv("MAX_CONTEXT_MESSAGES", "8")),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
        greetings_enabled=_parse_bool(os.getenv("GREETINGS_ENABLED"), True),
        goodnight_hour_eat=int(os.getenv("GOODNIGHT_HOUR_EAT", "22")),
        goodnight_minute=int(os.getenv("GOODNIGHT_MINUTE", "0")),
        goodmorning_hour_eat=int(os.getenv("GOODMORNING_HOUR_EAT", "7")),
        goodmorning_minute=int(os.getenv("GOODMORNING_MINUTE", "0")),
    )
