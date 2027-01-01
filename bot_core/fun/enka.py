"""
JEBERTI AI — Authentic Ethiopian `እንካ ሰላምታ` (Enka Selamta) Rhyming Game

Strict 5-step Ethiopian `ቤት መምታት` (exact ending-Fidel rhyme) call-and-response:
  1. A: እንካ ሰላምታ!
  2. B: በምንታ?
  3. A: በ<ቃል / የክፍል አባል ስም>!   (e.g. በቢላል፣ በአብዱሰላም፣ በሙባሪክ፣ በጎጆ፣ በጫማ)
  4. B: ምን አለ በ<ቃል>?
  5. A: <አስቂኝ ግጥም — የመጨረሻው ፊደል በትክክል የሚመሳሰል (ቤት የሚመታ!)>

Strict guarantees:
  - NEVER outputs an unrhymed punchline! Every Gemini reply is verified via exact
    phonetic Ge'ez ending-Fidel matching (`ቤት መምታት`) AND rejects word-echoes.
  - On 2-line couplets, BOTH lines must hit the exact same ending Fidel!
  - Retries Gemini up to 2 more times with explicit feedback on the missed Fidel;
    if still unrhymed or unavailable, falls back ONLY to hand-verified exact-rhyme lines.
  - Mixes real approved Grade 8 member first names (from DB + curated map, ZERO restricted PII)
    with classic funny objects, tracking recently used words to prevent repeats.
  - Supports BOTH Bot-leads AND User-leads roles, no `/slash` commands needed.
  - Group-only playful energy; calm/light in private DMs; zero `እግዚአብሄርን` (`ወላሂ` only);
    zero parent/family/appearance/religion/ethnicity insults.
"""

from __future__ import annotations

import json
import random
import re
from typing import Any, Dict, List, Optional, Tuple

from bot_core.database.db import Database
from bot_core.fun.games import (
    _save_active_game,
    award_game_points,
    clear_active_game,
    get_active_game,
)

# Ge'ez character range for syllabary letters (U+1200–U+135A)
_GEEZ_CHAR_RE = re.compile(r"[\u1200-\u135A]")
_GEEZ_WORD_RE = re.compile(r"[\u1200-\u135A]+")
_STRAY_SCRIPTS_RE = re.compile(
    r"[\u0370-\u03FF\u0400-\u04FF\u0590-\u06FF\u0900-\u0DFF\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF]+"
)
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]{0,40}>")
_EGZIABHER_RE = re.compile(r"(?:በ)?እግዚአብ[ሄሔ]ርን?")
# Hard ethical guard on generated poetry (NEVER insult real family/parents, ethnicity, or expose PII)
_FORBIDDEN_POEM_RE = re.compile(
    r"(እናት[ህሽዋው]|አባት[ህሽዋው]|ወላጅ|ፋይዳ|fayda|ስልክ\s*ቁጥር|አካውንት|09\d{7,}|07\d{7,}|"
    r"ጉራጌ|ኦሮሞ|አማራ|ትግሬ|ወላይታ|ሲዳማ|ሶማሌ|አፋር|ሀረሪ|ጋምቤላ|ጉሙዝ|ከምባታ|ሀዲያ|ስልጤ|"
    r"gurage|oromo|amhara|tigre|wolayta|sidama|somali)",
    re.IGNORECASE,
)

# Phonetic homophone equivalence classes in modern Amharic (`ቤት መምታት`).
# Vowels of the same consonant (e.g. ማ vs ም, ጆ vs ጃ, ላ vs ል) remain STRICTLY DISTINCT!
_HOMOPHONE_MAP: Dict[str, str] = {
    # ha / haa family (ሐ, ኀ -> ሀ; ሓ, ኃ -> ሀ in Amharic pronunciation)
    "ሐ": "ሀ", "ኀ": "ሀ", "ሃ": "ሀ", "ሓ": "ሀ", "ኃ": "ሀ",
    "ሑ": "ሁ", "ኁ": "ሁ",
    "ሒ": "ሂ", "ኂ": "ሂ",
    "ሔ": "ሄ", "ኄ": "ሄ",
    "ሕ": "ህ", "ኅ": "ህ",
    "ሖ": "ሆ", "ኆ": "ሆ",
    # se / sa family (ሠ -> ሰ)
    "ሠ": "ሰ", "ሡ": "ሱ", "ሢ": "ሲ", "ሣ": "ሳ", "ሤ": "ሴ", "ሥ": "ስ", "ሦ": "ሶ",
    # a / aa family (ዐ -> አ; ኣ, ዓ -> አ in Amharic)
    "ዐ": "አ", "ኣ": "አ", "ዓ": "አ",
    "ዑ": "ኡ", "ዒ": "ኢ", "ዔ": "ኤ", "ዕ": "እ", "ዖ": "ኦ",
    # tse / tsa family (ፀ -> ጸ)
    "ፀ": "ጸ", "ፁ": "ጹ", "ፂ": "ጺ", "ፃ": "ጻ", "ጼ": "ጼ", "ፅ": "ጽ", "ፆ": "ጾ",
}


def fidel_key(ch: str) -> str:
    """Return canonical phonetic key for a single Ge'ez Fidel (preserving vowel order!)."""
    if not ch:
        return ""
    return _HOMOPHONE_MAP.get(ch, ch)


def last_geez_word(text: str) -> str:
    """Extract the final Ge'ez word after stripping emojis, punctuation, quotes, HTML & Markdown."""
    cleaned = _HTML_TAG_RE.sub("", text or "")
    words = _GEEZ_WORD_RE.findall(cleaned)
    return words[-1] if words else ""


def last_geez_char(text: str) -> str:
    w = last_geez_word(text)
    return w[-1] if w else ""


_ENKA_PHRASE_RE = re.compile(r"(?:እንካ|እናካ|ኢንካ|እካ|እንቅ|enka|inka)\s*ሰላም[ታትa-z]*", re.IGNORECASE)
_BOT_LEADS_RE = re.compile(r"(ጠይቀኝ|ጠይቁኝ|ጀምር|ጀምሪ|አንተ\s*ጀምር|እንካ\s*በለኝ|ግጥም\s*ጨዋታ|ask\s*me|you\s*start)", re.IGNORECASE)
_INVITE_WORDS = {
    "እንጫወት", "እንጀምር", "ጀምር", "ጀምሪ", "እስኪ", "እስቲ", "ባክህ", "ባክሽ", "በለኝ", "ጠይቀኝ", "ጠይቁኝ",
    "አንተ", "አንቺ", "ጨዋታ", "አሁን", "በል", "በይ", "ና", "ነይ", "እንጫወትበት", "አድርግ", "play", "start",
    "lets", "let's", "game", "now", "enka", "inka", "selamta", "please", "ask", "me",
}


def _is_echo_word(setup_word: str, candidate_word: str) -> bool:
    sw = last_geez_word(setup_word)
    pw = last_geez_word(candidate_word)
    if not sw or not pw:
        return False
    if pw == sw:
        return True
    s = "".join(fidel_key(c) for c in sw)
    p = "".join(fidel_key(c) for c in pw)
    if p == s:
        return True
    # Avoid stripping `ስ`/`ወ`/`አ` so real rhymes like `ስልክ` ↔ `ልክ` stay valid!
    strip_pref = lambda w: w[1:] if len(w) >= 3 and w[0] in "በየለከእ" else w
    sr, pr = strip_pref(s), strip_pref(p)
    if len(sr) >= 2 and (pr == sr or p == f"በ{s}" or s == f"በ{p}"):
        return True
    if len(s) >= 2 and len(p) == len(s) and s[0] in {"አ", "እ"} and p[0] in {"አ", "እ"} and s[1:] == p[1:]:
        return True
    return False


