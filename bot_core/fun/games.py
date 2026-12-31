"""
JEBERTI AI — Quick Mini-Games, Interactive Challenges, Fresh Jokes & Weekly Game Leaderboard

Includes:
  1. Amharic Riddles (እንቆቅልሽ) with hints & playful roasts on wrong guesses
  2. Fast Math / Business Profit Challenge (dynamic ETB calculations!)
  3. Word Scramble / Emoji Guess (Ethiopian cities, subjects, foods)
  4. Weekly Game/Quiz Leaderboard (positive game points ONLY — NEVER behavior or grades!)
  5. 60-Second English Speaking Battle (casual English flow + 1 cool phrase taught)
  6. "Would You Rather" (የቱን ትመርጣለህ?) school-safe debates
  7. Mock Millionaire / Business Pitch (playful tough investor Q&A)
  8. Fresh Running Jokes (never repeats the same joke twice in a row for a user!)
"""

from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bot_core.database.db import Database

# -------------------- 1. Classic Amharic Riddles --------------------
RIDDLES: List[Dict[str, Any]] = [
    {"q": "እግር የለውም ግን ይሮጣል፤ ምላስ የለውም ግን ይጮሃል። ምንድን ነው?", "hint": "ውሃ ያለበት ነገር ነው 🌊", "answers": ["ወንዝ", "ውሃ", "river", "wenz", "ጎርፍ"]},
    {"q": "ጥርስ የለውም ግን ይነክሳል፤ የትም ቦታ ሄዶ ሳያስፈቅድ ይገባል። ምንድን ነው?", "hint": "ማለዳ ላይ በጣም ይሰማል 🥶", "answers": ["ብርድ", "cold", "bird", "ቅዝቃዜ"]},
    {"q": "ሲተኛ ይቆማል፤ ሲቆም ይተኛል። ምንድን ነው?", "hint": "በእግርህ ላይ የምታደርገው ነው 👟", "answers": ["ጫማ", "shoe", "chama"]},
    {"q": "ቀን ይተኛል፣ ማታ ይነቃል፤ ጨለማን ያበራል። ምንድን ነው?", "hint": "በሰማይ ላይ ያለ ነገር 🌙", "answers": ["ጨረቃ", "moon", "chereka", "ኮከብ"]},
    {"q": "አፍ አለው ግን አይናገርም፤ ልብስ አለው ግን አይለብስም፤ ብዙ ገጽ አለው ግን ሰው አይደለም።", "hint": "ትምህርት ቤት ቦርሳህ ውስጥ አለ 📚", "answers": ["መጽሐፍ", "መጽሀፍ", "ደብተር", "book", "metsehaf"]},
    {"q": "ሲገዛ ጥቁር ነው፣ ሲነድ ቀይ ነው፣ ሲጠፋ ነጭ ነው። ምንድን ነው?", "hint": "ቡና ሲፈላ እንጠቀመዋለን 🔥", "answers": ["ከሰል", "charcoal", "kesel"]},
    {"q": "አንድ ቤት ውስጥ 32 ነጭ ወታደሮች አሉ፤ በመካከላቸው ቀይ አለቃ አለ። ምንድን ነው?", "hint": "ስትስቅ ይታያሉ 😁", "answers": ["ጥርስ", "ጥርስና ምላስ", "ምላስ", "teeth", "tirs", "አፍ"]},
    {"q": "ሁልጊዜ ይመጣል ግን መቼም ዛሬ አይደርስም። ምንድን ነው?", "hint": "ስለ ጊዜ አስብ ⏰", "answers": ["ነገ", "tomorrow", "nege"]},
    {"q": "ብዙ ዓይን አለው ግን ማየት አይችልም። ምንድን ነው?", "hint": "ምግብ ውስጥ የምንጠቀመው 🥔", "answers": ["ድንች", "potato", "dinich"]},
    {"q": "ሲያጥቡት ይጠፋል፣ ሳያጥቡት ይበዛል። ምንድን ነው?", "hint": "እጅህ ላይ ሊኖር ይችላል", "answers": ["ቆሻሻ", "እድፍ", "dirt", "koshesha"]},
]

