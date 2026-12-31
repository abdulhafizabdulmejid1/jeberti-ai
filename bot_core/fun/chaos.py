"""
JEBERTI AI — Pure Fun, Comedy, Chaos & Pop-Culture Features (ZERO Schoolwork!)

Includes:
  1. Group Story Chaos (ታሪክ እንስራ)
  2. Fake News / Bluff Game (ውሸት ወይስ እውነት?)
  3. Last-Word Battle / Word Chain (ቃል ጨዋታ)
  4. Emoji Movie / Cartoon / Football / Food Guess
  5. Crazy Debates / Hot Takes (ፍርድ ቤት)
  6. Opt-In Harmless Roast (ሮስት አድርገኝ — NEVER insults family/appearance/identity!)
  7. Fortune Teller / Crazy Predictions (ትንቢት)
  8. Football Hype banter cue
  9. Coin Flip (ሣንቲም) & Spin the Wheel (ዕጣ)
"""

from __future__ import annotations

import random
import re
from typing import Any, Dict, List, Optional

from bot_core.database.db import Database
from bot_core.fun.games import _save_active_game, award_game_points, clear_active_game, get_active_game

# 1. Group Story Chaos openers
STORY_OPENERS: List[str] = [
    "ሃዋሳ በሚሄደው ባስ ውስጥ አንድ ሰው በድንገት ዶሮ አምጥቶ ገባ...",
    "አንድ ማለዳ ሁላችንም ስንነሳ ትምህርት ቤቱ በፍጥነት ወደ ጅብ ፓርክ ተቀይሮ ነበር...",
    "መሃል ጨዋታ ላይ የእግር ኳስ ኳሳችን ሰማይ ላይ በርሮ ከአንድ ዝነኛ ሰው መስኮት ገባ...",
    "አንድ ቀን ዋይፋይ ለ5 ደቂቃ ብቻ በነጻ ተከፈተና ግሩፑ ሙሉ...",
    "በረሃብ ጊዜ አንድ ጓደኛችን ቦርሳውን ከፍቶ ከውስጡ አንድ ሙሉ እንጀራ ከዶሮ ወጥ ጋር ሲያወጣ...",
    "ሮናልዶ እና ሜሲ በድንገት ሃላባ ቁሊቶ መጥተው ቡና እየጠጡ ሲታዩ...",
]

# 2. Fake News / Bluff Game (2 real, 1 fake — `fake` is 1-indexed!)
BLUFF_ROUNDS: List[Dict[str, Any]] = [
    {
        "items": [
            "ኢትዮጵያ የራሷ 13 ወር አቆጣጠር አላት",
            "ፒንጉዊኖች በአፍሪካ ምድረበዳ በብዛት ይኖራሉ",
            "ኦክቶፐስ 3 ልብ አለው",
        ],
        "fake": 2,
        "explain": "ፒንጉዊኖች አፍሪካ ውስጥ ቀዝቃዛ ባህር ዳርቻ (ደቡብ አፍሪካ) እንጂ ምድረበዳ አይኖሩም! 😂",
    },
    {
        "items": [
            "ቡና መጀመሪያ የተገኘው በኢትዮጵያ ነው",
            "አንድ ሙዝ ቤሪ (berry) ሲሆን ስትሮውበሪ ግን አይደለም",
            "ጨረቃ ላይ በእግር ስትሄድ አየር ስለሌለ ታላቅ ነፋስ ይወስድሃል",
        ],
        "fake": 3,
        "explain": "አየር ከሌለ ነፋስ የለም! ሃሃ ጨረቃ ላይ ነፋስ የለም! 😂",
    },
    {
        "items": [
            "ሻርኮች ከዛፎች በፊት በምድር ላይ ነበሩ",
            "የኢትዮጵያ ረጅሙ ወንዝ ናይል (ዓባይ) ከሀይቅ ጣና ይመነጫል",
            "ዶሮዎች ያለ ራስ እስከ 5 ዓመት መኖር ይችላሉ",
        ],
        "fake": 3,
        "explain": "5 ዓመትማ አይደለም! (ታዋቂዋ ማይክ እንኳን 18 ወር ብቻ ነው የኖረችው 😄)",
    },
    {
        "items": [
            "ማር ለሺህ ዓመታት ሳይበላሽ መቆየት ይችላል",
            "ወተት ነጭ የሆነው በውስጡ ጨው ስለበዛ ነው",
            "ሀይቅ ሃዋሳ ከአዲስ አበባ በደቡብ አቅጣጫ ይገኛል",
        ],
        "fake": 2,
        "explain": "ጨው አይደለም! ፕሮቲንና ቅባት ብርሃን ስለሚያንጸባርቁ ነው ወተት ነጭ የሆነው! 😄",
    },
]