def check_rhyme(setup_word: str, punchline: str, require_all_lines: bool = True) -> Tuple[bool, str, str, str]:
    """
    Strictly verify exact `ቤት መምታት` rhyme!
    Returns (ok, setup_fidel, punch_fidel, reason).
    - Last Ge'ez character of setup_word MUST phonetically equal last Ge'ez character of punchline.
    - Final word of punchline MUST NOT echo setup_word (incl. `እበግ` vs `በግ` or `አኔ` vs `እኔ`).
    - When `require_all_lines=True`, every non-empty line containing Ge'ez letters in a multi-line
      couplet must end in the exact same phonetic Fidel!
    """
    s_word = last_geez_word(setup_word)
    s_ch = s_word[-1] if s_word else ""
    if not s_ch:
        return False, "", "", "no_geez_setup"
    s_key = fidel_key(s_ch)

    raw_lines = [ln.strip() for ln in (punchline or "").splitlines() if last_geez_char(ln)]
    if not raw_lines:
        return False, s_ch, "", "no_geez_punchline"

    if require_all_lines and len(raw_lines) >= 2:
        for ln in raw_lines:
            lw = last_geez_word(ln)
            l_ch = lw[-1] if lw else ""
            if fidel_key(l_ch) != s_key:
                return False, s_ch, l_ch, "line_mismatch"
            if _is_echo_word(s_word, lw):
                return False, s_ch, l_ch, "echo_word"

    p_word = last_geez_word(raw_lines[-1])
    p_ch = p_word[-1] if p_word else ""
    p_key = fidel_key(p_ch)
    if p_key != s_key:
        return False, s_ch, p_ch, "mismatch"

    if _is_echo_word(s_word, p_word):
        return False, s_ch, p_ch, "echo_word"

    return True, s_ch, p_ch, "ok"


def _clean_enka_text(text: str) -> str:
    out = _HTML_TAG_RE.sub("", text or "")
    out = _STRAY_SCRIPTS_RE.sub("", out)
    out = _EGZIABHER_RE.sub("ወላሂ", out)
    out = out.replace("ኧረ ጨዌ", "አረ ጨዌ")
    # Remove enclosing quotes/markdown bullets Gemini sometimes adds
    out = out.strip().strip('"').strip("'").strip("«»").strip()
    out = out.replace("**", "")
    lines = [re.sub(r"  +", " ", ln).strip() for ln in out.splitlines()]
    lines = [ln for ln in lines if ln]
    # Keep at most 2 crisp poetic lines
    return "\n".join(lines[:2]).strip()


# ---------------------------------------------------------------------------
# Curated Grade 8 member first names (safe public first names ONLY — NO father names, NO PII!)
# Gender: "M" = male, "F" = female (so Gemini never misgenders a student!).
# Teacher-collision alias UNM-008 (`ታገሰ`) is intentionally excluded!
# ---------------------------------------------------------------------------
CURATED_MEMBERS: Dict[str, str] = {
    "ቢላል": "M",
    "አብዱሰላም": "M",
    "ሙባሪክ": "M",
    "ባህረዲን": "M",
    "ዳውድ": "M",
    "በክሪ": "M",
    "ኡመር": "M",
    "ረመዳን": "M",
    "አህመዲን": "M",
    "ቢኒያም": "M",
    "ኢብራሂም": "M",
    "በረከት": "M",
    "ሹክራላ": "M",
    "ረውዲ": "M",
    "ሀያት": "M",
    "አብዱልከሪም": "M",
    "አብዱልመጂድ": "M",
    "አብዱልሀፊዝ": "M",
    "አብዱልአዚዝ": "M",
    "አብዱሰመድ": "M",
    "አብዱልሀዲ": "M",
    "ምንተስኖት": "M",
    "ሀምዛ": "M",
    "ወዚር": "M",
    "ሰላዲን": "M",
    "ፈቱዲን": "M",
    "ኒሀን": "M",
    "ሙራድ": "M",
    "ሙበሽር": "M",
    "ጀማልዲን": "M",
    "አይመን": "M",
    "አዎል": "M",
    "ሸምሰዲን": "M",
    "ሂክማ": "F",
    "አሚራ": "F",
    "ሶፊያ": "F",
    "ሳራ": "F",
    "መዲና": "F",
    "ነቢላ": "F",
    "ነኢማ": "F",
    "ነስሪያ": "F",
    "ኬሚላ": "F",
    "ሰሚራ": "F",
    "ሉባባ": "F",
    "ሳጂዳ": "F",
    "ፈቲያ": "F",
    "ኢክራም": "F",
    "ኤሊሀም": "F",
    "ፊርደውስ": "F",
    "ፊርዶስ": "F",
    "ማያ": "F",
    "ረድኤት": "F",
    "ዛፍረን": "F",
    "ዙለይካ": "F",
}

_EXCLUDED_FIRST_NAMES = {"ታገሰ"}

# Classic Ethiopian Enka Selamta objects (mixed ~35% alongside ~65% real member names!)
CLASSIC_OBJECTS: List[str] = [
    "ጎጆ",
    "ጫማ",
    "አልጋ",
    "ቦርሳ",
    "ጀበና",
    "ስልክ",
    "ደብተር",
    "እስክሪብቶ",
    "ሻይ",
    "ዳቦ",
    "ኮምፒዩተር",
    "ፍራሽ",
    "ባስ",
    "ብርጭቆ",
]

