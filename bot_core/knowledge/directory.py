"""
JEBERTI AI — Part 3 Student & Teacher Directory, Disambiguation & Privacy Gate

Strict rules enforced:
- NEVER exposes Fayda IDs, mothers' names, or handwritten 6-digit codes to ordinary users or Gemini.
- NEVER exposes RESTRICTED_SENSITIVE_MINOR profile notes in public group outputs.
- Distinguishes students from teachers in every search result.
- Strictly separates Tagese A (General Science / Grade 8 monitor) and Tagese B (ICT / Computer).
- Keeps Salama (TCH-009) and Salamawit (TCH-010) unmerged until verified.
- Never invents missing talents, biographies, or employment statuses.
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List, Optional

from bot_core.database.db import Database

_RESTRICTED_PII_RX = re.compile(
    r"(fayda|ፋይዳ|national\s*id|ናሽናል|"
    r"mother'?s?\s*name|የእናት|እናቱ\s*ስም|እናቷ\s*ስም|እናት\s*ስም|"
    r"father'?s?\s*name|የአባት|የአባቱ|የአባቷ|አባቱ\s*ስም|አባቷ\s*ስም|አባት\s*ስም|dad'?s?\s*name|"
    r"parent'?s?\s*name|የወላጅ\s*ስም|"
    r"who\s+is\s+(?:his|her)\s+(?:mother|father|dad|mom)|son\s+of\s+who|daughter\s+of\s+who)",
    re.IGNORECASE,
)

_TEACHER_TAGESE_SCI_RX = re.compile(r"(science|ሳይንስ|ጀነራል|monitor|ሞኒተር|ተጠሪ|biology|chemistry|physics|tagese\s*a)", re.IGNORECASE)
_TEACHER_TAGESE_ICT_RX = re.compile(r"(ict|computer|ኮምፒዩተር|ኮምፒተር|it\b|tech|ቴክኖሎጂ|software|hardware|tagese\s*b|ቁጥር\s*2)", re.IGNORECASE)
# Exact teacher-role & unambiguous teacher-name cues (NO bare 'ሰላም' inside 'አብዱሰላም'!)
_TEACHER_ROLE_CUE_RX = re.compile(
    r"(teacher|መምህር|መምህርት|አስተማሪ|ustaz|ኡስታዝ|director|ዳይሬክተር|who\s+teaches|ማን\s*ነው\s*የሚያስተምረው|"
    r"ማነው\s*ሚያስተምረው|ጀነራል\s*አስተማሪ|ጀነራል\s*ሳይንስ)",
    re.IGNORECASE,
)
_TEACHER_NAME_TOKEN_RX = re.compile(
    r"(?:^|[\s?!.,፣።:/\-()])("
    r"tagese|ታገሰ|ashagre|አሻግሬ|ejigayehu|እጅጋየሁ|እጃየሁ|allemitu|አለሚቱ|"
    r"bogalech|ቦጋለች|mengistu|መንግስቱ|abiyote|አብዮት|abdulatif|አብዱለጢፍ|"
    r"salama|salamawit|ሰላማዊት|"
    r"getaneh|getahun|ጌታነህ|ጌታሁን|wagaie|ዋጋዬ|meryem|መርየም|abubeker|አቡበከር|"
    r"alambro|አላምብሮ|አላምሮ|sultan|ሱልጣን|elfenesh|እልፍነሽ|"
    r"beyene|በየነ|aklilu|አክሊሉ|abdurehman|አብዱረህማን|"
    r"zamzam|ዘምዘም|abera|አበራ|beletech|በለጠች|demekech|ደመቀች"
    r")(?:$|[\s?!.,፣።:/\-()])",
    re.IGNORECASE,
)
_SALAM_EXACT_TOKEN_RX = re.compile(r"(?:^|[\s?!.,፣።:/\-()])ሰላም(?:$|[\s?!.,፣።:/\-()])")

# Lightweight Amharic Ge'ez -> phonetic Latin transliteration (covers all 68 roster names & typos!)
_GEEZ_BASE = {
    0x1200: "h", 0x1208: "l", 0x1210: "h", 0x1218: "m", 0x1220: "s", 0x1228: "r",
    0x1230: "s", 0x1238: "sh", 0x1240: "q", 0x1260: "b", 0x1268: "v", 0x1270: "t",
    0x1278: "ch", 0x1280: "h", 0x1290: "n", 0x1298: "ny", 0x12A0: "a", 0x12A8: "k",
    0x12B8: "h", 0x12C8: "w", 0x12D0: "a", 0x12D8: "z", 0x12E0: "zh", 0x12E8: "y",
    0x12F0: "d", 0x1300: "j", 0x1308: "g", 0x1320: "t", 0x1328: "ch", 0x1330: "p",
    0x1338: "ts", 0x1340: "ts", 0x1348: "f", 0x1350: "p",
}
_GEEZ_VOWELS = ["e", "u", "i", "a", "e", "", "o"]
_STUDENT_STOPWORDS = {
    # Amharic question/filler words
    "ማናት", "ማነች", "ማነው", "ማን", "ናት", "ነው", "እስኪ", "እስቲ", "ንገረኝ", "ስለ", "ስለተማሪ",
    "ተማሪ", "ታውቃለህ", "ታውቃለሽ", "ታውቀዋለህ", "ታውቃታለህ", "አታውቅም", "አታውቃትም",
    "አውቀዋለሁ", "ችሎታ", "በፕሮግራሙ", "ፕሮግራሙ", "ተሳታፊ", "ሁሉ", "ውስጥ", "አብሮ",
    "ስንት", "ስንተ", "አለ", "አሉ", "እናንተ", "እኛ", "ክፍል", "እዚህ", "ግሩፕ", "ላይ", "የሚባል",
    "ሚባል", "የምትባል", "ምትባል", "ልጅ", "ልጄ", "ልጆች", "ወይ", "ነገር", "እንዴ", "ነህ", "አንተ", "የቱ",
    "ስም", "ስሙ", "ስሟ", "አላወከውም",
    # Common Amharic question/chat words (NEVER fuzzy-match student/father names like 'MUNDINO'!)
    "ምንድነው", "ምንድናው", "ምንድነህ", "ምነድነህ", "ምንድን", "ምን", "ትርጉሙ", "ትርጉም",
    "በምንታ", "በምምንታ", "በምምምንታ", "በምንት", "ምንታ", "ምምንታ", "እንካ", "ሰላምታ",
    "ምናሰያው", "ሚልሻ", "የሚልሻ", "ከፍለዋል", "ከፍሏል", "ከፍላለች", "የከፈሉ", "የከፈለ",
    "ሀላብኛ", "ሀላባ", "ፒዛ", "ሚሊየን", "ወዘተ", "ብሩኮ", "እሱም", "ትንሽ", "አረ", "ኧረ",
    "ዱቄቱ", "አህያ", "ጀዝባ", "ደደብ", "አኛ", "እኔ", "አኔ",
    # English question/filler/chat words (NEVER match internal FTS review notes!)
    "who", "is", "tell", "me", "about", "student", "students", "talent", "of", "the", "what",
    "he", "she", "bro", "do", "you", "know", "him", "her", "abou", "are", "does",
    "participate", "participating", "in", "program", "farewell", "trip", "how", "many",
    "named", "called", "class", "our", "your", "group", "there", "here", "one", "this",
    "not", "no", "yes", "nah", "yep", "yup", "ok", "okay", "lol", "lmao", "idk", "pls",
    "hey", "hi", "bye", "good", "bad", "true", "false", "fake", "real", "nice", "cool",
    "stop", "wait", "why", "when", "where", "can", "will", "just", "but", "and", "for",
    "with", "from", "that", "all", "yet", "now", "out", "off", "got", "get", "let", "say",
    # Latin-script Amharic (transliteration) question/filler words!
    "eski", "esti", "mibal", "yemibal", "mibalun", "yemitbal", "mitbal", "temari", "temariw",
    "tawqaleh", "tawkaleh", "tawqalech", "tawqealeh", "tawqewaleh", "tawkataleh", "atawqim",
    "atawkewm", "atawkim", "manew", "manat", "manech", "ngeregn", "negeregn", "sile",
    "sint", "snt", "ale", "alu", "kifil", "kifl", "enant", "enante", "egna", "ezih",
    "lij", "lj", "yehone", "new", "neh", "ante", "wust", "lay", "sim", "simu",
    "bemnta", "bemint", "bementa", "bemmnta", "enka", "selamta",
}


def _amharic_to_latin(text: str) -> str:
    """Convert Amharic Ge'ez characters into normalized phonetic Latin for fast cross-script student matching."""
    out: List[str] = []
    for ch in text or "":
        cp = ord(ch)
        if 0x1200 <= cp <= 0x1357:
            base = (cp // 8) * 8
            order = cp - base
            cons = _GEEZ_BASE.get(base, "")
            if cons and order < 7:
                vow = _GEEZ_VOWELS[order]
                # Standalone vowel carriers (አ/ዓ family: 1st order አ = 'a', not 'e'!)
                if cons == "a":
                    out.append("a" if order == 0 else (vow if vow else "a"))
                else:
                    out.append(cons + vow)
                continue
        out.append(ch.lower())
    return "".join(out)


def _phonetic_key(s: str) -> str:
    """Collapse common Ethiopian spelling variants (h/k/i/e/u/double letters) for fast typo-tolerant matching."""
    lat = _amharic_to_latin(s)
    lat = re.sub(r"[^a-z\s]", " ", lat.lower())
    lat = lat.replace("ph", "f").replace("th", "t").replace("kh", "h").replace("eb", "ib")
    lat = re.sub(r"(.)\1+", r"\1", lat)
    return re.sub(r"\s+", " ", lat).strip()


def _consonant_skeleton(s: str) -> str:
    """Extract consonant skeleton (handles 'ሂካማ' -> 'hkm' == 'HIKMA' -> 'hkm', 'ኑርሰፋ' -> 'nrsf' == 'NURSEFA'!)."""
    return re.sub(r"[aeiouy]", "", _phonetic_key(s))


def _strip_student_query_words(raw: str) -> str:
    toks = [t.strip("?!.,፣።:;()\"'") for t in (raw or "").split()]
    kept: List[str] = []
    for t in toks:
        if (
            not t
            or t.lower() in _STUDENT_STOPWORDS
            or t in _STUDENT_STOPWORDS
            or re.fullmatch(r"በም+ን[ታት]", t)
            or re.fullmatch(r"bem+nt[ai]?", t.lower())
        ):
            continue
        # Strip trailing Amharic accusative suffix -ን / -ዬን (e.g. 'ባህረዲንን' -> 'ባህረዲን', 'ኑርዬን' -> 'ኑርዬ')
        if len(t) >= 4 and t.endswith("ን") and any("\u1200" <= ch <= "\u137f" for ch in t):
            kept.append(t[:-1])
        else:
            kept.append(t)
    return " ".join(kept).strip()


def has_specific_teacher_name(text: str) -> bool:
    """True only when a specific Aljeberti teacher is named (e.g. 'Tagese', 'Ashagre', 'Salama')."""
    t = (text or "").strip()
    if not t:
        return False
    if _TEACHER_NAME_TOKEN_RX.search(t):
        return True
    if _SALAM_EXACT_TOKEN_RX.search(t) and re.search(r"(math|ሂሳብ|ማቲማቲክስ|teach|subject)", t, re.IGNORECASE):
        return True
    return False


def has_teacher_signal(text: str) -> bool:
    """
    Strictly detect teacher queries using whole-token boundaries.
    CRITICAL: 'አብዱሰላም' (student name) and plain greeting 'ሰላም' MUST NEVER match teacher 'Salama'!
    """
    t = (text or "").strip()
    if not t:
        return False
    if _TEACHER_ROLE_CUE_RX.search(t):
        return True
    return has_specific_teacher_name(t)


def is_restricted_student_pii_request(text: str) -> bool:
    """Detect requests asking for restricted student registration fields (Fayda ID / mother's name)."""
    return bool(_RESTRICTED_PII_RX.search(text or ""))


def restricted_pii_refusal(lang: str = "amharic") -> str:
    if lang == "english":
        return (
            "I cannot share private student or parent information such as Fayda IDs, mothers' names, or fathers' private details. "
            "Access is strictly limited to authorized school administrators."
        )
    return (
        "ይቅርታ፣ የግል የተማሪ ወይም የወላጅ መረጃዎችን (እንደ ፋይዳ ቁጥር፣ የእናት ወይም የአባት የግል መረጃ) "
        "ማጋራት አልችልም። ይህ መረጃ ለተፈቀደላቸው አስተዳዳሪዎች ብቻ የተገደበ ነው።"
    )


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_*.,/]+", " ", (s or "").lower()).strip()