# 4. Pop Culture / Football / Cartoon / Food Emoji Puzzles
POP_EMOJI_PUZZLES: List[Dict[str, Any]] = [
    {"prompt": "🐐🇦🇷⚽ — ማን ነው ይሄ ተጫዋች?", "hint": "8 ጊዜ Ballon d'Or!", "answers": ["messi", "ሜሲ", "lionel messi"]},
    {"prompt": "🇵🇹⚽7️⃣ — ማን ነው ይሄ ተጫዋች?", "hint": "SIUUU!!", "answers": ["ronaldo", "ሮናልዶ", "cr7", "cristiano"]},
    {"prompt": "🐱🐭🧀 — የትኛው ካርቱን ነው?", "hint": "ሁልጊዜ የሚባረሩ ጠላቶች!", "answers": ["tom and jerry", "ቶም እና ጄሪ", "tom & jerry"]},
    {"prompt": "🍍🏠🧽 — የትኛው ካርቱን ነው?", "hint": "ባህር ውስጥ የሚኖር ቢጫ!", "answers": ["spongebob", "ስፖንጅቦብ", "ስፖንጅ ቦብ"]},
    {"prompt": "🍜🦊🥷 — የትኛው አኒሜ ነው?", "hint": "ሆካጌ መሆን የሚፈልግ!", "answers": ["naruto", "ናሩቶ"]},
    {"prompt": "🦁👑🌅 — የትኛው ፊልም ነው?", "hint": "ሃኩና ማታታ!", "answers": ["lion king", "ላየን ኪንግ", "simba", "ሲምባ"]},
    {"prompt": "🕷️🧑🕸️ — የትኛው ፊልም ነው?", "hint": "ግድግዳ ላይ የሚወጣ!", "answers": ["spiderman", "spider-man", "ስፓይደርማን"]},
    {"prompt": "🇳🇴🤖⚽ — ማን ነው ይሄ ተጫዋች?", "hint": "ማን ሲቲ አጥቂ!", "answers": ["haaland", "ሃላንድ", "ሀላንድ"]},
    {"prompt": "🇧🇷🕺⚽ — ማን ነው ይሄ ተጫዋች?", "hint": "ብራዚላዊ 10 ቁጥር!", "answers": ["neymar", "ኔይማር"]},
    {"prompt": "🔥🌶️🍗🫓 — ምን ምግብ ነው?", "hint": "የበዓል ንጉሥ!", "answers": ["ዶሮ ወጥ", "doro wat", "doro", "ዶሮ"]},
]

# 5. Crazy Debates (ፍርድ ቤት / Hot Takes)
CRAZY_DEBATES: List[Dict[str, str]] = [
    {"topic": "⚖️ ፍርድ ቤት! ሽሮ vs ፍርፍር — የቱ ይበልጣል?", "side": "እኔማ በፍርፍር ጎን ነኝ! ጠዋት ላይ ፍርፍር የማይወድ ሰው ልቡ ድንጋይ ነው! 😂 አንተስ?"},
    {"topic": "⚖️ ፍርድ ቤት! ሮናልዶ vs ሜሲ — ምንም ምሕረት የለም!", "side": "እኔ ሳልፈራ **ሜሲ** እላለሁ — እግር ላይ ኳስ ሳይሆን ማግኔት ያለው ይመስላል! 🐐 የሮናልዶ ደጋፊዎች ኑ እንከራከር 😂"},
    {"topic": "⚖️ ፍርድ ቤት! 1% ባትሪ vs ቀርፋፋ ዋይፋይ — የቱ የበለጠ ያናድዳል?", "side": "ቀርፋፋ ዋይፋይ! 1% ባትሪ ላይ ቢያንስ ተስፋ ትቆርጣለህ፤ ቀርፋፋ ዋይፋይ ግን ቀስ በቀስ ያቃጥልሃል! 😂"},
    {"topic": "⚖️ ፍርድ ቤት! ቡና vs ሻይ — ማን ያሸንፋል?", "side": "ቡናማ! ሻይ ሲቀርብ እንኳን 'ቡና አልነበረም?' ነው የምትለው! ☕😂"},
    {"topic": "⚖️ ፍርድ ቤት! ዝናብ vs ፀሐይ — የቱ ይሻላል?", "side": "ዝናብ ላይ ብርድልብስ ውስጥ ገብቶ መተኛት የሚስተካከል ነገር የለም! 🌧️ አንተስ?"},
    {"topic": "⚖️ ፍርድ ቤት! የባስ መስኮት ወንበር vs የኋላ ወንበር!", "side": "የኋላ ወንበርማ የጨዋታና የሳቅ ዋና መስሪያ ቤት ነው! 😂 ንፍሱን ያልወደዱ መስኮት ላይ ይቀመጡ!"},
]