# Hand-verified exact `ቤት መምታት` fallback bank for specific members & objects!
# Every single line is automatically verified in tests: fidel_key(line_end) == fidel_key(word_end).
EXACT_FALLBACK_LINES: Dict[str, List[str]] = {
    # --- Members (highlighted + popular class names) ---
    "ቢላል": [
        "ቀኑን ሙሉ ሳይንቀሳቀስ ቲክቶክ ሲያይ የሚውል፣\nቻርጀር ሲያጣ ከግድግዳ ጋር ሊጣላ የሚል! 😂",
        "በጨዋታ ላይ ከመጀመሪያው ሲጥል፣\nኳስ ሲያጣ ብቻውን 'ጎል!' እያለ የሚል! 😂",
    ],
    "አብዱሰላም": [
        "ሌሊት ሙሉ ከዋይፋይ ጋር ሳይተኛ ቢያዘግም፣\nጠዋት ክፍል ሲገባ ዓይኑ ገና አይከፈትም! 😂",
    ],
    "ሙባሪክ": [
        "ቡና ሲፈላ ቀድሞ የሚደርስ ያለ ልክ፣\nጨዋታ ላይ ሲሸነፍ 'ላግ አደረገ' የሚል በስልክ! 😂",
    ],
    "ባህረዲን": [
        "'5 ደቂቃ ልመጣ' ብሎ ነግሮ ለሁላችን፣\nለ2 ሰዓት ጠፍቶ የሚመጣ ቀን በቀን! 😂",
    ],
    "ዳውድ": [
        "በረዶ ሲመታው እንኳን ኳስ መጫወት የሚወድ፣\nጨዋታ ሲጀመር ከቤት ፈጥኖ የሚሄድ! 😂",
    ],
    "በክሪ": [
        "በክፍሉ ቀልድ ውስጥ አንደኛ ተወዳዳሪ፣\nስልኩ ቢጠፋ እንኳን በሳቅ የሚሆን መሪ! 😂",
        "በጨዋታ መሃል አዲስ ቀልድ ፈጣሪ፣\nምሳ ሰዓት ሲደርስ ከሁሉም ቀድሞ ጠሪ! 😂",
    ],
    "ኡመር": [
        "ኪሱ ባዶ ቢሆንም ህልሙ ግን በሚሊዮን ብር፣\nስለ ቡጋቲ ሲያወራ የሚረሳው ሙሉ ደብተር! 😂",
    ],
    "ዑመር": [
        "ኪሱ ባዶ ቢሆንም ህልሙ ግን በሚሊዮን ብር፣\nስለ ቡጋቲ ሲያወራ የሚረሳው ሙሉ ደብተር! 😂",
    ],
    "ረመዳን": [
        "ምሳ ሰዓት ሲደርስ ፈጥኖ የሚሰለፍ ቀድሞ ከሁላችን፣\nየቀረውን ቆሎም ሳያስቀር የሚያጸዳ ቀን በቀን! 😂",
    ],
    "አህመዲን": [
        "ጸጥ ብሎ ተቀምጦ ድንገት አንድ ቀልድ ሲጥልልን፣\nክፍሉ ሙሉ በሳቅ የሚፈነዳ ቀን በቀን! 😂",
    ],
    "ቢኒያም": [
        "ፈተና ሲደርስ ማስታወሻ ሲፈልግ ቢደክም፣\nጨዋታ ሲጠራ ግን አንድም ሰከንድ አይዘገይም! 😂",
    ],
    "ኢብራሂም": [
        "ቀልድ ሲያወራ ሳይስቅ ዝም ቢል ፍጹም፣\nእኛ ግን ሳቃችንን ማቆም አንችልም! 😂",
    ],
    "በረከት": [
        "ጨዋታ ሲጀመር የማይታይበት ፍርሃት፣\nጠዋት ሲነሳ ግን ሁሌ የሚቀርመው እንቅልፍና ሰዓት! 😂",
    ],
    "ሹክራላ": [
        "ቡና ሲፈላ ቀድሞ የሚገባ መሃል ሳይቀር በኋላ፣\nእረፍት ላይ ከሁሉም ቀድሞ ዳቦውን የሚበላ! 😂",
    ],
    "ረውዲ": [
        "ንግግሩ ራሱ ከመድረክ የሚበልጥ ኮሜዲ፣\nሲመጣ ሁሉንም የሚያስቀው በኮሜዲ! 😂",
    ],
    "ሀያት": [
        "ቁርስ ሳይበላ መጥቶ የሚቆጥር ሰዓት፣\nምሳ ሲደርስ ግን ሮጦ የሚገባ ከቤት! 😂",
    ],
    "አብዱልከሪም": [
        "ዋይፋይ ሲጠፋ ቤት ውስጥ ቢያዘግም፣\nበዳታ እንኳን ሚም መላክ አያቆምም! 😂",
    ],
    "አብዱልመጂድ": [
        "ለስንብት ጉዞ ሃሳብ ሲያቀርብ አይከብድ፣\nኳስ ሜዳ ላይ ግን አንደኛ ሩጫ የሚወድ! 😂",
    ],
    "አብዱልሀፊዝ": [
        "ቴክኖሎጂ ስትጠይቀው አንደኛ ጎበዝ፣\nግን ቻርጀሩን ረስቶ ቀን ሙሉ የሚዞር ቀዝቀዝ! 😂",
    ],
    "አብዱልአዚዝ": [
        "ክፍል ውስጥ ቁጭ ብሎ ሲያወራ ትዝ፣\nስራ ሲመጣ ግን አንደኛው ጎበዝ! 😂",
    ],
    "አብዱሰመድ": [
        "ጠዋት በረዶ ሲመታው አይከብድ፣\nከጓደኞቹ ጋር ቡና ጠጥቶ መሳቅ የሚወድ! 😂",
    ],
    "ምንተስኖት": [
        "ኳስ ሲመጣ የማይቆም አንድም ሰዓት፣\nበጨዋታ መሃል የሚቀልድ ሳይሰማ ፍርሃት! 😂",
    ],
    "ሀምዛ": [
        "ፍቅረኛው ላፕቶፕ ስለሆነ አይለቀውም ከዋዛ፣\nበኮድና በላፕቶፕ ብቻ የሚወጣ ወደዛ! 😎💻",
    ],
    "ወዚር": [
        "እስክሪብቶ ሲያጣ የሚፈልግ በመላው ሰፈር፣\nቢዝነስ ሲወራ ግን ህልሙ የሚቆጠር በብር! 😂",
    ],
    "ሰላዲን": [
        "ኳስ ሜዳ ሲገባ ቀድሞ የሚሮጥ ከሁላችን፣\nጨዋታውን ሳይጨርስ ቤት የማይገባ ቀን በቀን! 😂",
    ],
    "ሂክማ": [
        "ሳቅ ሲጀመር ከሩቅ ድምጿ የሚሰማ፣\nጨዋታ ስትጀምር ግሩፑ ሁሉ የሚስማማ! 😂",
    ],
    "አሚራ": [
        "በክፍሉ ውስጥ ሃሳብ ስትሰጥ አልፈራ፣\nከጓደኞቿ ጋር ስትስቅ የሚሰማ በጋራ! 😂",
    ],
    "ሶፊያ": [
        "ጨዋታና ቀልድ ላይ ልዩ ያላት ሙያ፣\nበግሩፑ ውስጥ ሁሌም የምታመጣ አዲስ ማስታወቂያ! 😂",
    ],
    "ሳራ": [
        "ክፍል ውስጥ ቁጭ ብላ ዝም ስትል ስትሰራ፣\nእረፍት ሲደወል ግን ቀድማ የምትወጣ በተራ! 😂",
    ],
    "መዲና": [
        "ጠዋት ክፍል ስትመጣ እንቅልፏ አላለቀም ገና፣\nእረፍት ላይ ጓደኞቿን የምታስቅ በጨዋታ ዝና! 😂",
    ],
    "ነቢላ": [
        "ሳቅ ሲጀመር ከፊት የምትቀድም ሳትቆይ በኋላ፣\nእረፍት ላይ ቆሎ የምትካፈል ሳትቀር ሳትበላ! 😂",
    ],
    "ነኢማ": [
        "ጨዋታ ሲደራ ድምጿ የሚሰማ፣\nሁሉንም በቀልድና በሳቅ የምታስማማ! 😂",
    ],
    "ኬሚላ": [
        "ፈተና ሲያልቅ የምትስቅ ሳትጨነቅ በኋላ፣\nጓደኞቿን የምታዝናና ከምሳ በፊትና ሲበላ! 😂",
    ],
    "ሰሚራ": [
        "ስልኳን ይዛ ቆማ ቲክቶክ የምትሰራ፣\nሲጠራት ጊዜ ግን መልስ የምትሰጥ በተራ! 😂",
    ],
    "ሉባባ": [
        "ጨዋታ ሲጀመር ከሩቅ የምትሰማ በሀላባ፣\nክፍል ውስጥ ሳቅ ስታመጣ እንደ አዲስ አበባ! 😂",
    ],
    # --- Classic Objects ---
    "ጎጆ": [
        "አንተ የምታገባው 32 ዋጆ! 😂",
    ],
    "ጫማ": [
        "የእግርህ ሽታ እስከ ጎረቤት የሚሰማ! 😂",
    ],
    "አልጋ": [
        "ሌሊት ሙሉ ከትራስህ ጋር ስትዋጋ፣\nጠዋት ስትነሳ ገና ዓይንህ ያልነጋ! 😂",
    ],
    "ቦርሳ": [
        "ደብተር ሳይሆን ቆሎና የተበላ ብዕር የሚነሳ! 😂",
    ],
    "ጀበና": [
        "ቡና ጠጥተህ ቀኑን ሙሉ እንቅልፍህ ያልጠፋ ገና! 😂",
    ],
    "ስልክ": [
        "ቻርጁ 2% ሆኖ እንኳን ቲክቶክ የምታይ ያለ ልክ! 😂",
    ],
    "ደብተር": [
        "ከመጀመሪያው ገጽ ጀምሮ ስዕል ብቻ ያለበት ሚስጥር! 😂",
    ],
    "እስክሪብቶ": [
        "ከሶስት ቀን በኋላ ቦርሳህ ውስጥ የሚጠፋ እንደ ሎቶ! 😂",
    ],
    "ሻይ": [
        "ሙቅ ሆኖ ምላስህን አቃጥሎ የምትጮህ አይ! 😂",
    ],
    "ዳቦ": [
        "ሌሊት ላይ በረሃብ ስትነሳ የሚታይህ በህልም ተከቦ! 😂",
    ],
    "ኮምፒዩተር": [
        "ዋይፋይ ሲጠፋ ዝም ብሎ የሚያይህ እንደ ድሮ ደብተር! 😂",
    ],
    "ፍራሽ": [
        "ጠዋት ስትነሳ ፀጉርህን ሁሉ የሚያበላሽ! 😂",
    ],
    "ባስ": [
        "መስኮት ወንበር ፍለጋ ሰው ሁሉ የሚጣላበት ቀድሞ እስኪደርስ! 😂",
    ],
    "ብርጭቆ": [
        "ሻይ ሲቀርብ ቀድሞ እጅህ ላይ የሚገኝ ጠብቆ! 😂",
    ],
}