# -------------------- 2. Emoji / Word Scramble --------------------
EMOJI_PUZZLES: List[Dict[str, Any]] = [
    {"prompt": "☕🔥🌿 — ይህ ምንድን ነው?", "hint": "በኢትዮጵያ የእንግዳ መቀበያ!", "answers": ["ቡና", "coffee", "buna"]},
    {"prompt": "🚌🐟🌊 — የትኛዋ የኢትዮጵያ ከተማ ነች?", "hint": "የ8ኛ ክፍል ጉዞ መዳረሻ!", "answers": ["ሃዋሳ", "ሀዋሳ", "hawassa", "hawasa"]},
    {"prompt": "📐➕✏️ — የትኛው ትምህርት ነው?", "hint": "ቁጥርና ስሌት", "answers": ["ሂሳብ", "ማቲማቲክስ", "math", "mathematics", "hisab"]},
    {"prompt": "🧪⚛️🔬 — የትኛው ትምህርት ነው?", "hint": "ታገሰ (A) የሚያስተምረው!", "answers": ["ሳይንስ", "ጀነራል ሳይንስ", "science", "general science"]},
    {"prompt": "💻⌨️🌐 — የትኛው ትምህርት ነው?", "hint": "ታገሰ (B) የሚያስተምረው!", "answers": ["ict", "computer", "ኮምፒዩተር", "ኮምፒተር", "አይሲቲ"]},
    {"prompt": "🫓🌶️🍲 — ምን ምግብ ነው?", "hint": "የኢትዮጵያ ዋና ምግብ!", "answers": ["እንጀራ", "ዶሮ ወጥ", "injera", "enjera", "ወጥ"]},
    {"prompt": "⚽🏃‍♂️🏆 — ምን ስፖርት ነው?", "hint": "በሜዳ ላይ 11 ለ 11!", "answers": ["እግር ኳስ", "football", "soccer", "kwas"]},
    {"prompt": "Scramble: **WAHASSA** — አስተካክለህ ጻፈው!", "hint": "የደቡብ ሀይቅ ከተማ", "answers": ["ሃዋሳ", "ሀዋሳ", "hawassa", "hawasa"]},
    {"prompt": "Scramble: **MINISTRI** — በትክክለኛ አማርኛ ምን ይባላል?", "hint": "የ8ኛ ክፍል ትልቁ ፈተና!", "answers": ["ሚኒስትሪ", "ministry", "ministri"]},
    {"prompt": "Scramble: **BUANGIT** (መኪና!) — የትኛው ውድ መኪና ነው?", "hint": "በB የሚጀምር!", "answers": ["bugatti", "ቡጋቲ", "bugati"]},
]

# -------------------- 3. Would You Rather (የቱን ትመርጣለህ?) --------------------
WYR_QUESTIONS: List[str] = [
    "🤔 የቱን ትመርጣለህ?\n1️⃣ 100,000 ብር አሁኑኑ\n2️⃣ ሚኒስትሪ ላይ 100% 1ኛ መውጣት",
    "🤔 የቱን ትመርጣለህ?\n1️⃣ ሃዋሳ መሄድ ግን ስልክ አለመያዝ\n2️⃣ ቤት መቆየት ግን ፈጣን ዋይፋይ ማግኘት",
    "🤔 የቱን ትመርጣለህ?\n1️⃣ በ1 ቀን እንግሊዝኛን እንደ አሜሪካዊ መናገር\n2️⃣ በ1 ቀን ሁሉንም የሂሳብ ፎርሙላ ማወቅ",
    "🤔 የቱን ትመርጣለህ?\n1️⃣ የራስህን ትንሽ ቢዝነስ ከ10,000 ብር መጀመር\n2️⃣ 20,000 ብር ወርሃዊ ደመወዝ ያለው ስራ",
    "🤔 የቱን ትመርጣለህ?\n1️⃣ በጠዋት 12 ሰዓት መነሳት\n2️⃣ ቀን ሙሉ ያለ ምሳ መቆየት",
    "🤔 የቱን ትመርጣለህ?\n1️⃣ ከእንስሳት ጋር ማውራት\n2️⃣ የጓደኛህን ሃሳብ ማንበብ (ግን ለ5 ደቂቃ ብቻ 😂)",
    "🤔 የቱን ትመርጣለህ?\n1️⃣ የቡጋቲ ባለቤት መሆን ግን ነዳጅ አለመግዛት መቻል\n2️⃣ የራስህ ጠንካራ ሱቅና ባጃጅ መኖር",
    "🤔 የቱን ትመርጣለህ?\n1️⃣ 1 ወር ያለ ቲክቶክ\n2️⃣ 1 ወር ያለ ቡና/ሻይ",
]