def _safe_fts_query(raw: str) -> str:
    tokens = [re.sub(r'["\'()*^:+]', "", t) for t in raw.split() if len(t.strip()) >= 2]
    return " OR ".join(f'"{t}"' for t in tokens[:6])


def _format_teacher(row: Dict[str, Any], subjects: List[str], lang: str = "amharic") -> str:
    emp_label = {
        "CURRENT": "አሁን ያለ" if lang != "english" else "Current",
        "FORMER": "የቀድሞ መምህር" if lang != "english" else "Former teacher",
        "ON_LEAVE": "በእረፍት ላይ" if lang != "english" else "On leave",
        "UNKNOWN": "ያልተረጋገጠ" if lang != "english" else "Employment status unknown",
    }.get(row.get("employment_status", "UNKNOWN"), "UNKNOWN")

    title = row["display_name"]
    if row.get("amharic_name"):
        title = f"{row['amharic_name']} ({row['display_name']})"
    subj_line = ", ".join(subjects) if subjects else ("አልተገለጸም" if lang != "english" else "Not specified")
    lines = [
        f"👨‍🏫 መምህር: {title}" if lang != "english" else f"👨‍🏫 Teacher: {title}",
        f"• ኃላፊነት/ትምህርት: {subj_line}" if lang != "english" else f"• Subject/Role: {subj_line}",
        f"• ሁኔታ: {emp_label}" if lang != "english" else f"• Status: {emp_label}",
    ]
    if row.get("public_notes"):
        lines.append(f"• መረጃ: {row['public_notes']}" if lang != "english" else f"• Notes: {row['public_notes']}")
    if row.get("verification_status") in {"NEEDS_VERIFICATION", "POEM_ONLY", "UNVERIFIED"}:
        lines.append(
            "⚠️ ማሳሰቢያ: ይህ መረጃ ተጨማሪ ማረጋገጫ ያስፈልገዋል።"
            if lang != "english"
            else "⚠️ Note: Some details for this teacher still require verification."
        )
    return "\n".join(lines)


def _fetch_teacher_with_subjects(db: Database, teacher_id: str) -> Optional[Dict[str, Any]]:
    with db._lock:
        t = db._conn.execute("SELECT * FROM teachers WHERE teacher_id = ?", (teacher_id,)).fetchone()
        if not t:
            return None
        subjs = [
            r["subject_or_role"]
            for r in db._conn.execute(
                "SELECT subject_or_role FROM teacher_subjects WHERE teacher_id = ?", (teacher_id,)
            ).fetchall()
        ]
        d = dict(t)
        d["subjects"] = subjs
        return d


