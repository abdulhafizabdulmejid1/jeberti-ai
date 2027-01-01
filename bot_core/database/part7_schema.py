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

EXTRA_LIJ_BANTER = (
    # 1. Food, Tea & Coffee (1–22)
    "አንተ ሻይ በጨው ጠጥቶ አዳሪ የሆንክ ልጅ",
    "አንተ ዳቦ በሙሉ ጎራሽ የሆንክ ልጅ",
    "አንተ ሽሮ ሳይፈላ ቀማሽ የሆንክ ልጅ",
    "አንተ ምሳ ሰዓት ቀድሞ ወረፋ ያዥ የሆንክ ልጅ",
    "አንተ እንጀራ ከቆሎ ጋር ጠቅላሽ የሆንክ ልጅ",
    "አንተ ቡና ሳይቀዳ ስኒ ያዥ የሆንክ ልጅ",
    "አንተ ቆሎ እየቆጠረ በላተኛ የሆንክ ልጅ",
    "አንተ ሳምቡሳ አሽታሽ የሆንክ ልጅ",
    "አንተ የድስት ግርድፍ ጠራጊ የሆንክ ልጅ",
    "አንተ የቦርሳ ውስጥ ብስኩት ደባቂ የሆንክ ልጅ",
    "አንተ ሆዱ እንደ ታንከር ጩኸታም የሆንክ ልጅ",
    "አንተ ሙዝ ልጦ ልጣጭ ያዥ የሆንክ ልጅ",
    "አንተ ባዶ ሻይ አድናቂ የሆንክ ልጅ",
    "አንተ የጎረቤት ወጥ ሽታ ተከታይ የሆንክ ልጅ",
    "አንተ ፍሪጅ ከፋች ዘጊ የሆንክ ልጅ",
    "አንተ ፓስታ በእስክሪብቶ በላተኛ የሆንክ ልጅ",
    "አንተ ውሃ በብድር ጠጪ የሆንክ ልጅ",
    "አንተ ድንች ጠብሶ ራሱን ሼፍ ባይ የሆንክ ልጅ",
    "አንተ የሰርግ ሳህን ጠባቂ የሆንክ ልጅ",
    "አንተ ድፎ ዳቦ አላሚ የሆንክ ልጅ",
    "አንተ ስኳር ሳይገኝ ምላስ ላሽ የሆንክ ልጅ",
    "አንተ የቆሎ ኮንትሮባንድ አጓጓዥ የሆንክ ልጅ",
    # 2. School & Classroom (23–44)
    "አንተ ደብተር ሳይከፍት ፈላስፋ የሆንክ ልጅ",
    "አንተ እስክሪብቶ ተውሶ ከዳተኛ የሆንክ ልጅ",
    "አንተ የስም ብቻ ጸሐፊ የሆንክ ልጅ",
    "አንተ መምህር ሲጠይቅ ጫማ ተመልካች የሆንክ ልጅ",
    "አንተ እረፍት ደወል ጠባቂ የሆንክ ልጅ",
    "አንተ የጎን ወረቀት ሰላይ የሆንክ ልጅ",
    "አንተ የቤት ስራ ድመት በላችብኝ ባይ የሆንክ ልጅ",
    "አንተ ቦርሳው ውስጥ ያለፈው ዓመት ዳቦ አቆያይ የሆንክ ልጅ",
    "አንተ ሰሌዳ ላይ ስዕል ሳይ የሆንክ ልጅ",
    "አንተ ሰልፍ ላይ እንቅልፋም የሆንክ ልጅ",
    'አንተ "ዛሬ አልመጣም" ብሎ ቀድሞ ገቢ የሆንክ ልጅ',
    "አንተ ሒሳብ ሲጀመር ውሃ ጠማኝ ባይ የሆንክ ልጅ",
    "አንተ መጽሐፍ እንደ ትራስ ተጠቃሚ የሆንክ ልጅ",
    "አንተ እስክሪብቶ ቀዳዳ ነፊ የሆንክ ልጅ",
    'አንተ ሳይገባው "ገባኝ ጌታዬ" ባይ የሆንክ ልጅ',
    "አንተ የቡድን ስራ ስም አስመዝጋቢ የሆንክ ልጅ",
    "አንተ በካልኩሌተር 2+2 ሰሪ የሆንክ ልጅ",
    "አንተ የመጨረሻ ወንበር ወሬ አስተላላፊ የሆንክ ልጅ",
    "አንተ ላጲስ ተውሶ ግማሽ ቦርቦሪ የሆንክ ልጅ",
    "አንተ ፈተና ቀን ሰነፍ አማካሪ የሆንክ ልጅ",
    "አንተ ደብተር ገጽ ቆጣሪ የሆንክ ልጅ",
    "አንተ ኳስ አምጥቶ ሒሳብ ረሺ የሆንክ ልጅ",
    # 3. Phone, Wi-Fi & Tech (45–64)
    "አንተ በ2% ባትሪ ቲክቶክ አያይ የሆንክ ልጅ",
    "አንተ የጎረቤት ዋይፋይ አዳኝ የሆንክ ልጅ",
    "አንተ ስክሪኑን በፕላስተር ለጣፊ የሆንክ ልጅ",
    "አንተ ዳታ ሲያልቅ ኤርፕሌን ሞድ ቀያያሪ የሆንክ ልጅ",
    "አንተ ቻርጀር ሲጠፋ ግድግዳ ተጣሊ የሆንክ ልጅ",
    "አንተ 1 ሜጋባይት ሲቀር ቪዲዮ ከፋች የሆንክ ልጅ",
    "አንተ ያልተጠራ ኪስ ፈታሽ የሆንክ ልጅ",
    "አንተ ከ30 ደቂቃ በኋላ ሚም ሳቂ የሆንክ ልጅ",
    "አንተ የሰው ስልክ ፎቶ ሞይ የሆንክ ልጅ",
    "አንተ ባትሪ 101% ፈላጊ የሆንክ ልጅ",
    "አንተ ስቲከር ብቻ ላኪ የሆንክ ልጅ",
    'አንተ "5 ደቂቃ" ብሎ 2 ሰዓት ጠፊ የሆንክ ልጅ',
    "አንተ 10,000 ስክሪንሾት አከማች የሆንክ ልጅ",
    "አንተ ፓስወርድ ረሺ የሆንክ ልጅ",
    "አንተ በፍላሽላይት አዳሪ የሆንክ ልጅ",
    "አንተ ባንድ ኢርፎን ሙዚቃ ሰሚ የሆንክ ልጅ",
    "አንተ በሰዓት ፕሮፋይል ቀያሪ የሆንክ ልጅ",
    'አንተ "እየመጣሁ ነው" ብሎ ገና ተኛ የሆንክ ልጅ',
    "አንተ ኪቦርድ ስህተት አምራች የሆንክ ልጅ",
    "አንተ ባዶ ቻርጀር ሰካኪ የሆንክ ልጅ",
    # 4. Sleep, Laziness & Home (65–84)
    "አንተ ማንቂያ አስር ጊዜ አጥፊ የሆንክ ልጅ",
    "አንተ ከትራስ ጋር ተፋላሚ የሆንክ ልጅ",
    "አንተ ጠዋት ነቅቶ መልሶ ተኛ የሆንክ ልጅ",
    "አንተ በጫማ አልጋ ላይ ወጪ የሆንክ ልጅ",
    "አንተ ሪሞት ከአጠገቡ አስመጪ የሆንክ ልጅ",
    "አንተ ብርድ ፈርቶ መስኮት ዘጊ የሆንክ ልጅ",
    "አንተ 18 ሰዓት ተኝቶ ደከመኝ ባይ የሆንክ ልጅ",
    "አንተ ጥንድ ያልሆነ ካልሲ አጥላቂ የሆንክ ልጅ",
    "አንተ ሳይበጥር ፋሽን ነው ባይ የሆንክ ልጅ",
    "አንተ የበረንዳ ወሬ መዝጋቢ የሆንክ ልጅ",
    "አንተ ሱቅ ተልኮ ትዕዛዝ ረሺ የሆንክ ልጅ",
    "አንተ ያለ ሻወር ሽቶ አፍሳሽ የሆንክ ልጅ",
    "አንተ ትራስ ገልባጭ የሆንክ ልጅ",
    "አንተ መብራት በዱላ አጥፊ የሆንክ ልጅ",
    "አንተ ፊቱን ሳይታጠብ መስታወት አድናቂ የሆንክ ልጅ",
    "አንተ ብርድልብስ ውስጥ ሆኖ በጋ አውሪ የሆንክ ልጅ",
    "አንተ እቃ ሲባል ሆዴን ባይ የሆንክ ልጅ",
    "አንተ ያለ ስራ ወዝ አውጪ የሆንክ ልጅ",
    "አንተ ተሰናክሎ ድንጋይ ወቃሽ የሆንክ ልጅ",
    "አንተ ዝናብ ሲመጣ ያለ ጥላ ሯጭ የሆንክ ልጅ",
    # 5. Pocket, Business, Travel & Group Drama (85–105)
    "አንተ ኪሱ ባዶ ሆኖ ቡጋቲ አውሪ የሆንክ ልጅ",
    "አንተ የ5 ብር ሻይ ተካፋይ የሆንክ ልጅ",
    "አንተ ሂሳብ ሲመጣ ጫማ አሳሪ የሆንክ ልጅ",
    "አንተ ባጃጅ ሹፌር አማካሪ የሆንክ ልጅ",
    "አንተ መስኮት ወንበር ተጣሊ የሆንክ ልጅ",
    "አንተ ለ2 ብር ቅናሽ 3 ኪሜ ሄጂ የሆንክ ልጅ",
    "አንተ ኳስ ሳይነካ ተጎዳሁ ባይ የሆንክ ልጅ",
    "አንተ ጎል ሳይቆጥር ማሊያ አውላቂ የሆንክ ልጅ",
    'አንተ "ከሰኞ ጂም" 2 ዓመት ቃል ሰጪ የሆንክ ልጅ',
    "አንተ ፎቶ ሲነሳ መሃል ገቢ የሆንክ ልጅ",
    "አንተ በ10 ብር ሚሊየነር ባይ የሆንክ ልጅ",
    "አንተ ጭቃ መጥቶ ጫማ አቆሻሽ የሆንክ ልጅ",
    "አንተ ውሃ ሲጠፋ ጉድጓድ ቆፋሪ ነኝ ባይ የሆንክ ልጅ",
    "አንተ ቀልድ ሳይገባው ቀድሞ ሳቂ የሆንክ ልጅ",
    "አንተ ለራሱ ቀልድ ብቻውን ሳቂ የሆንክ ልጅ",
    'አንተ "ዝም እላለሁ" ብሎ 20 ሚሴጅ ላኪ የሆንክ ልጅ',
    "አንተ የሰፈር ድራማ ዳይሬክተር የሆንክ ልጅ",
    "አንተ መኪና መስታወት ላይ ራሱን አድናቂ የሆንክ ልጅ",
    "አንተ ከ10 ሰው ተከራክሮ ያልረታ የሆንክ ልጅ",
    "አንተ ባዶ ወሬ በጅምላ ሻጭ የሆንክ ልጅ",
    'አንተ ጨዋታ ሲሸነፍ "ላግ አደረገብኝ" ባይ የሆንክ ልጅ',
)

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
    "አንተ ሚሊሻ የሆንክ ልጅ",
    "አንተ የልጅ ቡዳ",
    "አንተ አንጥፎ ለማኝ የሆንክ ልጅ",
    "አንተ አንጧይ ጡባይ የሆንክ ልጅ",
    "አንተ የለቅሶ ቤት ጥሩምባ ነፊ የሆንክ ልጅ",
    "አንተ ቆሎ በወጥ በልቶ አዳሪ የሆንክ ልጅ",
    "አንተ ገንፎ በሻይ በልቶ አዳሪ የሆንክ ልጅ",
    "ነጃሳ",
    "አንተ ዘንጋዳ ሻጭ የሆንክ ልጅ",
    "አንተ ጌሾ ወቃጭ የሆንክ ልጅ",
    "ከረፈፍ",
    "አንተ ቆዳ ቸርቻሪ የሆንክ ልጅ",
    "አንተ እበት አዟሪ የሆንክ ልጅ",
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
) + EXTRA_LIJ_BANTER

_DEPRECATED_BANTER_WORDS = (
    "አንተ የአንጥፎ አንጣፊ ልጅ",
    "የሚሊሻ ልጅ",
    "አንተ የአንጥፎ ለማኝ ልጅ",
    "አንጧይ ጡባይ ልጅ",
    "የለቅሶ ቤት ጥሩምባ ነፊ ልጅ",
    "የቆሎ በወጥ በልቶ አዳሪ ልጅ",
    "የገንፎ በሻይ በልቶ አዳሪ ልጅ",
    "የዘንጋዳ ሻጭ ልጅ",
    "የጌሾ ወቃጭ ልጅ",
    "የቆዳ ቸርቻሪ ልጅ",
    "የእበት አዟሪ ልጅ",
    "የእበት አዟዝሪ ልጅ",
)


def init_part7_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(PART7_SCHEMA_SQL)
    for old_w in _DEPRECATED_BANTER_WORDS:
        conn.execute(
            "DELETE FROM playful_banter_words WHERE word = ? AND added_by IS NULL",
            (old_w,),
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
