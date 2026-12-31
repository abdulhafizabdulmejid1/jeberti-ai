from __future__ import annotations

import re
from enum import Enum


class Intent(str, Enum):
    GREETING = "GREETING"
    CASUAL_CONVERSATION = "CASUAL_CONVERSATION"
    JOKE = "JOKE"
    PROJECT_INFORMATION = "PROJECT_INFORMATION"
    PAYMENT_INFORMATION = "PAYMENT_INFORMATION"
    STUDENT_REGISTRATION = "STUDENT_REGISTRATION"
    TRIP_INFORMATION = "TRIP_INFORMATION"
    ORGANIZER_INFORMATION = "ORGANIZER_INFORMATION"
    PROJECT_DECISION = "PROJECT_DECISION"
    SCHOOL_EDUCATION = "SCHOOL_EDUCATION"
    STUDENT_INFO = "STUDENT_INFO"
    TEACHER_INFO = "TEACHER_INFO"
    CLASS_BEHAVIOR = "CLASS_BEHAVIOR"
    RESTRICTED_PII = "RESTRICTED_PII"
    COMPLAINT = "COMPLAINT"
    UNKNOWN = "UNKNOWN"


# Intents that MUST NEVER retrieve project knowledge facts
NON_KNOWLEDGE_INTENTS = {
    Intent.GREETING,
    Intent.CASUAL_CONVERSATION,
    Intent.JOKE,
    Intent.SCHOOL_EDUCATION,
    Intent.UNKNOWN,
}

_GREETING_RE = re.compile(
    r"^\s*(?:ሰላም(?:\s*ነህ|\s*ነሽ|\s*ናችሁ|\s*አሌኩም|\s*አለይኩም)?|"
    r"አሰላሙ\s*አለይኩም|አሳላሙአላይኩም|ሰላሙአለይኩም|ወአለይኩም\s*ሰላም|"
    r"ሃይ|ሀይ|ሄሎ|ሰላምታ|"
    r"hi|hey|hello|selam|salam|selaam|asela\w*\s*aleykum|good\s*(?:morning|afternoon|evening))[\s!?.🙏👋😂🤣]*$",
    re.IGNORECASE,
)

_CASUAL_PATTERNS = [
    "እንዴት ነህ", "እንዴት ነሽ", "እንዴት ናችሁ", "እንዴት ነው", "ደህና ነህ", "ደህና ነሽ",
    "ደህና ነው", "አንተ ደህና", "ሰላም ነህ", "ምን እያደረክ", "ምን አለ", "እንደምን አለህ",
    "እንደምን", "እኔምኮ ወንድ", "እኔ ወንድ ነኝ", "ወንድ ነኝ", "ወንድ እንኝ",
    "endet neh", "indet neh", "endet new", "dehna neh", "how are you", "what's up",
    "whats up", "sup", "im good", "i'm good", "fine", "thanks", "thank you", "አመሰግናለሁ",
    "እሺ", "eshi", "ishi", "ok", "okay", "አሪፍ", "ጥሩ ነው",
]

_EMOJI_ONLY_RE = re.compile(r"^[\s\U0001F300-\U0001FAFF\u2600-\u27BF\u200d\ufe0f]+$")

_HUMOR_KEYWORDS = [
    "😂", "🤣", "😜", "😆", "haha", "lol", "lmao", "jk", "joke", "ቀልድ",
    "አሳየኝ", "ሳልሄድ", "ድንጋይ", "ውሻ", "አሸንጉሊት",
]

_COMPLAINT_KEYWORDS = [
    "የት ገባ", "ተሰረቀ", "ማጭበርበር", "ውሸት", "ቅሬታ", "አልተመለሰ", "ተመላሽ", "አደጋ",
    "ገንዘብ ጠፋ", "hack", "scam", "stolen", "missing money", "refund", "dispute",
    "complaint", "angry", "cheat", "fraud", "unfair", "emergency", "safety",
    "accident", "conflict", "fight", "insult", "ሃክ", "ማን ወሰደው", "ገንዘባችን",
    "አቤቱታ", "ክርክር", "ፖሊስ",
]