def search_teachers(db: Database, query: str) -> Dict[str, Any]:
    """Search teachers with strict Tagese A/B and Salama/Salamawit disambiguation."""
    q = (query or "").strip()
    qn = _norm(q)

    # 1. Explicit Tagese disambiguation rule
    if any(tok in qn for tok in ("tagese", "ታገሰ")):
        if _TEACHER_TAGESE_SCI_RX.search(q) and not _TEACHER_TAGESE_ICT_RX.search(q):
            t = _fetch_teacher_with_subjects(db, "TCH-001")
            return {"kind": "teacher", "ambiguous": False, "teachers": [t] if t else [], "message": ""}
        if _TEACHER_TAGESE_ICT_RX.search(q) and not _TEACHER_TAGESE_SCI_RX.search(q):
            t = _fetch_teacher_with_subjects(db, "TCH-002")
            return {"kind": "teacher", "ambiguous": False, "teachers": [t] if t else [], "message": ""}
        with db._lock:
            dist = db._conn.execute(
                "SELECT disambiguation_prompt FROM teacher_identity_distinctions WHERE shared_name_key = 'tagese'"
            ).fetchone()
        t_a = _fetch_teacher_with_subjects(db, "TCH-001")
        t_b = _fetch_teacher_with_subjects(db, "TCH-002")
        return {
            "kind": "teacher_ambiguous",
            "ambiguous": True,
            "teachers": [x for x in (t_a, t_b) if x],
            "message": dist["disambiguation_prompt"] if dist else (
                "ሁለት የተለያዩ 'ታገሰ' የሚባሉ መምህራን አሉ:\n"
                "1. ታገሰ (A) — General Science / የ8ኛ ክፍል ሞኒተር\n"
                "2. ታገሰ (B) — ICT / ኮምፒዩተር መምህር"
            ),
        }

    # 2. Explicit Salama / Salamawit non-merge rule (STRICT WHOLE-TOKEN — never inside 'አብዱሰላም'!)
    if re.search(r"(?:^|[\s?!.,፣።:/\-()])(salama|salamawit|ሰላም|ሰላማዊት)(?:$|[\s?!.,፣።:/\-()])", q, re.IGNORECASE):
        with db._lock:
            dist = db._conn.execute(
                "SELECT disambiguation_prompt FROM teacher_identity_distinctions WHERE shared_name_key = 'salama'"
            ).fetchone()
        t_a = _fetch_teacher_with_subjects(db, "TCH-009")
        t_b = _fetch_teacher_with_subjects(db, "TCH-010")
        return {
            "kind": "teacher_ambiguous",
            "ambiguous": True,
            "teachers": [x for x in (t_a, t_b) if x],
            "message": dist["disambiguation_prompt"] if dist else (
                "መምህርት ሰላም (Salama) እና መምህርት ሰላማዊት (Salamawit) አንድ ሰው መሆናቸው ገና አልተረጋገጠም።"
            ),
        }

    # 3. Direct subject lookup shortcuts
    if _TEACHER_TAGESE_SCI_RX.search(q) and ("who" in qn or "ማን" in qn or "teach" in qn or "መምህር" in qn):
        t = _fetch_teacher_with_subjects(db, "TCH-001")
        if t:
            return {"kind": "teacher", "ambiguous": False, "teachers": [t], "message": ""}
    if _TEACHER_TAGESE_ICT_RX.search(q) and ("who" in qn or "ማን" in qn or "teach" in qn or "መምህር" in qn):
        t = _fetch_teacher_with_subjects(db, "TCH-002")
        if t:
            return {"kind": "teacher", "ambiguous": False, "teachers": [t], "message": ""}

    # 3b. Attribute questions without verified teacher record — ONLY when asking about a SPECIFIC named teacher
    #     (e.g. "መምህር ታገሰ መኪና አለው?"). Use \b word boundaries so 'age' NEVER matches inside 'Tagese'!
    if has_specific_teacher_name(q) and re.search(
        r"(መኪና|\bcar\b|\bferr?ari\b|\blambor?gh?ini\b|\bbugat+i\b|ቤት|\bhouse\b|\bphone\b|ስልክ|\bage\b|እድሜ|\bmarried\b|ባል|ሚስት|\bsalary\b|ደመወዝ)",
        q,
        re.IGNORECASE,
    ):
        return {
            "kind": "teacher_unknown_attr",
            "ambiguous": False,
            "teachers": [],
            "message": (
                "ስለ መምህራን የግል ንብረት ወይም ያልተረጋገጠ መረጃ (ለምሳሌ መኪና ያለው መምህር አለ/የለም) የተረጋገጠ መረጃ የለኝም።"
                if any("\u1200" <= ch <= "\u137f" for ch in q)
                else "I don't have verified information about teachers' personal assets or unrecorded details (such as who owns a car)."
            ),
        }

    # 4. General FTS5 + LIKE search across teachers & subjects
    #    CRITICAL: Strip generic words ('teacher', 'መምህር', 'አስተማሪ', 'is', 'any', 'world'...)
    #    BEFORE querying teachers_fts so casual sentences NEVER dump 6 random teachers!
    _teacher_generic_stop = {
        "teacher", "teachers", "anyteacher", "school", "who", "is", "are", "was", "were",
        "the", "any", "there", "that", "have", "has", "with", "about", "know", "you", "do",
        "in", "of", "for", "my", "our", "your", "this", "world", "rich", "poor", "good", "bad",
        "plays", "play", "tell", "me", "like", "what", "how", "why", "can", "will", "just",
        "መምህር", "መምህርት", "መምህራን", "አስተማሪ", "አስተማሪው", "አስተማሪዎች", "መምህሩ",
        "የኛ", "እኛ", "እዚህ", "አለም", "ዓለም", "ላይ", "ዛሬ", "አለ", "አሉ", "የለም", "ነው", "ናት",
        "ናቸው", "ማን", "ማነው", "ስለ", "እስኪ", "ንገረኝ", "ታውቃለህ", "ቀልደኛ", "ጎበዝ", "ጥሩ",
        "አልመጣም", "መጣ", "መሆን", "እፈልጋለሁ", "ወይም", "እና", "ግን", "ምን", "የቱ", "ያለው", "ያላት",
    }
    found_ids: List[str] = []
    with db._lock:
        # Substring check on exact names/amharic names/IDs
        rows = db._conn.execute("SELECT teacher_id, display_name, amharic_name FROM teachers").fetchall()
        for r in rows:
            if (
                r["teacher_id"].lower() == qn
                or (r["display_name"] and _norm(r["display_name"]) in qn)
                or (r["amharic_name"] and any(part.strip() and part.strip() in q for part in r["amharic_name"].split("/")))
            ):
                found_ids.append(r["teacher_id"])

        if not found_ids:
            filtered_toks = [
                t.strip("?!.,፣።:;()\"'")
                for t in q.split()
                if t.strip("?!.,፣።:;()\"'").lower() not in _teacher_generic_stop
                and t.strip("?!.,፣።:;()\"'") not in _teacher_generic_stop
                and len(t.strip("?!.,፣።:;()\"'")) >= 3
            ]
            fts_q = _safe_fts_query(" ".join(filtered_toks)) if filtered_toks else ""
            if fts_q:
                try:
                    for fr in db._conn.execute(
                        "SELECT teacher_id FROM teachers_fts WHERE teachers_fts MATCH ? LIMIT 6", (fts_q,)
                    ).fetchall():
                        if fr["teacher_id"] not in found_ids:
                            found_ids.append(fr["teacher_id"])
                except Exception:
                    pass

    teachers = [t for tid in found_ids if (t := _fetch_teacher_with_subjects(db, tid))]
    return {
        "kind": "teacher" if teachers else "none",
        "ambiguous": len(teachers) > 1,
        "teachers": teachers,
        "message": "",
    }


