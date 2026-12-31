from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Awaitable, Callable, Optional
from zoneinfo import ZoneInfo

from bot_core.config.settings import Settings
from bot_core.database.db import Database

logger = logging.getLogger(__name__)

EAT_TZ = ZoneInfo("Africa/Addis_Ababa")

# 4:00 Ethiopian night time = 22:00 Africa/Addis_Ababa
GOODNIGHT_MESSAGES = [
    "🌙 ደህና እደሩ ሰዎች 😂",
    "🌙 ደህና እደሩ ሰዎች 😂\nነገም ከሳቅ ጋር እንገናኝ!",
    "🌙 በቃ የዛሬውን ሳቅና ወሬ እንዝጋ — ደህና እደሩ ጀማ!",
    "🌙 ሃዋሳን በህልም እንየው እንጂ ዛሬ እንተኛ 😂 ደህና እደሩ!",
]

GOODMORNING_MESSAGES = [
    "☀️ ደህና አደራችሁ ጀማ! ዛሬስ ማን ነው ቀድሞ የተነሳው? 😂",
    "☀️ እንደምን አደራችሁ! ዛሬም በሳቅ፣ በጉልበት እና በአዲስ ሃሳብ እንጀምር! 🔥",
    "☀️ ደህና አደራችሁ ሰዎች! ሁሁይ — ዛሬ ጥሩ ቀን ይሁንልን፣ አልሀምዱሊላህ! 😄",
    "☀️ እንደምን አደራችሁ ጀማ! '5 ደቂቃ ልተኛ' ብላችሁ 2 ሰዓት ያለፈባችሁ ሁሉ ንቁ! 😂",
    "☀️ ደህና አደራችሁ! ዛሬ በደንብ እንስራ፣ በደንብ እንሳቅ — ወደፊት ብቻ! 😎",
    "☀️ እንደምን አደራችሁ ሰዎች! ቡና ወይስ ሻይ? ዛሬ ሞዳችሁ እንዴት ነው? ☕😄",
    "☀️ ደህና አደራችሁ ጀማ! ማን ነው ዛሬ እንካ ሰላምታ ወይም እንቆቅልሽ የሚጀምረው? 🎤",
    "☀️ እንደምን አደራችሁ! ዛሬ ከትናንት የተሻለ ቀን እናድርገው — ኢንሻአላህ! 💪",
    # 20% occasional light `ኑሮ` humor (2 of 10 messages)
    "☀️ ደህና አደራችሁ ጀማ! ሁሁይ — ከእንቅልፌ ስነቃ የዳቦና የዘይት ዋጋ ትዝ ብሎኝ ዳግም ልተኛ አሰብኩ! 😂",
    "☀️ እንደምን አደራችሁ! ጠዋት ላይ መብራቱ ጠፍቶ ስልኬ 2% ላይ ሆኖ አላርም ሳይጮህ ተነሳሁ — ኑሮ ግን ለምን እንደዚህ ይቀልዳል! 😅",
]

_MORNING_NURO_ANGLES = [
    "bread, injera, shiro & oil prices (ኑሮ ውድነት)",
    "bajaj/taxi fare jumping up",
    "electricity cutting out right when charging phones at 2%",
    "mobile data vanishing in 2 minutes & slow Wi-Fi",
    "waking up early after hitting snooze 5 times",
    "sugar, tea & coffee prices",
    "wallet going dry before the week even starts",
    "mud or dust ruining clean shoes 2 minutes after leaving home",
]

SendFn = Callable[[str], Awaitable[Optional[int]]]