# -------------------- 4. Fresh Clean Ethiopian School Jokes --------------------
FRESH_JOKES: List[str] = [
    "ተማሪው ለመምህሩ፡ \"ጌታዬ ስራዬን ውሻ በላብኝ!\" መምህሩ፡ \"ውሻህ እንግሊዝኛ ማንበብ ጀመረ እንዴ? የሰጠሁህ እኮ አማርኛ ነበር!\" 😂",
    "ሂሳብ አስተማሪው፡ \"25 ዳቦ ነበርህ፣ 10 ብትበላ ምን ይቀርሃል?\" ተማሪው፡ \"ሆድ ህመም!\" 😂",
    "\"አንተ ለምንድነው ፈተና ላይ ባዶ ወረቀት የሰጠኸው?\" \"ጌታዬ ዝምታ ወርቅ ነው አልተባለም እንዴ?\" 😂",
    "ጓደኛዬ \"ከነገ ጀምሮ በጠዋት እነሳለሁ\" ብሎ 6 ወር ሆኖታል — ነገ ግን አልደረሰም! 😂",
    "በክፍል ውስጥ ጸጥታ ሲሰፍን ሁለት ነገር ነው፡ ወይ መምህሩ ገብቷል፣ ወይ ፈተና ጀምሯል! 😂",
    "\"ትልቅ ስሆን ቡጋቲ እገዛለሁ\" አለኝ። \"እሺ አሁንስ?\" አልኩት። \"አሁንማ 5 ብር ስጠኝ ቦንቦሊኖ ልግዛ!\" 😂",
    "ፈተና ሲቃረብ ተማሪ ሁሉ የማስታወሻ ባለሙያ ይሆናል — ፈተናው ሲያልቅ ግን ዋይፋይ እንደጠፋ ይረሳዋል! 😂",
    "መምህሩ፡ \"ይሄን ቀላል ጥያቄ ለምን አልሰራህም?\" ተማሪው፡ \"ጌታዬ ቀላል ስለነበር ለጓደኛዬ ተውኩለት!\" 😂",
]

_WRONG_ROASTS_AM = [
    "ኧረ ተው እንጂ! ያማ ትንሽ ራቀ 😂",
    "አይ! በጣም ቅርብ ነበር — ግን ቀላል ስህተት አደረግክ 😅",
    "ኧረ ባክህ፣ እንደገና አስብበት! 😄",
    "ሃሃ አልሆነም! 'ፍንጭ' ብለህ ጠይቀኝ ከፈለግክ 😂",
]


def _week_key() -> str:
    now = datetime.now(timezone.utc)
    iso = now.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pick_fresh_joke(db: Database, user_id: int | None) -> str:
    """Rotate Ethiopian school jokes so the same joke is NEVER repeated twice in a row."""
    last_idx = -1
    if user_id:
        with db._lock:
            row = db._conn.execute(
                "SELECT last_joke_idx FROM user_chat_profiles WHERE user_id = ?", (int(user_id),)
            ).fetchone()
            if row:
                last_idx = int(row["last_joke_idx"])
    choices = [i for i in range(len(FRESH_JOKES)) if i != last_idx]
    idx = random.choice(choices) if choices else 0
    if user_id:
        with db._lock:
            db._conn.execute(
                """
                INSERT INTO user_chat_profiles(user_id, last_joke_idx, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET last_joke_idx=excluded.last_joke_idx, updated_at=excluded.updated_at
                """,
                (int(user_id), idx, _now_iso()),
            )
            db._conn.commit()
    return FRESH_JOKES[idx]


def pick_wyr() -> str:
    return random.choice(WYR_QUESTIONS)


def _save_active_game(db: Database, scope_key: str, user_id: int, game_type: str, payload: Dict[str, Any], ttl_sec: int = 180) -> None:
    with db._lock:
        db._conn.execute(
            """
            INSERT INTO active_games(scope_key, user_id, game_type, payload_json, started_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(scope_key) DO UPDATE SET
                user_id=excluded.user_id, game_type=excluded.game_type,
                payload_json=excluded.payload_json, started_at=excluded.started_at, expires_at=excluded.expires_at
            """,
            (scope_key, int(user_id), game_type, json.dumps(payload, ensure_ascii=False), _now_iso(), int(time.time()) + ttl_sec),
        )
        db._conn.commit()