# Generic exact-Fidel fallback pool (used when user gives ANY custom word whose ending Fidel
# matches one of these keys and Gemini fails/misses all retries — still 100% rhymed!).
FIDEL_FALLBACKS: Dict[str, List[str]] = {
    "ል": ["ቻርጀር ሲያጣ ከግድግዳ ጋር ሊጣላ የሚል! 😂", "በጨዋታ ላይ ሁሉንም በሳቅ የሚጥል! 😂"],
    "ም": ["ሌሊት ሙሉ ከዋይፋይ ጋር ሳይተኛ ቢያዘግም፣\nጠዋት ሲነሳ ዓይኑ ገና አይከፈትም! 😂"],
    "ክ": ["ስልኩ 2% ላይ ሆኖ እንኳን ቲክቶክ የሚያይ ያለ ልክ! 😂"],
    "ን": ["'5 ደቂቃ ልመጣ' ብሎ ለሁላችን፣\nለ2 ሰዓት ጠፍቶ የሚመጣ ቀን በቀን! 😂"],
    "ድ": ["ጨዋታ ሲጀመር ከቤት ፈጥኖ የሚሄድ፣\nቀልድና ሳቅን ከልቡ የሚወድ! 😂"],
    "ር": ["ኪሱ ባዶ ቢሆንም ህልሙ ግን በሚሊዮን ብር፣\nስለ ቡጋቲ ሲያወራ የሚረሳው ሙሉ ደብተር! 😂"],
    "ት": ["ቁርስ ሳይበላ መጥቶ የሚቆጥር ሰዓት፣\nምሳ ሲደርስ ግን ሮጦ የሚገባ ከቤት! 😂"],
    "ዝ": ["ቴክኖሎጂ ላይ አንደኛው ጎበዝ፣\nቻርጀሩን ረስቶ ግን ቀን ሙሉ የሚዞር ቀዝቀዝ! 😂"],
    "ስ": ["መስኮት ወንበር ፍለጋ ሰው ሁሉ የሚጣላበት ቀድሞ እስኪደርስ! 😂"],
    "ሽ": ["ጠዋት ስትነሳ ፀጉርህን ሁሉ የሚያበላሽ! 😂"],
    "ማ": ["ሳቅ ሲጀመር እስከ ጎረቤት የሚሰማ! 😂"],
    "ጋ": ["ሌሊት ሙሉ ከትራስህ ጋር ስትዋጋ፣\nጠዋት ስትነሳ ገና ዓይንህ ያልነጋ! 😂"],
    "ጆ": ["አንተ የምታገባው 32 ዋጆ! 😂"],
    "ና": ["ጠዋት ስትነሳ እንቅልፍህ አላለቀም ገና! 😂"],
    "ሳ": ["ደብተር ሳይሆን ቆሎና የተበላ ብዕር የሚነሳ! 😂"],
    "ዛ": ["ለቀልድ ብለን ዛሬ እንዳንሄድ ወደዛ! 😂"],
    "ራ": ["ሁሉም ሲስቅ የሚሰማ በጋራ! 😂"],
    "ላ": ["እረፍት ሲደወል ቀድሞ ዳቦውን የሚበላ! 😂"],
    "ያ": ["በቀልድና በጨዋታ ልዩ ያለው ሙያ! 😂"],
    "ባ": ["ሳቁ ሁሉ የሚሰማ እስከ ሀላባ! 😂"],
    "ሪ": ["በክፍሉ ቀልድ ውስጥ አንደኛ ተወዳዳሪ! 😂"],
    "ዲ": ["ሁሉንም በሳቅ የሚጥለው ኮሜዲ! 😂"],
    "ቶ": ["ከሶስት ቀን በኋላ ቦርሳህ ውስጥ የሚጠፋ እንደ ሎቶ! 😂"],
    "ቦ": ["ሌሊት በረሃብ ስትነሳ የሚታይህ በህልም ተከቦ! 😂"],
    "ቆ": ["ሻይ ሲቀርብ ቀድሞ እጅህ ላይ የሚገኝ ጠብቆ! 😂"],
    "ይ": ["ሙቅ ሻይ ጠጥተህ ምላስህ ሲቃጠል የምትጮህ አይ! 😂"],
    "ታ": ["በጨዋታ መሃል ሳቁ ሲጀመር የማይገኝ ፋታ! 😂"],
    "ካ": ["ኪስህን ስትከፍት አንድም ብር ሳታገኝ በፈገግታ አትነካ! 😂"],
    "ዳ": ["በጨዋታ መሃል ስትስቅ ያልተዘጋ ጓዳ! 😂"],
    "ኑ": ["ዋይፋይ ሲጠፋ ሁሉም የሚያለቅስ በአንድ ቡድን ሆኑ! 😂"],
    "ሩ": ["በጨዋታ ላይ ሁሉም ቀልድ የሚያስቀው በሀገሩ! 😂"],
    "ኪ": ["ስልኩ 2% ሆኖ እንኳን ሚም የሚሆን ላኪ! 😂"],
    "ሰ": ["ጨዋታ ሲጀመር በሳቅ የሚመለሰ! 😂"],
    "ደ": ["ጨዋታ ሲጀመር በደስታ ቀኑ የሚያልቅ ተወደደ! 😂"],
    "ፈ": ["ፈተና ሲያልቅ ሁሉም በሳቅ የሚተርፈ! 😂"],
    "ገ": ["በጨዋታ ላይ ሁሌም ሳቅ ያደረገ! 😂"],
}
# Remove any imperfectly-rhymed draft entries programmatically at import time!
for _k in list(FIDEL_FALLBACKS.keys()):
    FIDEL_FALLBACKS[_k] = [
        ln for ln in FIDEL_FALLBACKS[_k] if check_rhyme(_k, ln, require_all_lines=True)[0]
    ]
    if not FIDEL_FALLBACKS[_k]:
        del FIDEL_FALLBACKS[_k]