class DailyGreetingScheduler:
    """
    Sends one daily good-morning and one daily good-night message in Africa/Addis_Ababa time.
    - Persists last sent date in SQLite so restarts NEVER send duplicates.
    - Rotates message variations so it doesn't repeat the same line every day.
    - Skips sending when bot_enabled=false or greetings_enabled=false.
    """

    def __init__(self, settings: Settings, db: Database, send_group_fn: SendFn, llm: Optional[Any] = None) -> None:
        self.settings = settings
        self.db = db
        self.send_group_fn = send_group_fn
        self.llm = llm

    async def _build_morning_nuro_message(self) -> str:
        """
        Generate a fresh morning greeting via Gemini (falling back to GOODMORNING_MESSAGES).
        Only 1 in 5 mornings (20%) includes a light `ኑሮ` complaint — 80% are cheerful,
        funny, everyday friend greetings with NO complaining about `ኑሮ`.
        """
        day_key = "greeting_morning_day_counter"
        try:
            day_idx = int(self.db.get_state(day_key, "0") or "0")
        except ValueError:
            day_idx = 0
        next_day_idx = day_idx + 1
        self.db.set_state(day_key, str(next_day_idx))
        include_nuro = (next_day_idx % 5 == 0)

        if self.llm is not None:
            if include_nuro:
                idx_key = "greeting_nuro_angle_idx"
                try:
                    a_idx = int(self.db.get_state(idx_key, "0") or "0")
                except ValueError:
                    a_idx = 0
                angle = _MORNING_NURO_ANGLES[a_idx % len(_MORNING_NURO_ANGLES)]
                self.db.set_state(idx_key, str((a_idx + 1) % len(_MORNING_NURO_ANGLES)))
                sys_prompt = (
                    "You are JEBERTI AI, the funny Ethiopian school-group friend. "
                    "Write ONE short, hilarious morning greeting in everyday spoken Ethiopian Amharic "
                    "starting with `☀️` and joking dramatically about `ኑሮ`. "
                    "NEVER mention Hawassa/ሚኒስትሪ/ፈተና, NEVER use እግዚአብሄርን (use ወላሂ if needed), "
                    "NO depressing/hopeless tone, NO invented exact prices, 1–2 short sentences max."
                )
                user_prompt = (
                    f"Write today's funny morning greeting with a dramatic playful Ethiopian complaint about `ኑሮ` "
                    f"(angle: {angle}). You can drop `ሁሁይ!` naturally if it fits!"
                )
            else:
                sys_prompt = (
                    "You are JEBERTI AI, the funny, energetic Ethiopian school-group friend. "
                    "Write ONE short, cheerful, funny morning greeting in everyday spoken Ethiopian Amharic "
                    "starting with `☀️`. Do NOT complain about `ኑሮ`, prices, poverty, power cuts, or Wi-Fi today! "
                    "NEVER mention Hawassa/ሚኒስትሪ/ፈተና, NEVER use እግዚአብሄርን (use ወላሂ/አልሀምዱሊላህ/ኢንሻአላህ naturally), "
                    "1–2 short sentences max."
                )
                user_prompt = (
                    "Write a fresh, upbeat, funny Ethiopian morning greeting (e.g. joking about waking up, coffee/tea, "
                    "energy, chasing big goals, or inviting a fun game/chat). NO complaining about `ኑሮ`!"
                )
            try:
                out = (await self.llm.generate(sys_prompt, user_prompt, temperature=0.82)).strip()
                out = out.replace("እግዚአብሄርን", "ወላሂ").replace("እግዚአብሔርን", "ወላሂ").replace("ኧረ ጨዌ", "አረ ጨዌ")
                if out and len(out) >= 12:
                    return out if out.startswith("☀️") else f"☀️ {out}"
            except Exception as exc:
                logger.debug("Morning Gemini generation failed (%s); using rotating bank.", exc)
        return self._pick_message("goodmorning", GOODMORNING_MESSAGES)

    def is_enabled(self) -> bool:
        return self.db.get_bool_state("greetings_enabled", default=self.settings.greetings_enabled)

    def pause(self) -> None:
        self.db.set_state("greetings_enabled", "false")

    def resume(self) -> None:
        self.db.set_state("greetings_enabled", "true")

    def _pick_message(self, kind: str, pool: list[str]) -> str:
        idx_key = f"greeting_idx_{kind}"
        try:
            idx = int(self.db.get_state(idx_key, "0") or "0")
        except ValueError:
            idx = 0
        msg = pool[idx % len(pool)]
        self.db.set_state(idx_key, str((idx + 1) % len(pool)))
        return msg

    async def check_and_send(self, now: Optional[datetime] = None) -> Optional[str]:
        if not self.db.get_bool_state("bot_enabled", default=True):
            return None
        if not self.is_enabled():
            return None

        current = now.astimezone(EAT_TZ) if now else datetime.now(EAT_TZ)
        today = current.strftime("%Y-%m-%d")

        # Good night check
        if (
            current.hour == self.settings.goodnight_hour_eat
            and current.minute >= self.settings.goodnight_minute
            and current.minute < self.settings.goodnight_minute + 15
        ):
            if self.db.get_state("last_goodnight_date") != today:
                msg = self._pick_message("goodnight", GOODNIGHT_MESSAGES)
                await self.send_group_fn(msg)
                self.db.set_state("last_goodnight_date", today)
                logger.info("Sent daily good-night greeting for %s", today)
                return "goodnight"

        # Good morning check
        if (
            current.hour == self.settings.goodmorning_hour_eat
            and current.minute >= self.settings.goodmorning_minute
            and current.minute < self.settings.goodmorning_minute + 15
        ):
            if self.db.get_state("last_goodmorning_date") != today:
                msg = await self._build_morning_nuro_message()
                await self.send_group_fn(msg)
                self.db.set_state("last_goodmorning_date", today)
                logger.info("Sent daily good-morning greeting for %s", today)
                return "goodmorning"

        return None

    async def run_forever(self) -> None:
        while True:
            try:
                await self.check_and_send()
            except Exception as exc:
                logger.warning("Daily greeting scheduler error: %s", exc)
            await asyncio.sleep(30)