# 6. Opt-In Clean Friendly Roasts (NEVER family/parents/appearance/identity/background!)
OPT_IN_ROASTS: List[str] = [
    "አንተ ስልክህ 2% ላይ ሆኖ እንኳን ቻርጀር ከመፈለግ ይልቅ ብሩህነቱን ዝቅ አድርገህ ቲክቶክ የምታይ አይነት ሰው ነህ! 😂",
    "የአንተ '5 ደቂቃ ልመጣ' ማለት እኮ ከ2 ሰዓት ጋር እኩል ነው! ⏰😂",
    "ዋይፋይ ሲጠፋ ከቤት ወጥተህ አንቴና የምትሆን ሰው እኮ ነህ! 😂",
    "ቁርስ ላይ 3 ሰዓት አስበህ መጨረሻ ላይ 'የተለመደውን' የምትል ሰው ነህ! 😅😂",
    "የአንተ እስክሪብቶ ከሳምንት በላይ ቆይቶ አያውቅም — በተአምር ይጠፋል! 🖊️😂",
    "ጨዋታ ላይ ስትሸነፍ 'ላግ አደረገብኝ' የምትል አንደኛው አንተ ነህ! 🎮😂",
    "ማለዳ ላይ አላርም 5 ጊዜ አጥፍተህ 'እንዴት ረፈደ?' የምትል ሰው! 😂",
    "መልእክት ታነብና መልስ መስጠት ረስተህ ከ3 ቀን በኋላ 'ይቅርታ አላየሁትም' የምትል ጀኛ! 😂",
]

# 7. Crazy Ethiopian Weekend Predictions (ትንቢት)
FORTUNES: List[str] = [
    "🔮 ትንቢት፡ በዚህ ሳምንት መጨረሻ 3 ጊዜ እስክሪብቶህን ታጣለህ… ግን ድንገት ኪስህ ውስጥ 5 ብር ታገኛለህ! 😂",
    "🔮 ትንቢት፡ ስልክህ 2% ላይ እያለ አንድ በጣም አስገራሚ መልእክት ትደርሳለህ — ፈጥነህ ቻርጀር አዘጋጅ! ⚡",
    "🔮 ትንቢት፡ አንድ ጓደኛህ 'ትንሽ ቆይ' ብሎህ 45 ደቂቃ ያስጠብቅሃል… ግን በምላሹ ሻይ ይጋብዝሃል! ☕",
    "🔮 ትንቢት፡ በዚህ ሳምንት ውስጥ አንድ በጣም የሚያስቅ ስህተት ትሰራለህ — ሳቅና ቀጥልበት! 😂",
    "🔮 ትንቢት፡ በአንተ ህልም ውስጥ ቡጋቲ ታያለህ… ነቅተህ ግን ባጃጅ ትይዛለህ! 🏎️😅",
    "🔮 ትንቢት፡ ዛሬ የምትወደው ምግብ ይሰራልሃል ወይም ከማትጠብቀው ሰው ጥሩ ወሬ ትሰማለህ! 🎉",
    "🔮 ትንቢት፡ ከ3 ቀን በኋላ 'የድሮ ፎቶ' አይተህ ለ10 ደቂቃ ትስቃለህ! 📸😂",
    "🔮 ትንቢት፡ በሚቀጥለው የእንቆቅልሽ ጨዋታ 1ኛ የምትወጣው አንተ ነህ — እስቲ አሳየን! 👑",
]