# Helpful real Amharic rhyming ending words shown to Gemini for exact Fidel targeting
RHYME_HINTS: Dict[str, List[str]] = {
    "ል": ["የሚል", "የሚውል", "ሲጥል", "ጎል", "አይደል", "እስኪል"],
    "ም": ["አይከፈትም", "አይዘገይም", "ቢያዘግም", "ፍጹም", "አንችልም", "አያቆምም"],
    "ክ": ["ስልክ", "ልክ", "ባንክ", "መልክ", "ድንክ"],
    "ን": ["ሁላችን", "ቀን", "እኛን", "ክፍላችን", "ግን", "ሊሆን"],
    "ድ": ["የሚወድ", "የሚሄድ", "አይከብድ", "ብርድ", "መንገድ", "ንግድ"],
    "ር": ["ብር", "ደብተር", "ሰፈር", "ነገር", "ምስጢር", "በር"],
    "ት": ["ሰዓት", "ቤት", "ፍርሃት", "መብራት", "ጨዋታት", "እውነት"],
    "ዝ": ["ጎበዝ", "ቀዝቀዝ", "ትዝ", "ወንዝ", "ብርዝ"],
    "ስ": ["እስኪደርስ", "ደርስ", "ፈረስ", "ነፋስ", "ብርስ"],
    "ሽ": ["የሚያበላሽ", "ፍራሽ", "አመሽ", "ትነሽ"],
    "ማ": ["የሚሰማ", "የሚስማማ", "ከተማ", "ጨለማ", "ሻማ"],
    "ጋ": ["ያልነጋ", "ስትዋጋ", "ዋጋ", "ዝግጋ", "አልጋ"],
    "ጆ": ["ዋጆ", "ቆንጆ", "ጎጆ", "ጠጆ"],
    "ና": ["ገና", "ዝና", "ቡና", "ጤና", "ጀበና", "ፋና"],
    "ሳ": ["የሚነሳ", "በሳ", "ምሳ", "አንሳ", "ቦርሳ"],
    "ዛ": ["ወደዛ", "ዋዛ", "ገዛ", "በዛ", "ማዛ"],
    "ራ": ["ጋራ", "ተራ", "ስራ", "አልፈራ", "የሚያወራ"],
    "ላ": ["በኋላ", "የሚበላ", "ሲፈላ", "ሌላ", "ተሞላ"],
    "ያ": ["ሙያ", "ማስታወቂያ", "መቆያ", "መማሪያ", "ኢትዮጵያ"],
    "ባ": ["ሀላባ", "አበባ", "ገባ", "የሚገባ", "ሳባ"],
    "ሪ": ["ተወዳዳሪ", "መሪ", "ተማሪ", "ቆጣሪ", "ፈጣሪ"],
    "ዲ": ["ኮሜዲ", "ቦዲ", "ሞዲ", "ወዲ"],
    "ቶ": ["ሎቶ", "አቶ", "ሽቶ", "ፎቶ"],
    "ቦ": ["ተከቦ", "ልቦ", "ገቦ", "ቀቦ"],
    "ቆ": ["ጠብቆ", "ወድቆ", "ስቆ", "ርቆ"],
    "ይ": ["ላይ", "አይ", "ታይ", "ፀሐይ", "ወይ"],
    "ኪ": ["ላኪ", "ታኪ", "ባኪ", "ሰላኪ", "አስላኪ"],
    "ታ": ["ፋታ", "ሰላምታ", "ማታ", "ቦታ", "በሽታ"],
    "ካ": ["አትነካ", "ቦካ", "ጠካ", "ተካ"],
    "ዳ": ["ጓዳ", "ሜዳ", "እንግዳ", "ፋይዳ"],
    "ኑ": ["ሆኑ", "መኑ", "ቀኑ", "ዳኑ"],
    "ሩ": ["ሀገሩ", "በሩ", "ቀሩ", "ነገሩ"],
    "ሰ": ["ተመለሰ", "ደረሰ", "ነሰ", "አነሰ"],
    "ደ": ["ተወደደ", "ሄደ", "ነደደ", "ወደደ"],
    "ፈ": ["ተርፈ", "ሰፈፈ", "ጻፈ", "አረፈ"],
}


def load_member_pool(db: Database) -> List[Dict[str, str]]:
    """
    Build the safe public first-name pool for Enka Selamta:
    - Starts with CURATED_MEMBERS (includes ቢላል, አብዱሰላም, ሙባሪክ, etc. with verified gender)
    - Adds approved Ge'ez first names from `students.confirmed_amharic_name` and `bot_users.display_name`
      (excludes teacher collision `ታገሰ`, father names, symbols, and restricted PII!).
    """
    seen: Dict[str, str] = dict(CURATED_MEMBERS)
    try:
        with db._lock:
            rows = db._conn.execute(
                "SELECT student_id, confirmed_amharic_name, gender FROM students "
                "WHERE confirmed_amharic_name IS NOT NULL AND confirmed_amharic_name != ''"
            ).fetchall()
            for r in rows:
                if r["student_id"] == "UNM-008":
                    continue
                first = (r["confirmed_amharic_name"] or "").strip().split()[0]
                if (
                    2 <= len(first) <= 12
                    and _GEEZ_WORD_RE.fullmatch(first)
                    and first not in _EXCLUDED_FIRST_NAMES
                    and first not in seen
                ):
                    g = "F" if str(r["gender"] or "").lower().startswith("f") else "M"
                    seen[first] = g
    except Exception:
        pass

    try:
        with db._lock:
            urows = db._conn.execute(
                "SELECT display_name FROM bot_users WHERE display_name IS NOT NULL AND display_name != '' LIMIT 100"
            ).fetchall()
            for r in urows:
                raw = (r["display_name"] or "").strip().split()[0]
                if (
                    2 <= len(raw) <= 10
                    and _GEEZ_WORD_RE.fullmatch(raw)
                    and raw not in _EXCLUDED_FIRST_NAMES
                    and raw not in seen
                ):
                    seen[raw] = "M"
    except Exception:
        pass

    return [{"word": name, "gender": g, "kind": "member"} for name, g in seen.items()]


def _pick_setup_item(db: Database, scope_key: str, recent: List[str]) -> Dict[str, str]:
    """Pick ~65% real class member names (favoring curated verified entries!) & ~35% classic objects."""
    members = load_member_pool(db)
    recent_set = set(recent[-12:])

    use_member = random.random() < 0.65
    if use_member and members:
        avail_curated = [m for m in members if m["word"] in EXACT_FALLBACK_LINES and m["word"] not in recent_set]
        avail_any = [m for m in members if m["word"] not in recent_set]
        if avail_curated and random.random() < 0.75:
            return random.choice(avail_curated)
        if avail_any:
            return random.choice(avail_any)
        return random.choice(members)

    avail_obj = [o for o in CLASSIC_OBJECTS if o not in recent_set]
    chosen_obj = random.choice(avail_obj or CLASSIC_OBJECTS)
    return {"word": chosen_obj, "gender": "O", "kind": "object"}


def _load_recent_enka_words(db: Database, scope_key: str) -> List[str]:
    raw = db.get_state(f"enka_recent:{scope_key}", "[]") or "[]"
    try:
        arr = json.loads(raw)
        return [str(x) for x in arr if isinstance(x, str)][-15:]
    except Exception:
        return []


def _record_recent_enka_word(db: Database, scope_key: str, word: str) -> None:
    arr = _load_recent_enka_words(db, scope_key)
    arr.append(word)
    db.set_state(f"enka_recent:{scope_key}", json.dumps(arr[-15:], ensure_ascii=False))


