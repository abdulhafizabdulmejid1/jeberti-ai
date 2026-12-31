"""
JEBERTI AI — Part 7 Fun Mini-Games, Weekly Game Leaderboard & Safe Style Adaptation Schema
STRICT PRIVACY: Never stores PII, Fayda IDs, parent details, gossip, allegations, or behavior rankings!
"""

from __future__ import annotations

import sqlite3

PART7_SCHEMA_SQL = """
-- 1. Safe per-user communication-style profile (auto-adapted from chat style ONLY — ZERO gossip/PII!)
CREATE TABLE IF NOT EXISTS user_chat_profiles (
    user_id INTEGER PRIMARY KEY,
    preferred_lang TEXT NOT NULL DEFAULT 'amharic', -- 'amharic'|'english'|'mixed'|'translit'
    humor_score INTEGER NOT NULL DEFAULT 0,
    serious_score INTEGER NOT NULL DEFAULT 0,
    teasing_allowed INTEGER NOT NULL DEFAULT 1,
    avg_msg_len INTEGER NOT NULL DEFAULT 20,
    favorite_game TEXT DEFAULT '',
    last_mood TEXT NOT NULL DEFAULT 'neutral',      -- 'happy'|'tired'|'stressed'|'playful'|'neutral'
    last_joke_idx INTEGER NOT NULL DEFAULT -1,
    msg_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

-- 2. Weekly positive-only game/quiz leaderboard (NEVER ranks behavior or school grades!)
CREATE TABLE IF NOT EXISTS game_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    week_key TEXT NOT NULL,                         -- e.g. '2026-W52'
    user_id INTEGER NOT NULL,
    display_name TEXT NOT NULL,
    game_type TEXT NOT NULL,                        -- 'riddle'|'bizmath'|'emoji'|'english'|'pitch'
    points INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gs_week_user ON game_scores(week_key, user_id);

-- 3. Active mini-game sessions (persists cleanly across bot restarts!)
CREATE TABLE IF NOT EXISTS active_games (
    scope_key TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    game_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    started_at TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);

-- 4. Admin-managed playful Ethiopian school-friend banter words
--    (Used ONLY during playful teasing; stops immediately on 'አትሳደብ' / 'አጻደብ'.)
CREATE TABLE IF NOT EXISTS playful_banter_words (
    word TEXT PRIMARY KEY,
    added_by INTEGER,
    created_at TEXT NOT NULL
);
"""

DEFAULT_BANTER_WORDS = (
    # Core user-provided playful Ethiopian school-friend banter
    "ቆዳ",
    "በቀሉ",
    "አበበች",
    "እበቶ",
    "ከብቶ",
    "ጥናዣም",
    "ዱቄቱ",
    "ጀዝባ",
    # Funny school-friend slang & nicknames (group banter only!)
    "ፋራ",
    "ሚሊሻው",
    "የሚሊሻ ልጅ",
    "አንተ የልጅ ቡዳ",
    "አንተ የአንጥፎ ለማኝ ልጅ",
    "አንጧይ ጡባይ ልጅ",
    "የለቅሶ ቤት ጥሩምባ ነፊ ልጅ",
    "የቆሎ በወጥ በልቶ አዳሪ ልጅ",
    "የገንፎ በሻይ በልቶ አዳሪ ልጅ",
    "ነጃሳ",
    "የዘንጋዳ ሻጭ ልጅ",
    "የጌሾ ወቃጭ ልጅ",
    "ከረፈፍ",
    "የቆዳ ቸርቻሪ ልጅ",
    "የእበት አዟዝሪ ልጅ",
    "ያንተ አይነቱን ማሳፈስ ነበር አፈሳ ፊት",
    "ቺለሩ",
    "ካፒቴን",
    "ቦስ",
    "ጂኒየሱ",
    "ኮሜዲያን",
    "ድራማዊ",
    "ተጫዋች",
    "አጫዋች",
    "ዘለለ",
    "ተኛሁ ባይ",
    "አንቀላፋ",
    "ሰነፍ ጀግና",
    "ቻርጁ ያለቀ",
    "ፍርፋሪ",
    "ዝምተኛው ሬዲዮ",
    "ኪሱ ባዶ",
    "የ2 ብር ጀግና",
    "ቆጣቢው",
    "ብር ያልያዘ",
    "ቦርጭ ሃሳብ",
    "የሰፈር ጀግና",
    "ፕሮፌሰሩ",
    "ዶክተሩ",
    "ሊቀመንበሩ",
    "ሚኒስትሩ",
    "ዋናው ሽማግሌ",
    "አዛዥ",
    "ሹፌሩ",
    "ፖለቲከኛው",
    "ፈላስፋው",
    "መምህር አልባ",
    "ደንበኛው",
    "ባለ ዋይፋይ",
    "ቲክቶከሩ",
    "ስቲከር አምራች",
    "የምሳ ተወካይ",
    "ባለ ቀልድ",
)


def init_part7_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(PART7_SCHEMA_SQL)
    conn.execute(
        "DELETE FROM playful_banter_words WHERE word = ? AND added_by IS NULL",
        ("አንተ የአንጥፎ አንጣፊ ልጅ",),
    )
    for w in DEFAULT_BANTER_WORDS:
        conn.execute(
            "INSERT OR IGNORE INTO playful_banter_words(word, added_by, created_at) VALUES (?, NULL, datetime('now'))",
            (w,),
        )
    conn.execute(
        """
        INSERT OR IGNORE INTO schema_migrations(version, name, applied_at)
        VALUES (7, 'part7_games_leaderboard_and_safe_style_profiles', datetime('now'))
        """
    )
    conn.commit()