def get_active_game(db: Database, scope_key: str) -> Optional[Dict[str, Any]]:
    with db._lock:
        row = db._conn.execute("SELECT * FROM active_games WHERE scope_key = ?", (scope_key,)).fetchone()
        if not row:
            return None
        if int(row["expires_at"]) < int(time.time()):
            db._conn.execute("DELETE FROM active_games WHERE scope_key = ?", (scope_key,))
            db._conn.commit()
            return None
        d = dict(row)
        d["payload"] = json.loads(d["payload_json"])
        return d


def clear_active_game(db: Database, scope_key: str) -> None:
    with db._lock:
        db._conn.execute("DELETE FROM active_games WHERE scope_key = ?", (scope_key,))
        db._conn.commit()


def award_game_points(db: Database, user_id: int, display_name: str, game_type: str, points: int) -> None:
    if not user_id or points <= 0:
        return
    clean_name = (display_name or "Player").strip()[:40]
    with db._lock:
        db._conn.execute(
            "INSERT INTO game_scores(week_key, user_id, display_name, game_type, points, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (_week_key(), int(user_id), clean_name, game_type, int(points), _now_iso()),
        )
        db._conn.commit()


# Positive-only funny weekly game title badges (NEVER ranks behavior, grades, or school standing!)
GAME_BADGE_TITLES: Dict[str, str] = {
    "overall": "👑 የጨዋታ ሻምፒዮን",
    "enka": "🎤 የእንካ ሰላምታ ንጉሥ",
    "riddle": "🧩 የእንቆቅልሽ አለቃ",
    "bizmath": "💰 የቢዝነስ ሂሳብ ሚሊየነር",
    "emoji": "🎯 የኢሞጂ ሊቀመንበር",
    "english": "🇬🇧 የእንግሊዝኛ ጀግና",
    "pitch": "💼 የኢንቨስተሮች አለቃ",
    "bluff": "🕵️ የውሸት ፈልጊ ዲቴክቲቭ",
    "story": "📖 የታሪክ ፈጣሪ",
    "chain": "⚡ የቃል ጨዋታ ፈጣን",
}


def get_weekly_badges(db: Database, week_key: Optional[str] = None) -> List[Dict[str, Any]]:
    """Compute positive-only funny weekly title badges purely from `game_scores`."""
    wk = week_key or _week_key()
    awards: List[Dict[str, Any]] = []
    with db._lock:
        top_overall = db._conn.execute(
            """
            SELECT user_id, MAX(display_name) AS name, SUM(points) AS pts
            FROM game_scores WHERE week_key = ?
            GROUP BY user_id ORDER BY pts DESC LIMIT 1
            """,
            (wk,),
        ).fetchone()
        if top_overall:
            awards.append({
                "badge_key": "overall",
                "title": GAME_BADGE_TITLES["overall"],
                "user_id": int(top_overall["user_id"]),
                "name": str(top_overall["name"]),
                "points": int(top_overall["pts"]),
            })

        cat_rows = db._conn.execute(
            """
            SELECT game_type, user_id, MAX(display_name) AS name, SUM(points) AS pts
            FROM game_scores WHERE week_key = ?
            GROUP BY game_type, user_id
            ORDER BY game_type ASC, pts DESC
            """,
            (wk,),
        ).fetchall()

    seen_cats: set[str] = set()
    for r in cat_rows:
        gt = str(r["game_type"] or "").strip()
        if not gt or gt in seen_cats or gt not in GAME_BADGE_TITLES:
            continue
        seen_cats.add(gt)
        awards.append({
            "badge_key": gt,
            "title": GAME_BADGE_TITLES[gt],
            "user_id": int(r["user_id"]),
            "name": str(r["name"]),
            "points": int(r["pts"]),
        })
    return awards