def search_students(db: Database, query: str, limit: int = 5, allow_best_token_fallback: bool = True) -> Dict[str, Any]:
    """
    Fast, accurate student lookup across ID, full name, partial name, Amharic<->Latin
    phonetic transliteration, consonant skeleton (e.g. 'ሂካማ' -> HIKMA, 'አብዱሰላም ኑረዲን' -> ROS-010,
    'አብዱልሃፊዝ' -> [ROS-004, ROS-005], 'hikma nursefa' -> ROS-034, 'አ/ሰላም' -> [ROS-002,009,010]).
    NEVER returns Fayda IDs, mothers' names, handwritten codes, or RESTRICTED_SENSITIVE_MINOR notes.
    """
    raw_q = (query or "").strip()
    # Expand common Ethiopian shorthand 'አ/ሰላም' -> 'አብዱሰላም' before matching!
    raw_q = raw_q.replace("አ/ሰላም", "አብዱሰላም").replace("አ/ሰ", "አብዱሰላም")
    cleaned_q = _strip_student_query_words(raw_q)
    q = cleaned_q.strip()
    qn = _norm(q)
    if not qn:
        return {"kind": "none", "students": [], "suspected": []}

    q_tokens_lat = [_phonetic_key(t) for t in q.split() if len(_phonetic_key(t)) >= 3]
    q_tokens_skel = [_consonant_skeleton(t) for t in q.split() if len(_consonant_skeleton(t)) >= 3]

    matched_ids: List[str] = []
    with db._lock:
        # 1. Exact ID lookup (ROS-xxx / STU-xxx / UNM-xxx)
        for r in db._conn.execute(
            "SELECT student_id FROM students WHERE UPPER(student_id)=UPPER(?) OR UPPER(sheet_student_id)=UPPER(?)",
            (q, q),
        ).fetchall():
            matched_ids.append(r["student_id"])

        # 2. Token-based exact + cross-script phonetic + consonant-skeleton matching!
        #    Multi-token queries like 'hikma nursefa' or 'አብዱሰላም ኑረዲን' require ALL tokens to match
        #    so they pinpoint the EXACT student instead of returning wrong siblings/namesakes!
        if not matched_ids:
            rows = db._conn.execute(
                "SELECT student_id, official_full_name, original_printed_name, confirmed_amharic_name FROM students"
            ).fetchall()
            alias_rows = db._conn.execute("SELECT student_id, alias_text, alias_normalized FROM student_aliases").fetchall()
            alias_map: Dict[str, List[str]] = {}
            for ar in alias_rows:
                alias_map.setdefault(ar["student_id"], []).append(ar["alias_normalized"])

            exact_multi: List[str] = []
            exact_single_first: List[str] = []
            exact_single_other: List[str] = []
            skel_matches_first: List[str] = []
            skel_matches_other: List[str] = []

            for r in rows:
                sid = r["student_id"]
                raw_cands = [
                    r["official_full_name"] or "",
                    r["original_printed_name"] or "",
                    r["confirmed_amharic_name"] or "",
                    *alias_map.get(sid, []),
                ]
                norm_cands = [_norm(c) for c in raw_cands if c]
                # Separate FIRST (given) name words from father/middle/last name words!
                # That way searching 'አብዱልመጂድ' finds ROS-008 (first name) instead of polluting with
                # ROS-004 (ABDULHAFIZ ABDULMAJIDBESHIR, father's name)!
                first_words_lat: List[str] = []
                first_words_skel: List[str] = []
                cand_words_lat: List[str] = []
                cand_words_skel: List[str] = []
                for idx_c, c in enumerate(raw_cands):
                    w_lat = [w for w in _phonetic_key(c).split() if w]
                    w_sk = [w for w in _consonant_skeleton(c).split() if w]
                    if idx_c <= 2 and w_lat:
                        first_words_lat.append(w_lat[0])
                    if idx_c <= 2 and w_sk:
                        first_words_skel.append(w_sk[0])
                    cand_words_lat.extend(w_lat)
                    cand_words_skel.extend(w_sk)

                # Direct exact full-string match OR space-collapsed match ('abdu selam' == 'abduselam'!)
                qn_compact = qn.replace(" ", "")
                if any(c == qn or c.replace(" ", "") == qn_compact for c in norm_cands):
                    exact_multi.append(sid)
                    continue
                if len(q_tokens_lat) >= 2:
                    qt_joined = "".join(q_tokens_lat)
                    if len(qt_joined) >= 6 and any(
                        cw == qt_joined
                        or (len(cw) >= 6 and difflib.SequenceMatcher(None, qt_joined, cw).ratio() >= 0.90)
                        for cw in cand_words_lat
                    ):
                        exact_multi.append(sid)
                        continue

                def _lat_hit(qt: str, pool: List[str]) -> bool:
                    return any(
                        cw == qt
                        or (len(qt) >= 5 and cw.startswith(qt) and len(cw) - len(qt) <= 2)
                        or (len(qt) >= 5 and len(cw) >= 5 and difflib.SequenceMatcher(None, qt, cw).ratio() >= 0.88)
                        for cw in pool
                    )

                def _skel_hit(qs: str, pool: List[str]) -> bool:
                    # Require EXACT skeleton match for short words (<=5 consonants) so 'ምንድነው' ('mndnw')
                    # NEVER fuzzy-matches father's name 'MUNDINO' ('mndn')!
                    return any(
                        cs == qs
                        or (len(qs) >= 6 and len(cs) >= 6 and difflib.SequenceMatcher(None, qs, cs).ratio() >= 0.88)
                        for cs in pool
                    )

                # Check every query token matches a word in this student's record
                if q_tokens_lat and all(_lat_hit(qt, cand_words_lat) for qt in q_tokens_lat):
                    if len(q_tokens_lat) >= 2:
                        exact_multi.append(sid)
                    elif _lat_hit(q_tokens_lat[0], first_words_lat):
                        exact_single_first.append(sid)
                    else:
                        exact_single_other.append(sid)
                    continue

                if q_tokens_skel and all(_skel_hit(qs, cand_words_skel) for qs in q_tokens_skel):
                    if len(q_tokens_skel) == 1 and _skel_hit(q_tokens_skel[0], first_words_skel):
                        skel_matches_first.append(sid)
                    else:
                        skel_matches_other.append(sid)

            # Prefer strongest tier — FIRST name beats father's name for single-word lookups!
            for tier in (exact_multi, exact_single_first, exact_single_other, skel_matches_first, skel_matches_other):
                if tier:
                    for sid in tier:
                        if sid not in matched_ids:
                            matched_ids.append(sid)
                    break

            # 2b. Best-token fallback for explicit STUDENT_INFO slang sentences ONLY (NEVER on UNKNOWN chat!)
            if allow_best_token_fallback and not matched_ids and len(q_tokens_lat) >= 2:
                scored_ids: List[tuple[int, str]] = []
                for r in rows:
                    sid = r["student_id"]
                    raw_cands = [
                        r["official_full_name"] or "",
                        r["original_printed_name"] or "",
                        r["confirmed_amharic_name"] or "",
                        *alias_map.get(sid, []),
                    ]
                    cw_first = [
                        w
                        for idx_c, c in enumerate(raw_cands)
                        if idx_c <= 2
                        for w in _phonetic_key(c).split()[:1]
                        if len(w) >= 5
                    ]
                    cw_lat = [w for c in raw_cands for w in _phonetic_key(c).split() if len(w) >= 5]
                    hits = 0
                    for qt in q_tokens_lat:
                        if len(qt) < 5:
                            continue
                        if any(
                            cw == qt
                            or (cw.startswith(qt) and len(cw) - len(qt) <= 2)
                            or difflib.SequenceMatcher(None, qt, cw).ratio() >= 0.88
                            for cw in cw_first
                        ):
                            hits += 3
                        elif any(
                            cw == qt
                            or (cw.startswith(qt) and len(cw) - len(qt) <= 2)
                            or difflib.SequenceMatcher(None, qt, cw).ratio() >= 0.88
                            for cw in cw_lat
                        ):
                            hits += 2
                    if hits > 0:
                        scored_ids.append((hits, sid))
                if scored_ids:
                    top_score = max(h for h, _ in scored_ids)
                    for h, sid in scored_ids:
                        if h == top_score and sid not in matched_ids:
                            matched_ids.append(sid)

        # 3. FTS5 fallback — restricted STRICTLY to NAME/ALIAS columns (NEVER `review_notes`,
        #    so English words like "not", "roster", "teacher", "mentioned" NEVER match UNM-008/UNM-009!)
        if not matched_ids:
            fts_q = _safe_fts_query(q)
            if fts_q:
                scoped_fts_q = f"{{official_full_name confirmed_amharic_name aliases_text}} : ({fts_q})"
                try:
                    for fr in db._conn.execute(
                        "SELECT student_id FROM students_fts WHERE students_fts MATCH ? LIMIT ?",
                        (scoped_fts_q, limit),
                    ).fetchall():
                        if fr["student_id"] not in matched_ids:
                            matched_ids.append(fr["student_id"])
                except Exception:
                    pass

        # 4. Build safe public profile objects (prefer ROS-* roster records over UNM-*!)
        matched_ids.sort(key=lambda s: (0 if s.startswith("ROS-") else 1, s))
        students: List[Dict[str, Any]] = []
        for sid in matched_ids[:limit]:
            s = db._conn.execute("SELECT * FROM students WHERE student_id = ?", (sid,)).fetchone()
            if not s:
                continue
            reg = db._conn.execute(
                "SELECT registration_status, original_registered_name, corrected_display_name, name_correction_status, confirmed_gender, gender_conflict, class_name, school_name "
                "FROM student_registration_records WHERE student_id = ?",
                (sid,),
            ).fetchone()
            facts = db._conn.execute(
                "SELECT fact_category, fact_text, classification, public_share_policy "
                "FROM student_profile_facts WHERE student_id = ? AND public_share_policy != 'RESTRICTED_SENSITIVE_MINOR'",
                (sid,),
            ).fetchall()
            aliases = [
                a["alias_text"]
                for a in db._conn.execute(
                    "SELECT alias_text FROM student_aliases WHERE student_id = ?", (sid,)
                ).fetchall()
            ]
            students.append(
                {
                    "student_id": sid,
                    "display_name": s["official_full_name"],
                    "amharic_name": s["confirmed_amharic_name"] or "",
                    "original_name": s["original_printed_name"] or "",
                    "farewell_participant": bool(s["farewell_participant"]),
                    "sheet_student_id": s["sheet_student_id"] or "",
                    "aliases": aliases,
                    "registration": dict(reg) if reg else {},
                    "public_facts": [dict(f) for f in facts],
                    "verification_status": s["verification_status"],
                }
            )

        # 5. Fuzzy suspected matches if nothing found
        suspected: List[str] = []
        if not students:
            all_names = db._conn.execute(
                "SELECT official_full_name, confirmed_amharic_name FROM students WHERE student_id LIKE 'ROS-%'"
            ).fetchall()
            pool = [r["confirmed_amharic_name"] or r["official_full_name"] for r in all_names]
            suspected = difflib.get_close_matches(q, pool, n=3, cutoff=0.45)

    return {"kind": "student" if students else "none", "students": students, "suspected": suspected}