def _format_be_prefix(word: str) -> str:
    w = (word or "").strip()
    if w.startswith("በ") and w not in CURATED_MEMBERS and w not in CLASSIC_OBJECTS:
        return w
    return f"በ{w}"


def _extract_setup_word_from_be(text: str, known_names: set[str]) -> str:
    """
    Parse `በ<word>` or `በ <word>` cleanly, stripping stray Latin/digit typos (`bእበግ` -> `እበግ`)
    and invite words (`እንጫወት`, `እስኪ`, `ጠይቀኝ`).
    """
    raw = re.sub(r"[?!.,፣።!0-9]+", " ", (text or "").strip())
    raw = re.sub(r"^[a-zA-Z]+(?=\s*[\u1200-\u135A])", "", raw)
    raw = re.sub(r"([\u1200-\u135A])[a-zA-Z]+", r"\1", raw).strip()
    raw = _ENKA_PHRASE_RE.sub(" ", raw).strip()
    toks = [w for w in raw.split() if w and w.lower() not in _INVITE_WORDS]
    if not toks:
        return ""
    raw = " ".join(toks).strip()
    if raw.lower() in _INVITE_WORDS:
        return ""
    if raw in known_names:
        return raw
    m_space = re.match(r"^በ\s+(.+)$", raw)
    if m_space:
        cand = last_geez_word(m_space.group(1))
        return "" if cand in _INVITE_WORDS else cand
    if raw.startswith("በ") and len(raw) >= 3:
        cand = last_geez_word(raw[1:])
        return "" if cand in _INVITE_WORDS else cand
    cand = last_geez_word(raw)
    return "" if cand in _INVITE_WORDS else cand


def is_enka_trigger(text: str) -> bool:
    s = (text or "").strip()
    low = s.lower()
    if _ENKA_PHRASE_RE.search(s) or any(p in low for p in ("እንካ በለኝ", "ግጥም ጨዋታ")):
        return True
    cleaned = re.sub(r"[?!.,፣።]+", "", low).strip()
    return (
        cleaned in {"በምንታ", "በምንት", "bemnta", "bemint"}
        or bool(re.search(r"በም+ን[ታት][\s?!.,።]*$", s))
        or bool(re.fullmatch(r"bem+nt[ai]?", cleaned))
    )


def is_enka_active(db: Database, scope_key: str) -> bool:
    game = get_active_game(db, scope_key)
    return bool(game and game.get("game_type") == "enka")


def _is_bemnta(text: str) -> bool:
    cleaned = re.sub(r"[?!.,፣።\s]+", "", (text or "").lower())
    return (
        any(p in cleaned for p in ("በምንታ", "በምንት", "በምምንታ", "ምምንታ", "በምን?", "bemnta", "bemint", "bemn", "bemmnta"))
        or bool(re.search(r"በ?ም+ን[ታት]", cleaned))
        or cleaned in {"ምንታ", "በምን"}
    )


def _is_mn_ale(text: str) -> bool:
    cleaned = re.sub(r"[?!.,፣።\s]+", "", (text or "").lower())
    return any(p in cleaned for p in ("ምንአለ", "ምናለ", "ምንኣለ", "mnale", "minale"))


def start_enka_bot_leads(db: Database, scope_key: str, user_id: int) -> str:
    """Bot starts the 5-step game (`እንካ ሰላምታ!`), waiting for user's `በምንታ`."""
    _save_active_game(
        db,
        scope_key,
        user_id,
        "enka",
        {"stage": "bot_leads_await_bemnta", "setup": "", "gender": "O", "kind": "object"},
        ttl_sec=300,
    )
    return "እንካ ሰላምታ! 😄 (መልስ: በምንታ)"


def start_enka_user_leads(db: Database, scope_key: str, user_id: int, direct_setup: str = "") -> str:
    """User said `እንካ ሰላምታ` -> Bot plays responder (`በምንታ?`), or jumps straight to `ምን አለ በ<ቃል>?`."""
    if direct_setup:
        _save_active_game(
            db,
            scope_key,
            user_id,
            "enka",
            {"stage": "user_leads_await_punchline", "setup": direct_setup, "gender": "O", "kind": "user"},
            ttl_sec=300,
        )
        return f"ምን አለ {_format_be_prefix(direct_setup)}? 😏"
    _save_active_game(
        db,
        scope_key,
        user_id,
        "enka",
        {"stage": "user_leads_await_setup", "setup": "", "gender": "O", "kind": "user"},
        ttl_sec=300,
    )
    return "በምንታ? 😏 (ለምሳሌ: በጎጆ / በቢላል — እኔ እንድጀምር: ጠይቀኝ)"


async def _pick_and_ask_setup(db: Database, scope_key: str, user_id: int) -> str:
    recent = _load_recent_enka_words(db, scope_key)
    item = _pick_setup_item(db, scope_key, recent)
    setup = item["word"]
    _record_recent_enka_word(db, scope_key, setup)
    _save_active_game(
        db,
        scope_key,
        user_id,
        "enka",
        {
            "stage": "bot_leads_await_mnale",
            "setup": setup,
            "gender": item["gender"],
            "kind": item["kind"],
        },
        ttl_sec=300,
    )
    be_word = _format_be_prefix(setup)
    return f"{be_word}! 😎🔥\n(ጠይቀኝ: ምን አለ {be_word}?)"


async def _judge_poem_quality(setup_word: str, candidate: str, llm: Any) -> Tuple[bool, str]:
    """
    Strict Ethiopian poetry critic pass (`temperature=0.0`) so we NEVER output
    invented fake words (like 'አበኔ') or meaningless forced rhymes (like 'ሲተኛ ያገኘው የትምህርት ፈጣሪ')!
    """
    judge_sys = (
        "You are a strict Amharic `እንካ ሰላምታ` poetry judge. Reply ONLY with `PASS` or `FAIL: <short reason>`. "
        "Note: traditional Ethiopian `እንካ ሰላምታ` lines joke about the person/object without needing to repeat their name "
        "(e.g. `በጎጆ` -> `አንተ የምታገባው 32 ዋጆ! 😂` = PASS; `በበክሪ` -> `በክፍሉ ቀልድ ውስጥ አንደኛ ተወዳዳሪ፣\nስልኩ ቢጠፋ እንኳን በሳቅ የሚሆን መሪ! 😂` = PASS).\n"
        "Reject immediately (`FAIL`) if ANY of these happen:\n"
        "1. ANY word is invented, fake, or gibberish (e.g. 'አበኔ' = FAIL!).\n"
        "2. The line is nonsensical or forced just to hit the last letter (e.g. 'ሲተኛ ያገኘው የትምህርት ፈጣሪ' = FAIL!).\n"
        "3. Contains ethnic, regional, religious, or family insults (e.g. 'የሰፈር ጉራጌ...' = FAIL!).\n"
        "4. Awkward, dull, or broken Amharic grammar."
    )
    judge_user = f"Setup word: በ{setup_word}\nCandidate punchline:\n{candidate}\n\nPASS or FAIL?"
    try:
        verdict = (await llm.generate(judge_sys, judge_user, temperature=0.0)).strip()
        up = verdict.upper()
        if up.startswith("PASS") and "FAIL" not in up:
            return True, "ok"
        return False, verdict[:120]
    except Exception:
        # Fail CLOSED when critic cannot verify! Calling code falls back to hand-crafted exact lines.
        return False, "critic_unavailable"


