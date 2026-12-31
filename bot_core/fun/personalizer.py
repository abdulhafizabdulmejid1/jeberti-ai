"""
JEBERTI AI — Safe Per-User Style Adaptation, Mood Matching & Smart Quiet Mode

Strict safety guarantees:
- Adapts ONLY to harmless communication style: language preference, humor vs serious balance,
  short vs detailed reply energy, current mood, favorite game, and teasing opt-out.
- NEVER stores gossip, unverified allegations, behavior rankings, grades, family info,
  Fayda IDs, phone numbers, or private payment details.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from bot_core.ai.language import detect_language
from bot_core.database.db import Database

_TIRED_MOOD_RE = re.compile(
    r"(ደብሮኛል|ደክሞኛል|ሰልችቶኛል|አልቻልኩም|እንቅልፍ|tired|bored|exhausted|sleepy)",
    re.IGNORECASE,
)
_STRESSED_MOOD_RE = re.compile(
    r"(ጭንቀት|ፈተና\s*ከበደኝ|ከባድ\s*ነው|አዝኛለሁ|ከፍቶኛል|stressed|anxious|sad|worried)",
    re.IGNORECASE,
)
_HAPPY_MOOD_RE = re.compile(
    r"(ተሳክቶልኛል|አሸነፍኩ|ደስ\s*ብሎኛል|በጣም\s*አሪፍ|got\s+it|passed|won|happy|excited|awesome|🎉|🥳|🔥)",
    re.IGNORECASE,
)
_HUMOR_RE = re.compile(r"(😂|🤣|😆|😜|haha|lol|lmao|ቀልድ|jk)", re.IGNORECASE)
_SERIOUS_RE = re.compile(
    r"(እባክዎ|በትክክል|ፈተና|ክፍያ|ብር|ስንት|ውሳኔ|ችግር|ቅሬታ|explain|help\s+me\s+study|important)",
    re.IGNORECASE,
)
_TEASE_STOP_RE = re.compile(r"(አትሳደብ|አትስደብ|stop\s+teasing|don'?t\s+insult)", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def detect_mood(text: str) -> str:
    t = text or ""
    if _STRESSED_MOOD_RE.search(t):
        return "stressed"
    if _TIRED_MOOD_RE.search(t):
        return "tired"
    if _HAPPY_MOOD_RE.search(t):
        return "happy"
    if _HUMOR_RE.search(t):
        return "playful"
    return "neutral"


def get_user_style_profile(db: Database, user_id: int | None) -> Optional[Dict[str, Any]]:
    if not user_id:
        return None
    with db._lock:
        row = db._conn.execute(
            "SELECT * FROM user_chat_profiles WHERE user_id = ?", (int(user_id),)
        ).fetchone()
        return dict(row) if row else None


def update_user_style_profile(
    db: Database,
    user_id: int | None,
    text: str,
    favorite_game: str = "",
) -> None:
    """Safely update user's communication-style profile (zero raw text, zero PII, zero gossip!)."""
    if not user_id or not text:
        return
    lang = detect_language(text)
    mood = detect_mood(text)
    is_humor = 1 if _HUMOR_RE.search(text) else 0
    is_serious = 1 if _SERIOUS_RE.search(text) else 0
    stop_tease = bool(_TEASE_STOP_RE.search(text))
    msg_len = min(len(text.strip()), 240)
    now = _now_iso()

    try:
        with db._lock:
            cur = db._conn.execute(
                "SELECT * FROM user_chat_profiles WHERE user_id = ?", (int(user_id),)
            ).fetchone()
            if not cur:
                db._conn.execute(
                    """
                    INSERT INTO user_chat_profiles(
                        user_id, preferred_lang, humor_score, serious_score, teasing_allowed,
                        avg_msg_len, favorite_game, last_mood, last_joke_idx, msg_count, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, -1, 1, ?)
                    """,
                    (
                        int(user_id), lang, is_humor, is_serious,
                        0 if stop_tease else 1, msg_len, favorite_game[:20], mood, now,
                    ),
                )
            else:
                cnt = int(cur["msg_count"] or 0) + 1
                new_avg = int((int(cur["avg_msg_len"] or 20) * (cnt - 1) + msg_len) / cnt)
                new_tease = 0 if stop_tease else int(cur["teasing_allowed"])
                # Smoothly adapt preferred language only for clear non-mixed chats
                new_lang = lang if (lang in {"amharic", "english"} or cnt <= 3) else str(cur["preferred_lang"])
                new_fav = favorite_game[:20] if favorite_game else str(cur["favorite_game"] or "")
                db._conn.execute(
                    """
                    UPDATE user_chat_profiles
                    SET preferred_lang=?, humor_score=humor_score+?, serious_score=serious_score+?,
                        teasing_allowed=?, avg_msg_len=?, favorite_game=?, last_mood=?,
                        msg_count=?, updated_at=?
                    WHERE user_id=?
                    """,
                    (new_lang, is_humor, is_serious, new_tease, new_avg, new_fav, mood, cnt, now, int(user_id)),
                )
            db._conn.commit()
    except Exception:
        pass


def build_personalization_hint(db: Database, user_id: int | None, current_text: str = "") -> str:
    """Return a compact, safe 1-line style adaptation cue for Gemini."""
    prof = get_user_style_profile(db, user_id)
    mood = detect_mood(current_text) if current_text else (prof["last_mood"] if prof else "neutral")
    hints = []
    if prof:
        if int(prof.get("teasing_allowed", 1)) == 0:
            hints.append("NO teasing (user prefers calm, warm respect)")
        elif int(prof.get("humor_score", 0)) > int(prof.get("serious_score", 0)) + 1:
            hints.append("user loves playful banter & humor")
        elif int(prof.get("serious_score", 0)) > int(prof.get("humor_score", 0)) + 2:
            hints.append("user prefers clear, direct answers")
        if int(prof.get("avg_msg_len", 20)) <= 25:
            hints.append("keep reply extra short")
        fav = prof.get("favorite_game") or ""
        if fav:
            hints.append(f"enjoys {fav} game")

    if mood == "tired":
        hints.append("user sounds tired/bored — cheer them up lightly like a good friend")
    elif mood == "stressed":
        hints.append("user sounds stressed/sad — be supportive and encouraging, NO roasting")
    elif mood == "happy":
        hints.append("user is celebrating a win — celebrate enthusiastically ('ጎበዝ!')")
    return "USER_STYLE_ADAPTATION: " + "; ".join(hints) if hints else ""


def should_jump_in_smart_quiet(
    db: Database,
    text: str,
    is_group: bool,
    is_addressed: bool,
    group_reply_mode: str,
) -> bool:
    """
    Smart Quiet Mode:
    - Always replies when directly addressed (@mention, reply-to-bot, called by name, or DM).
    - Respects admin `/quiet on` toggle in group chats (ignores random chatter when quiet!).
    - In normal group mode, skips tiny noise like 'እ', 'ok', 'k', '👍' or ongoing serious side-talk.
    """
    if not is_group or is_addressed:
        return True
    if db.get_bool_state("smart_quiet_enabled", default=False):
        return False
    if group_reply_mode != "all":
        return True
    t = (text or "").strip().lower()
    if t in {"እ", "እሺ", "ok", "k", "kk", "hm", "hmm", "awo", "አዎ", "አይ"}:
        return False
    return True