def _short_student_label(student: Dict[str, Any]) -> str:
    """Short, recognizable human-friendly name (NO full legal name card or ID!)."""
    am = (student.get("amharic_name") or "").strip()
    if am:
        return am.split()[0]
    disp = (student.get("display_name") or "").strip()
    return disp.split()[0].title() if disp else "ተማሪ"


def format_short_disambiguation(students: List[Dict[str, Any]], lang: str = "amharic") -> str:
    """
    Concise natural disambiguation prompt matching Part 3 spec:
    e.g., 'ሶስት አብዱሰላሞች በመዝገቡ ላይ አሉ፤ ሀምዳላ፣ ከዲር ወይስ ኑረዲን?'
    """
    if not students:
        return ""
    dist_parts: List[str] = []
    first_words: List[str] = []
    for s in students:
        am_parts = (s.get("amharic_name") or "").split()
        en_parts = (s.get("display_name") or "").split()
        if len(am_parts) >= 2:
            first_words.append(am_parts[0])
            dist_parts.append(am_parts[1])
        elif len(en_parts) >= 2:
            first_words.append(en_parts[0].title())
            dist_parts.append(en_parts[1].title())
        else:
            dist_parts.append(_short_student_label(s))

    # If students share the same first name -> short father-name prompt;
    # if they have DIFFERENT first names (e.g. a father-name search) -> show each student's short full name!
    distinct_firsts = {fw.lower() for fw in first_words if fw}
    count_am = {2: "ሁለት", 3: "ሶስት", 4: "አራት", 5: "አምስት"}.get(len(students), str(len(students)))
    if len(distinct_firsts) > 1:
        full_short = []
        for s in students:
            am_p = (s.get("amharic_name") or "").split()
            en_p = (s.get("display_name") or "").split()
            if len(am_p) >= 2:
                full_short.append(f"{am_p[0]} {am_p[1]}")
            elif len(en_p) >= 2:
                full_short.append(f"{en_p[0].title()} {en_p[1].title()}")
            else:
                full_short.append(_short_student_label(s))
        numbered = "\n".join(f"{i+1}. {lbl}" for i, lbl in enumerate(full_short))
        if lang == "english":
            return f"I found {len(students)} matching students. Which one? Reply with a number:\n{numbered}"
        return f"ከዚህ ስም ጋር {count_am} ተማሪዎች ተገኝተዋል፤ የቱን ነው? (ቁጥር ብቻ መልስ)\n{numbered}"

    numbered = "\n".join(f"{i+1}. {lbl}" for i, lbl in enumerate(dist_parts))
    base_name = first_words[0] if first_words else ""
    if lang == "english":
        return f"There are {len(students)} matching students ({', '.join(dist_parts)}). Which one? Reply with a number:\n{numbered}"
    joined = "፣ ".join(dist_parts[:-1]) + f" ወይስ {dist_parts[-1]}" if len(dist_parts) >= 2 else dist_parts[0]
    return f"{count_am} {base_name} በመዝገቡ ላይ አሉ፤ {joined}? (ቁጥር ብቻ መልስ)\n{numbered}"


def format_participation_reply(student: Dict[str, Any], lang: str = "amharic") -> str:
    """
    Strictly check ONLY the verified official participant list (`farewell_participant == 1`).
    NEVER infer participation from class roster, group membership, gender, or name!
    """
    name = _short_student_label(student)
    if student.get("farewell_participant"):
        return (
            f"አዎ፣ {name} በተረጋገጠው የስንብት/ሃዋሳ ፕሮጀክት ተሳታፊዎች መዝገብ ላይ አለ።"
            if lang != "english"
            else f"Yes, {name} is listed on the verified official Farewell/Hawassa participant list."
        )
    return (
        f"አይ፣ {name} በተረጋገጠው የስንብት/ሃዋሳ ፕሮጀክት ተሳታፊዎች መዝገብ ላይ የለም። (በክፍል መዝገብ ወይም በግሩፕ መኖር ብቻ ተሳትፎ አይሆንም።)"
        if lang != "english"
        else f"No, {name} is not listed on the verified official Farewell/Hawassa participant list."
    )