def format_weekly_badges(db: Database, user_id: int | None = None) -> str:
    """Format all weekly funny game badges (or highlight one user's earned titles)."""
    wk = _week_key()
    awards = get_weekly_badges(db, week_key=wk)
    if not awards:
        return (
            f"👑 የዚህ ሳምንት አስቂኝ ማዕረጎች ({wk})\n\n"
            "እስካሁን ማዕረግ የወሰደ የለም! `እንጫወት`፣ `እንካ ሰላምታ` ወይም `እንቆቅልሽ` ብለህ ጀምርና ዘውዱን ውሰድ! 😄"
        )
    if user_id:
        mine = [a for a in awards if a["user_id"] == int(user_id)]
        if mine:
            lines = [f"👑 የአንተ የዚህ ሳምንት ማዕረጎች ({wk}):"]
            for a in mine:
                lines.append(f"• {a['title']} ({a['points']} ነጥብ)")
            lines.append("\nℹ️ ለጨዋታ ነጥቦች ብቻ — ትምህርት ወይም ጸባይ አይደረደርም!")
            return "\n".join(lines)
    lines = [f"👑 የዚህ ሳምንት አስቂኝ ማዕረጎች ({wk}):"]
    for a in awards:
        lines.append(f"• {a['title']} — **{a['name']}** ({a['points']} ነጥብ)")
    lines.append("\nℹ️ ለጨዋታ ነጥቦች ብቻ የተሰጡ ናቸው — ትምህርት ወይም ጸባይ አይደረደርም!")
    return "\n".join(lines)


def format_weekly_leaderboard(db: Database, limit: int = 10) -> str:
    wk = _week_key()
    with db._lock:
        rows = db._conn.execute(
            """
            SELECT user_id, MAX(display_name) AS name, SUM(points) AS pts, COUNT(*) AS wins
            FROM game_scores WHERE week_key = ?
            GROUP BY user_id ORDER BY pts DESC LIMIT ?
            """,
            (wk, limit),
        ).fetchall()
    if not rows:
        return f"🏆 የዚህ ሳምንት የጨዋታ መሪ ሰሌዳ ({wk})\n\nእስካሁን ማንም ነጥብ አላገኘም! 'እንጫወት' ወይም 'እንቆቅልሽ' ብለህ ጀምር! 😄"
    awards = get_weekly_badges(db, week_key=wk)
    badges_by_user: Dict[int, List[str]] = {}
    for a in awards:
        badges_by_user.setdefault(a["user_id"], []).append(a["title"])
    medals = ["🥇", "🥈", "🥉"]
    lines = [f"🏆 የዚህ ሳምንት የጨዋታ መሪ ሰሌዳ ({wk}):"]
    for i, r in enumerate(rows):
        m = medals[i] if i < 3 else f"{i + 1}."
        uid = int(r["user_id"])
        utags = badges_by_user.get(uid, [])
        tag_str = f" — {' | '.join(utags[:2])}" if utags else ""
        lines.append(f"{m} {r['name']} — {r['pts']} ነጥብ ({r['wins']} ጨዋታ){tag_str}")
    lines.append("\n💡 ሁሉንም ማዕረጎች ለማየት `ማዕረጎች` ወይም /badges በል!")
    lines.append("ℹ️ ይህ ለጨዋታና እንቆቅልሽ ብቻ ነው — ትምህርት ወይም ጸባይ አይደረደርም!")
    return "\n".join(lines)


# -------------------- Start Game Helpers --------------------
def start_riddle_game(db: Database, scope_key: str, user_id: int) -> str:
    r = random.choice(RIDDLES)
    _save_active_game(db, scope_key, user_id, "riddle", {**r, "used_hint": False, "tries": 0}, ttl_sec=300)
    return f"🧩 እንቆቅልሽ!\n\n{r['q']}\n\n(ፍንጭ ከፈለግክ 'ፍንጭ' በል፣ ለመተው 'ተወው' በል)"


def start_emoji_game(db: Database, scope_key: str, user_id: int) -> str:
    p = random.choice(EMOJI_PUZZLES)
    _save_active_game(db, scope_key, user_id, "emoji", {**p, "used_hint": False, "tries": 0}, ttl_sec=240)
    return f"🎯 Emoji / Scramble Guess!\n\n{p['prompt']}\n\n(ፍንጭ: 'ፍንጭ' | ለመተው: 'ተወው')"