_PAYMENT_KEYWORDS = [
    "ክፍያ", "መዋጮ", "ከፈለ", "ከፈሉ", "ከፈለች", "ከፍሏል", "ከፍለዋል", "ከፍላለች", "የከፈሉ", "የከፈለ",
    "ያልከፈለ", "ያልከፈሉ", "የተሰበሰበ", "ቀሪ", "ሂሳብ", "በጀት",
    "ቴሌብር", "ካሽ", "ገንዘብ", "ቅጣት", "ብር", "ሳምንት ክፍያ", "የዚህ ሳምንት",
    "ረማኢኒንግ", "ሪሜይኒንግ", "ባላንስ", "ቶታል",
    "100", "200", "130", "260", "3500", "3,500",
    "pay", "paid", "payment", "money", "birr", "etb", "balance", "remaining",
    "total collected", "collected", "who paid", "how many paid", "owe", "telebirr", "cash",
    "penalty", "budget", "kifya", "kifeya", "mekfel", "hisab", "contribution",
]

_REGISTRATION_KEYWORDS = [
    "ተመዝግበዋል", "ተመዘገቡ", "ምዝገባ", "ስንት ተማሪ", "ተማሪዎች", "መመዝገብ",
    "ዝርዝር", "ተሳታፊ", "register", "registered", "registration", "students",
    "how many students", "participant", "participants", "list of students",
]

_TRIP_KEYWORDS = [
    "ሃዋሳ", "ሀዋሳ", "ጉዞ", "መዳረሻ", "መኪና", "ትራንስፖርት", "ምግብ", "ውሃ",
    "ቲሸርት", "ቲሽርት", "መቼ", "ቀን", "ሚኒስትሪ", "ቅዳሜ",
    "hawassa", "hawasa", "trip", "travel", "destination", "transport", "bus",
    "food", "water", "t-shirt", "tshirt", "shirt", "when", "date", "schedule",
]

_ORGANIZER_KEYWORDS = [
    "አስተባባሪ", "ሀላፊ", "ኃላፊ", "መሪ", "ገንዘብ ያዥ", "አስተዳዳሪ", "አድሚን",
    "ገንዘብ ማነው ሚይዘው", "ገንዘብ የሚይዘው", "ብር ሚይዘው", "ብር የሚይዘው", "ገንዘብ ያዥ ማነው",
    "organizer", "organizers", "coordinator", "admin", "admins", "leader",
    "treasurer", "cashier", "who runs", "who is in charge", "who holds the money",
    "registration officer",
]

_DECISION_KEYWORDS = [
    "ውሳኔ", "ደንብ", "ህግ", "ሕግ", "እርግጠኛ", "ተረጋግጧል", "ተወስኗል", "ሴቶች",
    "ወንዶች", "decision", "rule", "rules", "policy", "confirmed", "sure",
    "verified", "certain", "official", "approved", "girls", "female",
]

_PROJECT_KEYWORDS = [
    "ፕሮጀክት", "ስንብት", "አልጀብርቲ", "አላማ", "ዓላማ", "ሃላባ", "ቁሊቶ",
    "project", "farewell", "aljeberti", "purpose", "about",
]

_SCHOOL_KEYWORDS = [
    "ሂሳብ", "ማቲማቲክስ", "ሳይንስ", "እንግሊዝኛ", "ማህበራዊ", "ፈተና", "የቤት ስራ",
    "መምህር", "አስተማሪ", "ክፍል", "ትምህርት", "መጽሐፍ", "ደብተር", "ምረቃ", "ጥናት",
    "math", "mathematics", "science", "english", "social studies", "exam",
    "test", "quiz", "homework", "teacher", "class", "school", "study", "grade 8",
]

_ESCALATION_KEYWORDS = [
    "dispute", "refund", "scam", "hack", "stolen", "missing money", "complaint",
    "safety", "accident", "legal", "lawyer", "police", "threat",
    "ተመላሽ", "የት ገባ", "ተሰረቀ", "አደጋ", "ሃክ", "ቅሬታ", "አቤቱታ", "ክርክር", "ህግ",
    "ፖሊስ", "ገንዘብ ጠፋ", "አስተዳዳሪ አነጋግር",
]


def _has_any(lower: str, keywords: list[str]) -> bool:
    return any(kw in lower for kw in keywords)


def is_financial_query(text: str) -> bool:
    if not text:
        return False
    return _has_any(text.lower(), _PAYMENT_KEYWORDS)