def format_student_public_reply(student: Dict[str, Any], lang: str = "amharic", detailed: bool = False) -> str:
    """
    Part 3 NATURAL conversational student reply:
    - NO database cards ('🎓 Student: FULL LEGAL NAME')
    - NO automatic full legal name, gender, school/city boilerplate, or internal IDs!
    - NO father/mother/Fayda info!
    - Uses short recognizable name & brief friendly Amharic tone!
    """
    short_name = _short_student_label(student)
    facts = student.get("public_facts") or []
    # Only include short safe positive/harmless descriptions (avoid dumping full profile card!)
    if not detailed:
        if lang == "english":
            return f"Yeah, I know {short_name} from the class list 😄 What did you want to ask about {short_name}?"
        return f"አዎ {short_name}ን እንዴ! 😄 ስለ {short_name} ምን ማወቅ ፈለግክ?"

    # When user explicitly asks for details ("ስለ ... ንገረኝ"), share brief natural summary — still NO card/gender/ID!
    safe_snippets = [
        f["fact_text"]
        for f in facts[:2]
        if f.get("fact_category") in {"role", "academic", "talent", "trait"}
    ]
    if not safe_snippets:
        return (
            f"ስለ {short_name} የተረጋገጠ ተጨማሪ መረጃ ለጊዜው የለኝም፤ ምን ልጠይቅልህ?"
            if lang != "english"
            else f"I don't have extra verified details about {short_name} yet."
        )
    joined = "፤ ".join(s.rstrip("።.") for s in safe_snippets)
    if lang == "english":
        return f"From what's noted about {short_name}: {joined}."
    return f"ስለ {short_name} የሚታወቀው (አንዳንዱ ይላሉ / ሲባል እሰማለሁ): {joined}።"


def search_student_seating_mates(db: Database, query: str) -> List[Dict[str, Any]]:
    """
    Reverse lookup in public-safe student_profile_facts for questions like
    'ከአብዱልሃፊዝ ጋር ማን ይቀመጣል?' (Who sits with Abdulhafiz?).
    Strictly excludes RESTRICTED_SENSITIVE_MINOR facts and private PII.
    """
    q = (query or "").strip()
    if not q:
        return []
    # Extract phonetic token(s) excluding seating/question words
    stop = {"ከ", "ጋር", "ማን", "ይቀመጣል", "የሚቀመጠው", "አብሮ", "አጠገብ", "who", "sits", "with", "desk", "seat", "next", "to", "እስኪ", "ንገረኝ"}
    toks = [t.strip("?!.,፣።") for t in q.split() if t.strip("?!.,፣።") not in stop and len(t.strip("?!.,፣።")) >= 3]
    if not toks:
        return []
    # Also strip Amharic prefix 'ከ' when fused onto a name like 'ከአብዱልሃፊዝ'
    cleaned_toks: List[str] = []
    for t in toks:
        if t.startswith("ከ") and len(t) >= 5:
            cleaned_toks.append(t[1:])
        cleaned_toks.append(t)
    q_lat = [_phonetic_key(t) for t in cleaned_toks if len(_phonetic_key(t)) >= 4]
    if not q_lat:
        return []

    results: List[Dict[str, Any]] = []
    seen = set()
    with db._lock:
        rows = db._conn.execute(
            """
            SELECT spf.student_id, spf.fact_text, spf.public_share_policy, s.official_full_name, s.confirmed_amharic_name
            FROM student_profile_facts spf
            JOIN students s ON s.student_id = spf.student_id
            WHERE spf.public_share_policy != 'RESTRICTED_SENSITIVE_MINOR'
              AND (spf.fact_text LIKE '%ቀመጥ%' OR spf.fact_text LIKE '%አጠገብ%' OR lower(spf.fact_text) LIKE '%sit%')
            """
        ).fetchall()
        for r in rows:
            ft_lat = _phonetic_key(r["fact_text"])
            if any(
                qt in ft_lat or any(difflib.SequenceMatcher(None, qt, w).ratio() >= 0.85 for w in ft_lat.split() if len(w) >= 4)
                for qt in q_lat
            ):
                if r["student_id"] not in seen:
                    seen.add(r["student_id"])
                    results.append(dict(r))
    return results


def format_teacher_reply(result: Dict[str, Any], lang: str = "amharic") -> str:
    if result.get("kind") == "teacher_unknown_attr" and result.get("message"):
        return result["message"]
    if result.get("ambiguous") and result.get("message"):
        return result["message"]
    teachers = result.get("teachers") or []
    if not teachers:
        return (
            "ይህን መምህር በመዝገቤ ውስጥ አላገኘሁትም። እባክህ ስሙን ወይም ትምህርቱን በግልጽ ጻፍ።"
            if lang != "english"
            else "I couldn't find that teacher in my records. Please share the teacher's name or subject."
        )
    return "\n\n".join(_format_teacher(t, t.get("subjects", []), lang=lang) for t in teachers[:3])


def match_sheet_student(
    sheet_students: List[Dict[str, Any]],
    db: Database,
    query: str,
) -> Dict[str, Any]:
    """
    Match a student name against LIVE Google Sheets dashboard rows (exact, alias, partial, fuzzy).
    Returns:
      - {"status": "exact", "matches": [one row]}
      - {"status": "multiple", "matches": [rows...]}
      - {"status": "suspected", "suspected": [rows...]}
      - {"status": "none", "matches": []}
    """
    qn = _norm(query)
    if not qn or not sheet_students:
        return {"status": "none", "matches": [], "suspected": []}

    # Expand query via student_aliases to connect Latin <-> Amharic names
    expanded_terms = {qn}
    with db._lock:
        for ar in db._conn.execute("SELECT student_id, alias_normalized FROM student_aliases").fetchall():
            if qn == ar["alias_normalized"] or (len(qn) >= 4 and qn in ar["alias_normalized"]):
                for other in db._conn.execute(
                    "SELECT alias_normalized FROM student_aliases WHERE student_id = ?", (ar["student_id"],)
                ).fetchall():
                    expanded_terms.add(other["alias_normalized"])
                srow = db._conn.execute(
                    "SELECT official_full_name, confirmed_amharic_name FROM students WHERE student_id = ?",
                    (ar["student_id"],),
                ).fetchone()
                if srow:
                    expanded_terms.add(_norm(srow["official_full_name"]))
                    if srow["confirmed_amharic_name"]:
                        expanded_terms.add(_norm(srow["confirmed_amharic_name"]))

    exact: List[Dict[str, Any]] = []
    partial: List[Dict[str, Any]] = []
    for st in sheet_students:
        sn = _norm(st.get("full_name", ""))
        if not sn:
            continue
        if sn in expanded_terms:
            exact.append(st)
        elif any(len(t) >= 3 and (t in sn or sn in t) for t in expanded_terms):
            partial.append(st)

    if len(exact) == 1:
        return {"status": "exact", "matches": exact, "suspected": []}
    if len(exact) > 1:
        return {"status": "multiple", "matches": exact, "suspected": []}
    if len(partial) == 1:
        return {"status": "exact", "matches": partial, "suspected": []}
    if len(partial) > 1:
        return {"status": "multiple", "matches": partial, "suspected": []}

    # Fuzzy suspected match (NEVER assert — always ask user to confirm!)
    names_map = {_norm(st.get("full_name", "")): st for st in sheet_students if st.get("full_name")}
    close = difflib.get_close_matches(qn, list(names_map.keys()), n=3, cutoff=0.45)
    suspected = [names_map[c] for c in close]
    if suspected:
        return {"status": "suspected", "matches": [], "suspected": suspected}
    return {"status": "none", "matches": [], "suspected": []}


# --- Classroom behavior, roster, and role queries (100% DB-first & privacy-safe!) ---

_CLASS_BEHAVIOR_RE = re.compile(
    r"("
    r"ረባሽ|ረባሾች|ረባሾቹ|ረብሻ|ሚረብሽ|ሚረብሹ|የሚረብሽ|የሚረብሹ|ይረብሻል|ይረብሹ|"
    r"የክፍል\s*ረባሽ|በክፍል\s*ውስጥ\s*(?:ረባሽ|ሚረብሽ|የሚረብሽ)|"
    r"\brebash\w*|\brebas\b|\brebax\w*|\brebaxxo\w*|"
    r"noisiest|noisy\s+student|loudest\s+student|disturbs?\s+(?:the\s+)?class|"
    r"interrupts?\s+lessons?|interrupt\s+class|troublemaker|worst\s+student|bad\s+student|misbehav\w*"
    r")",
    re.IGNORECASE,
)