def start_bizmath_game(db: Database, scope_key: str, user_id: int) -> str:
    item_am, item_en = random.choice([("እስክሪብቶ", "pens"), ("ደብተር", "notebooks"), ("ማንጎ", "mangoes"), ("ቦንቦሊኖ", "donuts"), ("ውሃ", "bottles of water")])
    qty = random.choice([4, 5, 6, 8, 10])
    cost = random.choice([10, 15, 20, 25, 30])
    margin = random.choice([5, 7, 8, 10, 12, 15])
    sell = cost + margin
    ans = qty * margin
    q_txt = (
        f"💰 ፈጣን የቢዝነስ ሂሳብ!\n\n"
        f"{qty} {item_am} ({item_en}) እያንዳንዱን በ {cost} ብር ገዝተህ፣ እያንዳንዱን በ {sell} ብር ብትሸጥ "
        f"ጠቅላላ ትርፍህ ስንት ብር ነው?"
    )
    _save_active_game(db, scope_key, user_id, "bizmath", {"answer": ans, "formula": f"{qty} × ({sell}-{cost}) = {ans}", "tries": 0}, ttl_sec=240)
    return q_txt + "\n\n(ቁጥር ብቻ መልስ!)"


def start_english_battle(db: Database, scope_key: str, user_id: int) -> str:
    prompts = [
        "Tell me about your dream business in 2-3 casual English sentences!",
        "If you had 5,000 ETB today, what would you do with it? Reply in English!",
        "Describe your favorite school moment in 2-3 short English sentences!",
    ]
    pr = random.choice(prompts)
    _save_active_game(db, scope_key, user_id, "english_battle", {"prompt": pr, "rounds": 0}, ttl_sec=60)
    return f"🇬🇧 60-Second English Speaking Battle!\n\n{pr}\n(Go! Reply in English within 60 seconds!)"


def start_pitch_game(db: Database, scope_key: str, user_id: int) -> str:
    _save_active_game(db, scope_key, user_id, "pitch", {"rounds": 0}, ttl_sec=300)
    return (
        "💼 Mock Millionaire / Business Pitch!\n\n"
        "እስኪ የራስህን ትንሽ ቢዝነስ ሃሳብ ንገረኝ (ለምሳሌ፡ ጁስ ቤት፣ የስልክ ጥገና፣ ቲሸርት፣ ስቲከር)! "
        "እኔ እንደ ጠንካራ ኢንቨስተር ትርፍና ወጪህን እጠይቅሃለሁ! 😄"
    )