# 9. Coin Flip / Spin the Wheel
def flip_coin_or_spin(text: str = "") -> str:
    raw = (text or "").strip()
    # Strip command/trigger words to check if user gave options to spin!
    cleaned = re.sub(r"^(?:/spin|ዕጣ|spin|wheel|ምረጥ|pick)\s*", "", raw, flags=re.IGNORECASE).strip()
    if any(sep in cleaned for sep in (",", "፣", "/")):
        opts = [o.strip() for o in re.split(r"[,፣/]", cleaned) if o.strip()]
    else:
        opts = [o.strip() for o in cleaned.split() if len(o.strip()) >= 2]
    if len(opts) >= 2:
        winner = random.choice(opts)
        return f"🎡 ዕጣው ተዞረ!\nአማራጮች: {', '.join(opts[:10])}\n\n🎉 እድለኛው / ምርጫው: **{winner}**!!"
    side = random.choice(["አንበሳ 🦁", "ዘውድ 👑"])
    return f"🪙 ሣንቲሙ ተወረወረ... **{side}**!!"


def get_fortune() -> str:
    return random.choice(FORTUNES)


def get_opt_in_roast(teasing_allowed: bool = True) -> str:
    if not teasing_allowed:
        return "አንተ ቀልድ/ሮስት አቁም ብለኸኝ ስለነበር በፍቅርና በሰላም እንቀጥል! 🙏 (ሌላ ጨዋታ እንደ 'ትንቢት' ወይም 'ውሸት ወይስ እውነት' እንጫወት!)"
    return f"🔥 {random.choice(OPT_IN_ROASTS)}"


def get_crazy_debate() -> str:
    d = random.choice(CRAZY_DEBATES)
    return f"{d['topic']}\n\n{d['side']}"


# -------------------- Stateful Chaos Games --------------------
def start_story_chaos(db: Database, scope_key: str, user_id: int) -> str:
    opener = random.choice(STORY_OPENERS)
    _save_active_game(db, scope_key, user_id, "story", {"lines": [opener]}, ttl_sec=600)
    return (
        f"📖 ታሪክ እንስራ! (Group Story Chaos)\n\n"
        f"\" {opener} \"\n\n"
        "👉 እያንዳንዱ ሰው 1 አስቂኝ መስመር ይጨምር! (ለማጠቃለል 'ጨርሰን' በል)"
    )


def start_bluff_game(db: Database, scope_key: str, user_id: int) -> str:
    b = random.choice(BLUFF_ROUNDS)
    _save_active_game(db, scope_key, user_id, "bluff", b, ttl_sec=240)
    lines = ["🕵️ ውሸት ወይስ እውነት? (2 እውነት፣ 1 ውሸት!)\n"]
    for i, item in enumerate(b["items"], 1):
        lines.append(f"{i}. {item}")
    lines.append("\nየቱ ነው ውሸቱ? (1፣ 2 ወይስ 3 ብቻ መልስ!)")
    return "\n".join(lines)


def start_word_chain(db: Database, scope_key: str, user_id: int) -> str:
    start_word = random.choice(["apple", "tiger", "hawassa", "music", "mango", "planet", "school"])
    last_ch = start_word[-1]
    _save_active_game(db, scope_key, user_id, "chain", {"word": start_word, "last": last_ch, "used": [start_word], "streak": 0}, ttl_sec=45)
    return (
        f"⚡ ቃል ጨዋታ! (Last-Word Battle)\n"
        f"መነሻ ቃል: **{start_word}**\n\n"
        f"👉 በ **'{last_ch.upper()}'** የሚጀምር ቃል በ45 ሰከንድ ውስጥ ጻፍ! (ለማቆም 'ተወው')"
    )


def start_pop_emoji(db: Database, scope_key: str, user_id: int) -> str:
    p = random.choice(POP_EMOJI_PUZZLES)
    _save_active_game(db, scope_key, user_id, "emoji", {**p, "used_hint": False, "tries": 0}, ttl_sec=240)
    return f"🎬⚽ Pop-Culture Emoji Guess!\n\n{p['prompt']}\n\n(ፍንጭ: 'ፍንጭ' | ለመተው: 'ተወው')"