def is_ambiguous_payment_query(text: str) -> bool:
    cleaned = text.strip().lower().rstrip("?.!")
    return cleaned in {"ስንት ብር ነው", "ስንት ነው", "how much", "how much is it", "sint new", "sint birr"}


def needs_human_escalation(text: str) -> tuple[bool, str]:
    if not text:
        return False, ""
    lower = text.lower()
    for kw in _ESCALATION_KEYWORDS:
        if kw in lower:
            if kw in {"refund", "ተመላሽ", "የት ገባ", "stolen", "missing money", "ተሰረቀ", "ገንዘብ ጠፋ"}:
                return True, "financial_dispute"
            if kw in {"safety", "accident", "አደጋ", "police", "ፖሊስ", "threat"}:
                return True, "safety_concern"
            if kw in {"hack", "ሃክ", "scam"}:
                return True, "security_incident"
            if kw in {"complaint", "ቅሬታ", "አቤቱታ"}:
                return True, "complaint"
            return True, "admin_review"
    return False, ""


from bot_core.knowledge.directory import (
    has_teacher_signal,
    is_class_behavior_query,
    is_class_role_query,
    is_class_roster_query,
    is_restricted_student_pii_request,
)


def detect_intent(text: str) -> Intent:
    """
    Classify user message into explicit intents.
    CRITICAL RULE: Casual messages, greetings, and emoji reactions MUST NEVER
    be routed to knowledge retrieval.
    """
    if not text or not text.strip():
        return Intent.UNKNOWN

    stripped = text.strip()
    lower = stripped.lower()

    # 0. Restricted PII requests (Fayda ID / mother's name) -> strict privacy refusal!
    if is_restricted_student_pii_request(stripped):
        return Intent.RESTRICTED_PII

    # 1. Pure emoji reactions (e.g., "😂", "🤣🤣")
    if _EMOJI_ONLY_RE.match(stripped):
        return Intent.JOKE

    # 2. Pure greetings
    if _GREETING_RE.match(stripped):
        return Intent.GREETING

    # 3. Serious complaints & disputes ALWAYS take priority
    if _has_any(lower, _COMPLAINT_KEYWORDS):
        return Intent.COMPLAINT

    # 3b. Disambiguate Amharic "ሂሳብ" (Math vs Money/Account)
    if "ሂሳብ" in lower and any(w in lower for w in ("ጨረሳችሁ", "ጨረስክ", "ጥናት", "ፈተና", "የቤት ስራ", "ክፍል", "መምህር", "ደብተር", "መጽሐፍ")):
        return Intent.SCHOOL_EDUCATION

    # 3b2. Classroom behavior / noise questions (MUST run BEFORE STUDENT_INFO so
    #      "ረባሽ አንድ ተማሪ ንገረኝ" NEVER gets misread as a student named "ረባሽ አንድ"!)
    if is_class_behavior_query(stripped):
        return Intent.CLASS_BEHAVIOR

    # 3b3. Approved class roster & monitor/leader role queries (DB-first!)
    if is_class_role_query(stripped) or is_class_roster_query(stripped):
        return Intent.STUDENT_INFO

    # 3c. Teacher directory lookups (strictly separated from students!)
    if has_teacher_signal(stripped):
        return Intent.TEACHER_INFO

    # 3d. Student profile lookups (Amharic, English, AND Latin-script Amharic/translit!
    #     Exclude payment queries like 'ስንት ልጆች ከፍለዋል' / 'ስንተ ተማሪ ከፍሏል'!)
    if any(p in lower for p in (
        "tell me about", "who is ", "who's ", "do you know", "how many ",
        "ስለ ", "ስለተማሪ", "ስለ ተማሪ",
        "ታውቃለህ", "ታውቃለሽ", "ታውቀዋለህ", "ታውቃታለህ", "አታውቅም", "አታውቃትም",
        "ችሎታ", "talent", "ማናት", "ማነች", "ማነው", "ማን ናት", "ንገረኝ",
        "ይቀመጣል", "የሚቀመጠው", "አጠገብ", "who sits with", "seatmate",
        "በፕሮግራሙ ተሳታፊ", "ተሳታፊ ናት", "ተሳታፊ ነው",
        "tawqaleh", "tawkaleh", "tawqewaleh", "tawkataleh", "atawqim",
        "mibal", "yemibal", "mibalun", "yemitbal", "temari",
    )) or (
        ("ስንት " in lower or "ስንተ " in lower or "sint " in lower or "snt " in lower)
        and not _has_any(lower, _PAYMENT_KEYWORDS)
        and not _has_any(lower, _REGISTRATION_KEYWORDS)
        and not _has_any(lower, _TRIP_KEYWORDS)
    ):
        if (
            not _has_any(lower, _PAYMENT_KEYWORDS)
            and "ከፍ" not in lower
            and "pay" not in lower
            and not _has_any(lower, _TRIP_KEYWORDS)
            and not _has_any(lower, _PROJECT_KEYWORDS)
            and not _has_any(lower, _ORGANIZER_KEYWORDS)
        ):
            return Intent.STUDENT_INFO

    # 3d2. Ethiopian shorthand 'አ/ሰላም' -> student name 'አብዱሰላም' (NEVER 'ወአለይኩም ሰላም'!)
    if "አ/ሰላም" in stripped or "አ/ሰ" in stripped:
        return Intent.STUDENT_INFO

    # 3e. Religious / spiritual questions ('ዚክር', 'ዱአ', 'ጁሙአ', 'ረጀብ', 'ሱረቱል ካህፍ', 'ሶላት')
    #     NEVER route 'ለብር ዚክር' to Telebirr/Cash payment rules!
    if any(w in lower for w in ("ዚክር", "ዱአ", "ጁሙአ", "ጁምአ", "ሱረቱል", "ካህፍ", "ረጀብ", "ሶላት", "ሰገድክ", "ቁርኣን", "zikr", "dua", "jummah", "jumu'ah", "surah")):
        return Intent.CASUAL_CONVERSATION

    # 4. Specific project/factual intents
    #    Check ORGANIZER_INFORMATION BEFORE PAYMENT_INFORMATION so 'ገንዘብ ማነው ሚይዘው'
    #    answers with the actual treasurer (Abdulhafiz) instead of refusing!
    if _has_any(lower, _ORGANIZER_KEYWORDS):
        return Intent.ORGANIZER_INFORMATION

    if _has_any(lower, _PAYMENT_KEYWORDS) or any(p in lower for p in ("ከፈለች", "ከፈለ?", "ስንት ከፈለ", "ክፍያ ቼክ")):
        return Intent.PAYMENT_INFORMATION

    if _has_any(lower, _REGISTRATION_KEYWORDS):
        return Intent.STUDENT_REGISTRATION

    if _has_any(lower, _TRIP_KEYWORDS):
        return Intent.TRIP_INFORMATION

    if _has_any(lower, _DECISION_KEYWORDS):
        return Intent.PROJECT_DECISION

    if _has_any(lower, _PROJECT_KEYWORDS):
        return Intent.PROJECT_INFORMATION

    if _has_any(lower, _SCHOOL_KEYWORDS):
        return Intent.SCHOOL_EDUCATION

    # 5. Casual conversation (checked BEFORE joke so "እንዴት ነው 😂" is CASUAL or JOKE, never PROJECT)
    if _has_any(lower, _CASUAL_PATTERNS):
        if any(h in lower for h in ("😂", "🤣", "😜", "😆")):
            return Intent.JOKE
        return Intent.CASUAL_CONVERSATION

    # 5b. Very short / gibberish / keyboard-mash messages (e.g. "Ggg", "asdf") -> CASUAL_CONVERSATION in Amharic!
    if re.fullmatch(r"[a-zA-Z]{2,6}", stripped) and len(set(lower)) <= 2:
        return Intent.CASUAL_CONVERSATION

    # 6. Joke markers with no project keywords
    if _has_any(lower, _HUMOR_KEYWORDS):
        return Intent.JOKE

    return Intent.UNKNOWN


def classify_tone(text: str) -> str:
    """Backward-compatible tone helper derived from detect_intent()."""
    intent = detect_intent(text)
    if intent == Intent.GREETING:
        return "greeting"
    if intent == Intent.COMPLAINT:
        return "serious_complaint"
    if intent == Intent.PAYMENT_INFORMATION:
        return "serious_financial"
    if intent == Intent.JOKE:
        return "joke"
    if intent == Intent.CASUAL_CONVERSATION:
        return "casual"
    if text and any(h in text.lower() for h in _HUMOR_KEYWORDS):
        return "joke"
    return "normal"