async def handle_active_game_turn(
    db: Database,
    scope_key: str,
    user_id: int,
    display_name: str,
    text: str,
    llm: Any,
) -> Optional[str]:
    """Process the user's message if an active game exists for this scope. Returns None if no game."""
    game = get_active_game(db, scope_key)
    if not game:
        return None
    t = (text or "").strip()
    low = t.lower()
    gtype = game["game_type"]
    p = game["payload"]

    if low in {"/cancel_game", "ተወው", "skip", "cancel"}:
        clear_active_game(db, scope_key)
        if gtype in {"riddle", "emoji"}:
            return f"እሺ ተውነው 😅 መልሱ **{p['answers'][0]}** ነበር!"
        if gtype == "bizmath":
            return f"እሺ! መልሱ **{p['answer']} ብር** ነበር ({p['formula']})።"
        return "ጨዋታውን አቁመናል — ሌላ ጊዜ እንደገና እንጫወት! 😄"

    # 1. Riddle & Emoji Guess
    if gtype in {"riddle", "emoji"}:
        if low in {"ፍንጭ", "hint"}:
            p["used_hint"] = True
            _save_active_game(db, scope_key, user_id, gtype, p, ttl_sec=240)
            return f"💡 ፍንጭ: {p['hint']}"
        matched = any(a.lower() in low or low in a.lower() for a in p["answers"] if len(low) >= 2)
        if matched:
            pts = 5 if p.get("used_hint") else 10
            clear_active_game(db, scope_key)
            award_game_points(db, user_id, display_name, gtype, pts)
            return f"🎉 ጎበዝ!! ትክክል ነህ — መልሱ **{p['answers'][0]}** ነው! +{pts} ነጥብ! 🏆"
        p["tries"] = int(p.get("tries", 0)) + 1
        if p["tries"] >= 3:
            clear_active_game(db, scope_key)
            return f"😂 3 ሙከራ አለቀ! መልሱ **{p['answers'][0]}** ነበር — በሚቀጥለው ታገኘዋለህ!"
        _save_active_game(db, scope_key, user_id, gtype, p, ttl_sec=240)
        return f"{random.choice(_WRONG_ROASTS_AM)} (ሙከራ {p['tries']}/3)"

    # 2. Business Math Profit Challenge
    if gtype == "bizmath":
        m = re.search(r"-?\d+", t.replace(",", ""))
        if not m:
            return "ቁጥር ብቻ ጻፍልኝ ብሮ 😄 (ለምሳሌ: 35)"
        guess = int(m.group(0))
        if guess == int(p["answer"]):
            clear_active_game(db, scope_key)
            award_game_points(db, user_id, display_name, "bizmath", 15)
            return f"🔥 ጎበዝ ነጋዴ!! ትክክል — **{p['answer']} ብር** ትርፍ ({p['formula']})! +15 ነጥብ! 💰"
        p["tries"] = int(p.get("tries", 0)) + 1
        if p["tries"] >= 2:
            clear_active_game(db, scope_key)
            return f"😂 ሱቁ ሊከስር ነበር! ትክክለኛው ትርፍ **{p['answer']} ብር** ነው ({p['formula']})።"
        _save_active_game(db, scope_key, user_id, "bizmath", p, ttl_sec=180)
        return "ኧረ ካልኩሌተርህ ተኛ እንዴ? 😂 ትንሽ ደግመህ አስላው!"

    # 3. 60-Second English Speaking Battle
    if gtype == "english_battle":
        clear_active_game(db, scope_key)
        pts = 10 if len(t.split()) >= 5 else 5
        award_game_points(db, user_id, display_name, "english", pts)
        try:
            eval_prompt = (
                f"The student is playing a fun 60-second English speaking battle.\n"
                f"Prompt: {p['prompt']}\nStudent reply: {t}\n\n"
                "Playfully score their flow out of 10 (e.g. '8/10 — Not bad, you survived! 😄'), "
                "give 1 quick encouraging comment, and teach 1 cool natural English phrase related to what they said. "
                "Keep it SHORT (2-3 lines max, friendly!)."
            )
            res = await llm.generate("You are JEBERTI AI, a fun, encouraging friend.", eval_prompt, temperature=0.6)
            return f"{res.strip()}\n\n🏆 +{pts} game pts!"
        except Exception:
            return f"Not bad, you survived! 😂 Strong effort — keep practicing daily! (+{pts} game pts!)"

    # 4. Mock Millionaire / Business Pitch
    if gtype == "pitch":
        rounds = int(p.get("rounds", 0)) + 1
        if rounds >= 2:
            clear_active_game(db, scope_key)
            award_game_points(db, user_id, display_name, "pitch", 15)
            verdict_prompt = (
                f"Student's final business pitch answer: {t}\n"
                "Play a fun, sharp Ethiopian investor giving a brief verdict (Deal / Almost / Needs better numbers) in Amharic, "
                "with 1 practical tip. Keep it SHORT (2 sentences max)."
            )
            try:
                res = await llm.generate("You are JEBERTI AI, a witty, practical young investor friend.", verdict_prompt, temperature=0.6)
                return f"{res.strip()}\n\n💼 +15 ነጥብ!"
            except Exception:
                return "💼 ሀሳብህ አሪፍ ነው! በትንሹ ጀምረህ ትርፍህን በደንብ ከቆጠርክ ታድጋለህ! +15 ነጥብ!"
        p["rounds"] = rounds
        _save_active_game(db, scope_key, user_id, "pitch", p, ttl_sec=240)
        q_prompt = (
            f"Student pitched this business idea: {t}\n"
            "Play a witty, tough-but-friendly Ethiopian investor friend! React briefly in natural Amharic "
            "and ask ONE sharp real-world question (startup cost, profit per sale, or first customers). MAX 2 short sentences."
        )
        try:
            return (await llm.generate("You are JEBERTI AI, a witty young investor friend.", q_prompt, temperature=0.6)).strip()
        except Exception:
            return "ሀሳቡ አሪፍ ነው 😄 ግን ለመጀመር ስንት ብር ያስፈልግሃል? ከአንድ ሽያጭ ስንት ታተርፋለህ?"

    return None