_CLASS_LOCATION_CLARIFY_RE = re.compile(
    r"(ትምህርት\s*ቤት\s*ክፍል|ክፍል\s*ውስጥ|አይደለም.{0,20}(?:ክፍል|ትምህርት\s*ቤት)|"
    r"not\s+(?:the\s+)?group.{0,20}class|in\s+(?:the\s+)?classroom|at\s+school\s+in\s+class)",
    re.IGNORECASE,
)

_CLASS_ROSTER_QUERY_RE = re.compile(
    r"("
    r"who\s+are\s+the\s+students|students\s+in\s+our\s+class|class\s+roster|class\s+list|"
    r"list\s+of\s+students\s+in\s+(?:our|the)\s+class|who\s+is\s+in\s+our\s+class|"
    r"ክፍላችን\s*ውስጥ\s*(?:ያሉ|ማን|ስንት)\s*ተማሪ|የክፍሉ\s*ተማሪዎች|የክፍላችን\s*ተማሪዎች|"
    r"እኛ\s*ክፍል\s*ውስጥ\s*ያሉ\s*ተማሪዎች|ተማሪዎች\s*እነማን\s*ናቸው"
    r")",
    re.IGNORECASE,
)

_CLASS_ROLE_QUERY_RE = re.compile(
    r"("
    r"class\s+monitor|grade\s*8\s*monitor|class\s+representative|student\s+representative|class\s+leader|"
    r"የክፍሉ\s*አለቃ|የክፍል\s*አለቃ|የተማሪዎች\s*ተወካይ|የክፍሉ\s*ሞኒተር|ሞኒተር\s*ማነው|ሞኒተራችን|"
    r"ስነ[\-\s]*ስርዓት\s*ተቆጣጣሪ|who\s+is\s+our\s+(?:monitor|class\s+leader|rep)"
    r")",
    re.IGNORECASE,
)


def is_class_behavior_query(text: str) -> bool:
    """Detect classroom-noise / disruptive-behavior queries in Amharic, English, or Latin transliteration."""
    return bool(_CLASS_BEHAVIOR_RE.search(text or ""))


def is_class_location_clarification(text: str) -> bool:
    """Detect follow-up clarifications like 'አይደለም ትምህርት ቤት ክፍል ውስጥ' (school classroom, not Telegram group)."""
    return bool(_CLASS_LOCATION_CLARIFY_RE.search(text or ""))


def is_class_roster_query(text: str) -> bool:
    return bool(_CLASS_ROSTER_QUERY_RE.search(text or ""))


def is_class_role_query(text: str) -> bool:
    return bool(_CLASS_ROLE_QUERY_RE.search(text or ""))


def search_class_behavior_records(db: Database, query: str) -> Dict[str, Any]:
    """
    Search approved public-safe records for classroom behavior / energetic-noisy mentions.
    - Checks student_profile_facts for explicit PUBLIC_FACT authorized disciplinary records first.
    - Also checks public_share_policy = 'PUBLIC_HEDGED' trait notes (NEVER touches RESTRICTED_SENSITIVE_MINOR
      or old historical 'activity' rumors), strictly excluding negated notes ('ረብሻ የሌለበት', 'የማይረብሽ', 'አያስቸግር').
    - Always keeps hedged opinions clearly separated from verified facts (`hedged_records` vs `authorized_records`).
    """
    authorized_records: List[Dict[str, Any]] = []
    hedged_records: List[Dict[str, Any]] = []
    hedged_count = 0
    public_msg_hits = 0
    ki_hits = 0

    with db._lock:
        try:
            auth_rows = db._conn.execute(
                """
                SELECT spf.student_id, s.confirmed_amharic_name, s.official_full_name, spf.fact_text, spf.classification
                FROM student_profile_facts spf
                JOIN students s ON s.student_id = spf.student_id
                WHERE spf.public_share_policy = 'PUBLIC_FACT'
                  AND spf.fact_category = 'discipline'
                  AND (spf.fact_text LIKE '%ረባሽ%' OR spf.fact_text LIKE '%ረብሻ%' OR lower(spf.fact_text) LIKE '%disturb%' OR lower(spf.fact_text) LIKE '%disrupt%')
                """
            ).fetchall()
            authorized_records = [dict(r) for r in auth_rows]
        except Exception:
            authorized_records = []

        try:
            hedged_rows = db._conn.execute(
                """
                SELECT spf.student_id, s.confirmed_amharic_name, s.official_full_name, spf.fact_text, spf.classification
                FROM student_profile_facts spf
                JOIN students s ON s.student_id = spf.student_id
                WHERE spf.public_share_policy = 'PUBLIC_HEDGED'
                  AND spf.fact_category = 'trait'
                  AND (spf.fact_text LIKE '%ረባሽ%' OR spf.fact_text LIKE '%ረብሻ%' OR lower(spf.fact_text) LIKE '%noisy%' OR lower(spf.fact_text) LIKE '%disturb%')
                  AND spf.fact_text NOT LIKE '%ረብሻ የሌለበት%'
                  AND spf.fact_text NOT LIKE '%የማይረብሽ%'
                  AND spf.fact_text NOT LIKE '%አይረብሽ%'
                  AND spf.fact_text NOT LIKE '%አያስቸግር%'
                ORDER BY spf.student_id ASC
                """
            ).fetchall()
            hedged_records = [dict(r) for r in hedged_rows]
            hedged_count = len(hedged_records)
        except Exception:
            hedged_records = []
            hedged_count = 0

        try:
            public_msg_hits = int(
                db._conn.execute(
                    """
                    SELECT COUNT(*) FROM group_messages_fts gf
                    JOIN group_messages gm ON gm.source_id = gf.source_id AND gm.msg_id = CAST(gf.msg_id AS INTEGER)
                    WHERE group_messages_fts MATCH '"ረባሽ" OR "ረብሻ" OR "ሚረብሽ" OR "ሚረብሹ" OR "rebash" OR "noisy"'
                      AND gm.visibility = 'public_group' AND gm.is_bot = 0 AND gm.is_excluded_security = 0
                    """
                ).fetchone()[0]
            )
        except Exception:
            public_msg_hits = 0

        try:
            ki_hits = int(
                db._conn.execute(
                    """
                    SELECT COUNT(*) FROM knowledge_items
                    WHERE visibility = 'public_safe'
                      AND (content LIKE '%ረባሽ%' OR content LIKE '%ረብሻ%' OR lower(content) LIKE '%noisy%' OR lower(content) LIKE '%disturb%')
                    """
                ).fetchone()[0]
            )
        except Exception:
            ki_hits = 0

    return {
        "status": (
            "authorized_found"
            if authorized_records
            else ("hedged_found" if hedged_records else "no_authorized_evidence")
        ),
        "authorized_records": authorized_records,
        "hedged_records": hedged_records,
        "hedged_mention_count": hedged_count,
        "public_msg_hits": public_msg_hits,
        "ki_hits": ki_hits,
    }