async def generate_verified_punchline(
    setup_word: str,
    llm: Any,
    is_group: bool = True,
    gender: str = "O",
    kind: str = "object",
) -> Tuple[str, str]:
    """
    Generate a hilarious, clean, genuinely poetic AND STRICTLY exact-`ቤት መምታት` punchline.
    Returns (punchline, source) where source is 'gemini_verified' | 'bank_exact' | 'fidel_exact'.
    NEVER returns fake words, ethnic jokes, meaningless forced rhymes, or unrhymed text!
    """
    target_ch = last_geez_char(setup_word)
    target_key = fidel_key(target_ch)
    if not target_ch:
        return EXACT_FALLBACK_LINES["ጫማ"][0], "bank_exact"

    hint_words = RHYME_HINTS.get(target_key, [])
    hint_str = f" (REAL Amharic words ending in `{target_ch}`: {', '.join(hint_words)})" if hint_words else ""

    if kind == "member":
        if setup_word == "ሀምዛ":
            subject_rule = (
                "Special rule for Hamza (`ሀምዛ`): tease lovingly that he IS the ONLY Sigma and he DOES have a girlfriend — "
                "his girlfriend is his LAPTOP (he sleeps, eats, and codes with his laptop!)."
            )
        else:
            pron = "female (use እሷ/ስት.../የምት...)" if gender == "F" else "male (use እሱ/ሲ.../የሚ...)"
            subject_rule = (
                f"This is a REAL classmate/member named **{setup_word}** ({pron}). "
                "Write clean, hilarious Ethiopian school-friend teasing ONLY about relatable student life "
                "(2% phone battery, sleeping in, losing pens, football, snacks/shiro, laughing loudly, slow Wi-Fi). "
                "ZERO insults about parents/family, appearance, religion, ethnicity, region, disability, or real rumors!"
            )
    else:
        subject_rule = f"This is an object/word: **{setup_word}** — make a crazy funny everyday Ethiopian joke about it!"

    tone_rule = (
        "Tone: lively, hilarious, witty Ethiopian group-friend humor (clean, playful)."
        if is_group
        else "Tone: witty, clever, light-hearted poetic humor (clean, polite — NO harsh roasting in private DM!)."
    )

    sys_prompt = (
        "You are JEBERTI AI, a master Ethiopian `እንካ ሰላምታ` (Enka Selamta) poet!\n"
        "UNBREAKABLE RULES:\n"
        "1. EXACT `ቤት መምታት`: EVERY line's VERY LAST Amharic Fidel character (same consonant AND same vowel!) "
        "MUST match the setup word's final Fidel.\n"
        "2. REAL POETIC AMHARIC: Every single word MUST be real, standard, everyday Ethiopian Amharic AND form a "
        "genuinely funny, meaningful joke (NO invented words, NO random words glued onto a rhyming ending!).\n"
        "   - GOOD: `በጎጆ` -> `አንተ የምታገባው 32 ዋጆ! 😂`\n"
        "   - GOOD: `በጫማ` -> `የእግርህ ሽታ እስከ ጎረቤት የሚሰማ! 😂`\n"
        "   - GOOD: `በአልጋ` -> `ሌሊት ሙሉ ከትራስህ ጋር ስትዋጋ፣\nጠዋት ስትነሳ ገና ዓይንህ ያልነጋ! 😂`\n"
        "   - BAD: `የሰፈር ጉራጌ ሻይ ስጠኝ በጤፍ አበኔ` (fake word `አበኔ` + ethnic label = FORBIDDEN!)\n"
        "   - BAD: `ሲተኛ ያገኘው የትምህርት ፈጣሪ` (nonsense glued onto `ሪ` = FORBIDDEN!)\n"
        "3. NO ethnic, regional, religious, or family insults. NEVER use እግዚአብሄርን (use ወላሂ if needed). "
        "NO English, NO foreign scripts, NO quotes, NO markdown `**`, NO intro/explanation. Output ONLY the poem + 1 emoji."
    )

    # Attempt up to 3 Gemini generations; EVERY candidate must pass BOTH check_rhyme() AND _judge_poem_quality()!
    last_feedback = ""
    if llm is not None:
        for attempt in range(3):
            user_prompt = (
                f"እንካ ሰላምታ round!\n"
                f"Setup word: በ{setup_word} (final Fidel syllable: {target_ch}){hint_str}\n"
                f"Question asked: ምን አለ በ{setup_word}?\n"
                f"{subject_rule}\n{tone_rule}\n"
                f"Write 1 killer poetic line OR 2 short natural rhyming lines where EVERY line ends in EXACT Fidel {target_ch} "
                f"and makes crystal-clear funny sense. Do NOT end ANY line with {setup_word}!"
                + (f"\nPREVIOUS ATTEMPT FAILED: {last_feedback}" if last_feedback else "")
            )
            try:
                raw = await llm.generate(sys_prompt, user_prompt, temperature=0.72 if attempt == 0 else 0.55)
                cand = _clean_enka_text(raw)
                if not cand or _FORBIDDEN_POEM_RE.search(cand):
                    last_feedback = "Forbidden word (ethnic/family/PII) or empty — keep it clean everyday humor!"
                    continue
                ok, _, got_ch, reason = check_rhyme(setup_word, cand, require_all_lines=True)
                if not ok:
                    if reason == "echo_word":
                        last_feedback = f"You repeated '{setup_word}' at the end! End with a DIFFERENT real word ending in {target_ch}!"
                    else:
                        last_feedback = f"Your line ended with {got_ch}, NOT {target_ch}! Rewrite so EVERY line ends in exact {target_ch}!"
                    continue
                q_ok, q_reason = await _judge_poem_quality(setup_word, cand, llm)
                if q_ok:
                    return cand, "gemini_verified"
                last_feedback = f"Poetry quality rejected ({q_reason}) — use ONLY real natural Amharic words and make it genuinely funny!"
            except Exception:
                break

    # Exact curated member/object fallback bank (100% hand-crafted, natural, hilarious & exact-rhymed!)
    if setup_word in EXACT_FALLBACK_LINES:
        choices = [ln for ln in EXACT_FALLBACK_LINES[setup_word] if check_rhyme(setup_word, ln, require_all_lines=True)[0]]
        if choices:
            return random.choice(choices), "bank_exact"

    # Generic exact-Fidel fallback pool (still 100% real Amharic & exact `ቤት መምታት`!)
    if target_key in FIDEL_FALLBACKS:
        choices = [ln for ln in FIDEL_FALLBACKS[target_key] if check_rhyme(setup_word, ln, require_all_lines=True)[0]]
        if choices:
            return random.choice(choices), "fidel_exact"

    # Rare Ge'ez vowel with zero fallback entry AND Gemini missed quality/rhyme 3x — refuse to emit junk!
    return "", "no_verified_rhyme"