async def handle_chaos_game_turn(
    db: Database,
    scope_key: str,
    user_id: int,
    display_name: str,
    text: str,
    llm: Any,
) -> Optional[str]:
    game = get_active_game(db, scope_key)
    if not game:
        return None
    gtype = game["game_type"]
    if gtype not in {"story", "bluff", "chain"}:
        return None
    p = game["payload"]
    t = (text or "").strip()
    low = t.lower()

    if low in {"/cancel_game", "ተወው", "skip", "cancel"}:
        clear_active_game(db, scope_key)
        if gtype == "bluff":
            return f"እሺ! ውሸቱ **#{p['fake']}** ነበር — {p['explain']}"
        if gtype == "chain":
            return f"ጨዋታው አለቀ! ጠቅላላ ተከታታይ ቃላት: **{p['streak']}** 🔥"
        return "ታሪኩን አቁመናል — ሌላ ጊዜ እንደገና እንጀምር! 😄"

    # 1. Story Chaos
    if gtype == "story":
        lines: List[str] = list(p.get("lines") or [])
        finish = low in {"ጨርሰን", "finish", "end", "done"}
        if not finish:
            lines.append(f"{display_name}: {t[:160]}")
        if finish or len(lines) >= 6:
            clear_active_game(db, scope_key)
            award_game_points(db, user_id, display_name, "story", 10)
            full_story = "\n".join(lines)
            try:
                out = await llm.generate(
                    "You are JEBERTI AI, a hilarious Ethiopian storyteller.",
                    f"Wrap up this chaotic group story with ONE crazy funny ending sentence in natural Amharic (short!):\n\n{full_story}",
                    temperature=0.75,
                )
                return f"📖 **የተጠናቀቀው ታሪክ!**\n\n{full_story}\n\n🏁 {out.strip()}\n\n🏆 +10 ነጥብ!"
            except Exception:
                return f"📖 **የተጠናቀቀው ታሪክ!**\n\n{full_story}\n\n🏁 ...እና ሁሉም ሳቀው እስኪወድቁ ድረስ ታሪኩ አለቀ! 😂 (+10 ነጥብ!)"
        p["lines"] = lines
        _save_active_game(db, scope_key, user_id, "story", p, ttl_sec=600)
        return f"😂 አሪፍ መስመር ተጨመረ! ({len(lines) - 1}/5) — ቀጣዩ ሰው ይቀጥል! ('ጨርሰን' ብለህ መዝጋት ትችላለህ)"

    # 2. Fake News / Bluff
    if gtype == "bluff":
        m = re.search(r"[123]", t)
        if not m:
            return "1፣ 2 ወይስ 3 ብለህ ምረጥ! 😄"
        guess = int(m.group(0))
        clear_active_game(db, scope_key)
        if guess == int(p["fake"]):
            award_game_points(db, user_id, display_name, "bluff", 15)
            return f"🔥 ጎበዝ ዲቴክቲቭ!! ትክክል ነህ — **#{guess}** ውሸት ነበር!\n{p['explain']}\n🏆 +15 ነጥብ!"
        return f"😂 ተሸወድክ! ውሸቱ **#{p['fake']}** ነበር!\n{p['explain']}"

    # 3. Last-Word Battle / Word Chain
    if gtype == "chain":
        word = re.sub(r"[^a-zA-Z]", "", t).lower()
        if len(word) < 2:
            return f"በ **'{p['last'].upper()}'** የሚጀምር አንድ የእንግሊዝኛ ቃል ጻፍ! ⚡"
        if not word.startswith(p["last"]):
            clear_active_game(db, scope_key)
            return f"💥 ወጣህ!! '{word}' በ **'{p['last'].upper()}'** አልተጀመረም!\nጠቅላላ ተከታታይ ቃላት: **{p['streak']}**!"
        if word in p["used"]:
            clear_active_game(db, scope_key)
            return f"💥 '{word}' ቀድሞ ተብሏል! ተከታታይ ቃላት: **{p['streak']}**!"
        new_streak = int(p["streak"]) + 1
        new_last = word[-1]
        p["used"].append(word)
        p["word"] = word
        p["last"] = new_last
        p["streak"] = new_streak
        _save_active_game(db, scope_key, user_id, "chain", p, ttl_sec=45)
        award_game_points(db, user_id, display_name, "chain", 5)
        return f"✅ **{word}**! (Streak: {new_streak} 🔥 | +5)\n👉 ቀጣዩ በ **'{new_last.upper()}'** የሚጀምር ቃል በ45 ሰከንድ!"

    return None