def format_class_behavior_reply(result: Dict[str, Any], lang: str = "amharic", is_location_clarify: bool = False) -> str:
    """Format DB-grounded response for classroom behavior questions (NEVER fabricates student names!)."""
    if result.get("authorized_records"):
        lines = [
            "በተረጋገጠ እና ለመግለጽ በተፈቀደ መዝገብ ላይ የተመዘገቡት:"
            if lang != "english"
            else "Authorized, verified records approved for disclosure:"
        ]
        for r in result["authorized_records"][:3]:
            nm = r.get("confirmed_amharic_name") or r.get("official_full_name")
            lines.append(f"• {nm}: {r['fact_text']}")
        return "\n".join(lines)

    if result.get("hedged_records"):
        header = (
            "በተሰጡኝ የክፍል ማስታወሻዎች ላይ እንደ «ንቁ/ረባሽ» የተጠቀሱት (ይፋዊ የዲሲፕሊን ሪከርድ ሳይሆን እንደሚነገረው / ሲባል የሚሰማ አስተያየት ነው):"
            if lang != "english"
            else "Mentioned in the supplied class notes as energetic/noisy (these are unverified impressions, NOT official disciplinary records):"
        )
        lines = [header]
        for r in result["hedged_records"][:5]:
            nm = (r.get("confirmed_amharic_name") or "").strip() or (r.get("official_full_name") or "").title()
            lines.append(f"• {nm} — {r['fact_text']}")
        return "\n".join(lines)

    if is_location_clarify:
        if lang == "english":
            return (
                "Got it — you mean inside the actual school classroom! I checked the approved class records, "
                "and there is no verified/authorized disciplinary record naming disruptive students, so I won't name anyone from rumors or unverified notes."
            )
        return (
            "ገባኝ — ትምህርት ቤቱ ክፍል ውስጥ ማለትህ ነው! የተፈቀዱትን የክፍል መዝገቦች ፈትሼያለሁ፤ "
            "ግን ተማሪዎችን በረባሽነት ለመሰየም የተረጋገጠ እና የተፈቀደ መረጃ የለም። ስለዚህ በወሬ ወይም ባልተረጋገጠ ማስታወሻ ላይ ተመስርቼ የማንም ስም አልጠራም።"
        )

    if lang == "english":
        return (
            "😂 I don't label our classmates as troublemakers based on rumors or unverified notes. "
            "I checked the approved class records and found no authorized disciplinary record naming anyone!"
        )
    return "😂 የክፍላችን ረባሾችን በወሬ ላይ ተመስርቼ አልሰይምም። የተረጋገጠ መረጃ ካለ እመልከታለሁ!"


def search_class_roster(db: Database, limit: int = 20) -> Dict[str, Any]:
    """Return approved public class-roster count and display names (ZERO Fayda/mother/father/phone/payment PII!)."""
    with db._lock:
        total = int(
            db._conn.execute("SELECT COUNT(*) FROM students WHERE student_id LIKE 'ROS-%'").fetchone()[0]
        )
        rows = db._conn.execute(
            "SELECT student_id, official_full_name, confirmed_amharic_name FROM students "
            "WHERE student_id LIKE 'ROS-%' ORDER BY student_id LIMIT ?",
            (limit,),
        ).fetchall()
    names = [
        (r["confirmed_amharic_name"].strip() if r["confirmed_amharic_name"] and r["confirmed_amharic_name"].strip()
         else r["official_full_name"].title())
        for r in rows
    ]
    return {"total": total, "sample_names": names}


def format_class_roster_reply(roster: Dict[str, Any], lang: str = "amharic") -> str:
    total = roster.get("total", 0)
    names = roster.get("sample_names") or []
    if not total:
        return (
            "በአሁኑ ጊዜ የተመዘገበ የክፍል ተማሪዎች ዝርዝር በዳታቤዝ ውስጥ አልተገኘም።"
            if lang != "english"
            else "No approved class roster records were found in the database right now."
        )
    preview = ", ".join(names[:15])
    more = total - min(len(names), 15)
    if lang == "english":
        tail = f" ...and {more} more." if more > 0 else "."
        return (
            f"There are {total} students in the approved Grade 8 roster. "
            f"First {min(len(names), 15)}: {preview}{tail} (Ask about any student by name to check their approved info!)"
        )
    tail = f" ...እና ሌሎች {more} ተማሪዎች።" if more > 0 else "።"
    return (
        f"በተፈቀደው የ8ኛ ክፍል መዝገብ ላይ {total} ተማሪዎች አሉ። "
        f"ከእነዚህ ውስጥ የመጀመሪያዎቹ {min(len(names), 15)}፡ {preview}{tail} (ስለ ማንኛውም ተማሪ በስም ብትጠይቀኝ እፈልግልሃለሁ!)"
    )


def search_class_roles(db: Database) -> Dict[str, Any]:
    """Query verified/hedged class & school leadership roles from SQLite."""
    student_roles: List[Dict[str, Any]] = []
    teacher_roles: List[Dict[str, Any]] = []
    with db._lock:
        for r in db._conn.execute(
            """
            SELECT s.official_full_name, s.confirmed_amharic_name, spf.fact_text, spf.public_share_policy
            FROM student_profile_facts spf
            JOIN students s ON s.student_id = spf.student_id
            WHERE spf.fact_category = 'role'
              AND spf.public_share_policy IN ('PUBLIC_FACT', 'PUBLIC_HEDGED')
            ORDER BY spf.public_share_policy ASC, s.student_id ASC
            """
        ).fetchall():
            student_roles.append(dict(r))
        for r in db._conn.execute(
            """
            SELECT t.display_name, t.amharic_name, ts.subject_or_role
            FROM teachers t
            JOIN teacher_subjects ts ON ts.teacher_id = t.teacher_id
            WHERE lower(ts.subject_or_role) LIKE '%monitor%'
               OR lower(ts.subject_or_role) LIKE '%director%'
            ORDER BY t.teacher_id ASC
            """
        ).fetchall():
            teacher_roles.append(dict(r))
    return {"student_roles": student_roles, "teacher_roles": teacher_roles}


def format_class_roles_reply(roles: Dict[str, Any], lang: str = "amharic") -> str:
    s_roles = roles.get("student_roles") or []
    t_roles = roles.get("teacher_roles") or []
    if not s_roles and not t_roles:
        return (
            "የክፍል ሞኒተር ወይም ኃላፊነት መረጃ በመዝገቤ ውስጥ አልተገኘም።"
            if lang != "english"
            else "I couldn't find class monitor or representative roles in the database."
        )
    lines = ["📌 በተመዘገበው መረጃ መሠረት:" if lang != "english" else "📌 Recorded class & school roles:"]
    for sr in s_roles:
        nm = sr.get("confirmed_amharic_name") or sr.get("official_full_name")
        tag = "" if sr.get("public_share_policy") == "PUBLIC_FACT" else (" (ይነገራል)" if lang != "english" else " (reported)")
        lines.append(f"• {nm}: {sr['fact_text']}{tag}")
    for tr in t_roles:
        nm = tr.get("amharic_name") or tr.get("display_name")
        lines.append(f"• {nm}: {tr['subject_or_role']}")
    return "\n".join(lines)


def format_individual_payment(st: Dict[str, Any], last_sync: str = "", lang: str = "amharic") -> str:
    name = st.get("full_name", "Unknown")
    paid = float(st.get("paid_amount", 0.0) or 0.0)
    rem = float(st.get("remaining_amount", 0.0) or 0.0)
    weeks = int(st.get("paid_weeks", 0) or 0)
    pct = float(st.get("progress_pct", 0.0) or 0.0)
    method = st.get("payment_method", "") or "-"
    week_lbl = st.get("paid_week_label", "") or f"ሳምንት {weeks}"
    status = st.get("status", "") or "-"
    sync_note = f"\n🕒 መጨረሻ የታደሰው: {last_sync}" if last_sync else ""
    if lang == "english":
        return (
            f"💰 Live Payment Record — {name}\n"
            f"• Paid: {paid:,.0f} ETB ({weeks} weeks | {week_lbl})\n"
            f"• Remaining: {rem:,.0f} ETB ({pct:.1f}% done)\n"
            f"• Method: {method} | Status: {status}"
            + (f"\n🕒 Last synced: {last_sync}" if last_sync else "")
        )
    return (
        f"💰 የቀጥታ Google Sheets ክፍያ መረጃ — {name}\n"
        f"• የተከፈለ: {paid:,.0f} ብር ({weeks} ሳምንታት | {week_lbl})\n"
        f"• ቀሪ: {rem:,.0f} ብር ({pct:.1f}% ተከፍሏል)\n"
        f"• መንገድ: {method} | ሁኔታ: {status}{sync_note}"
    )