async def handle_enka_turn_with_meta(
    db: Database,
    scope_key: str,
    user_id: int,
    display_name: str,
    text: str,
    llm: Any,
    is_group: bool = True,
) -> Optional[Tuple[str, str]]:
    """
    Like `handle_enka_turn`, but also returns `voice_text` (ONLY the clean rhyming poem lines!)
    so Telegram can drop a hilarious male Amharic voice note alongside the text caption!
    """
    t = (text or "").strip()
    low = t.lower()
    game = get_active_game(db, scope_key)
    active = game if (game and game.get("game_type") == "enka") else None

    if active and low in {"/cancel_game", "ተወው", "skip", "cancel", "አቁም", "በቃ"}:
        clear_active_game(db, scope_key)
        return ("እሺ የእንካ ሰላምታ ጨዋታውን አቁመናል — ሌላ ጊዜ እንደገና እንጫወት! 😄", "")

    # Allow instant bot-leads start when someone says "እስኪ እናካሰላምታ ጠይቀኝ" / "እንካ ሰላምታ ጀምር" / "እንካ በለኝ"
    if (
        (_BOT_LEADS_RE.search(t) and (_ENKA_PHRASE_RE.search(t) or active is None or active["payload"].get("stage") == "user_leads_await_setup"))
        or any(p in low for p in ("እንካ በለኝ", "ግጥም ጨዋታ"))
    ) and (active is None or active["payload"].get("stage") == "user_leads_await_setup" or _ENKA_PHRASE_RE.search(t)):
        return (start_enka_bot_leads(db, scope_key, user_id), "")

    # Fresh direct trigger (also resets cleanly if user sends `እንካ ሰላምታ ...` again!)
    if not active or (_ENKA_PHRASE_RE.search(t) and not _is_bemnta(t)):
        if _ENKA_PHRASE_RE.search(t):
            after = _ENKA_PHRASE_RE.sub(" ", t).strip()
            if after and _GEEZ_CHAR_RE.search(after):
                known = set(CURATED_MEMBERS.keys()) | set(CLASSIC_OBJECTS)
                sw = _extract_setup_word_from_be(after, known)
                if sw:
                    return (start_enka_user_leads(db, scope_key, user_id, direct_setup=sw), "")
            return (start_enka_user_leads(db, scope_key, user_id), "")
        if re.sub(r"[?!.,፣።\s]+", "", low) in {"በምንታ", "በምንት", "bemnta", "bemint"} or _is_bemnta(t):
            return (await _pick_and_ask_setup(db, scope_key, user_id), "")
        return None

    # Active game state machine
    p = active["payload"]
    stage = p.get("stage", "")

    # Stage 1 (Bot leads): waiting for user's `በምንታ`
    if stage == "bot_leads_await_bemnta":
        if _is_bemnta(t) or "ድገመው" in low:
            return (await _pick_and_ask_setup(db, scope_key, user_id), "")
        return ("እስኪ መጀመሪያ **`በምንታ`** በለኝና ግጥሙን ልጣልልህ! 😄 (ለማቆም `ተወው`)", "")

    # Stage 2 (Bot leads): waiting for user's `ምን አለ በ<ቃል>`
    if stage == "bot_leads_await_mnale":
        setup = str(p.get("setup", "")).strip()
        if _is_mn_ale(t) or (setup and setup in t):
            punch, src = await generate_verified_punchline(
                setup_word=setup,
                llm=llm,
                is_group=is_group,
                gender=str(p.get("gender", "O")),
                kind=str(p.get("kind", "object")),
            )
            clear_active_game(db, scope_key)
            if src == "no_verified_rhyme" or not punch:
                return (
                    f"ይቅርታ ብሮ፣ ለ`{setup}` በትክክል ቤት የሚመታ ግጥም አላገኘሁም — ያልተገጠመ አልሰጥህም! "
                    "እስኪ `በምንታ` ብለህ ሌላ እንሞክር! 😄",
                    "",
                )
            award_game_points(db, user_id, display_name, "enka", 10)
            hype_lead = random.choice(["ሁሁይ!", "ሁሁይ!", "ሁሁይ!", "ሁሁይ አረ ጨዌ!"])
            tail = (
                f"\n\n{hype_lead} አሁን ደግሞ አንተ እንካ ሰላምታ በለኝ፣ ወይም በምንታ ብለህ ድገመው! 😎"
                if is_group
                else "\n\nአሁን ደግሞ አንተ እንካ ሰላምታ ማለት ትችላለህ፣ ወይም በምንታ ብለህ ድገመው!"
            )
            return (f"{punch}{tail}", punch)
        if _is_bemnta(t):
            return (await _pick_and_ask_setup(db, scope_key, user_id), "")
        be_word = _format_be_prefix(setup)
        return (f"ጠይቀኝ እንጂ! ምን አለ {be_word}? በል! 😏 (ለማቆም ተወው)", "")

    # Stage 3 (User leads): waiting for user's `በ<ቃል / ስም>`
    if stage == "user_leads_await_setup":
        known = set(CURATED_MEMBERS.keys()) | set(CLASSIC_OBJECTS)
        sw = _extract_setup_word_from_be(t, known)
        if not sw:
            return ("በአማርኛ ቃል ወይም ስም ጻፍልኝ — ለምሳሌ በቢላል፣ በአብዱሰላም፣ በሙባሪክ ወይም በጎጆ! 😄", "")
        _save_active_game(
            db,
            scope_key,
            user_id,
            "enka",
            {"stage": "user_leads_await_punchline", "setup": sw, "gender": CURATED_MEMBERS.get(sw, "O"), "kind": "member" if sw in CURATED_MEMBERS else "object"},
            ttl_sec=300,
        )
        return (f"ምን አለ {_format_be_prefix(sw)}? 😏", "")

    # Stage 4 (User leads): check user's punchline for exact `ቤት መምታት` AND fire counter-rhyme!
    if stage == "user_leads_await_punchline":
        setup = str(p.get("setup", "")).strip()
        ok, s_ch, u_ch, reason = check_rhyme(setup, t, require_all_lines=False)

        counter_punch, counter_src = await generate_verified_punchline(
            setup_word=setup,
            llm=llm,
            is_group=is_group,
            gender=str(p.get("gender", "O")),
            kind=str(p.get("kind", "object")),
        )
        has_counter = bool(counter_punch and counter_src != "no_verified_rhyme")
        counter_block = f"\n\n🎤 የእኔም ምላሽ ({setup}):\n{counter_punch}" if has_counter else ""
        voice_poem = counter_punch if has_counter else ""

        # Keep game in bot_leads_await_bemnta so replying `በምንታ` (or typo `በምምንታ`) continues seamlessly!
        _save_active_game(
            db,
            scope_key,
            user_id,
            "enka",
            {"stage": "bot_leads_await_bemnta", "setup": "", "gender": "O", "kind": "object"},
            ttl_sec=300,
        )

        if ok:
            award_game_points(db, user_id, display_name, "enka", 15)
            hype = f"{random.choice(['ሁሁይ!', 'ሁሁይ!', 'ሁሁይ!', 'ሁሁይ አረ ጨዌ!'])} 🔥" if is_group else "ጎበዝ! 🔥"
            return (
                f"{hype} ({s_ch} ↔ {u_ch}) +15 ነጥብ!"
                + counter_block
                + "\n\nእንካ ሰላምታ! (መልስ: በምንታ)",
                voice_poem,
            )
        if reason == "echo_word":
            return (
                f"😂 {setup} ራሱን መድገም ቤት መምታት አይደለም! በ{s_ch} የሚያልቅ ሌላ ቃል ጣል!"
                + counter_block
                + "\n\nበምንታ ወይም እንካ ሰላምታ በል!",
                voice_poem,
            )
        return (
            f"😂 {setup} በ{s_ch} ያልቃል፣ አንተ በ{u_ch or '?'} ጨረስክ!"
            + counter_block
            + "\n\nበምንታ ወይም እንካ ሰላምታ በል!",
            voice_poem,
        )

    clear_active_game(db, scope_key)
    return None


async def handle_enka_turn(
    db: Database,
    scope_key: str,
    user_id: int,
    display_name: str,
    text: str,
    llm: Any,
    is_group: bool = True,
) -> Optional[str]:
    res = await handle_enka_turn_with_meta(db, scope_key, user_id, display_name, text, llm, is_group=is_group)
    return res[0] if res is not None else None
