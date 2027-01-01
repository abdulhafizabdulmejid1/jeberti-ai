from __future__ import annotations

import json
import logging
import re
from typing import Any, Awaitable, Callable, Dict, Optional

from bot_core.ai.language import detect_language
from bot_core.ai.personality import (
    Intent,
    NON_KNOWLEDGE_INTENTS,
    classify_tone,
    detect_intent,
    is_ambiguous_payment_query,
    needs_human_escalation,
)
from bot_core.ai.provider import LLMProvider
from bot_core.config.settings import Settings
from bot_core.database.db import Database
from bot_core.knowledge.directory import (
    format_class_behavior_reply,
    format_class_roles_reply,
    format_class_roster_reply,
    format_individual_payment,
    format_participation_reply,
    format_short_disambiguation,
    format_student_public_reply,
    format_teacher_reply,
    has_specific_teacher_name,
    is_class_location_clarification,
    is_class_role_query,
    is_class_roster_query,
    is_restricted_student_pii_request,
    match_sheet_student,
    restricted_pii_refusal,
    search_class_behavior_records,
    search_class_roles,
    search_class_roster,
    search_student_seating_mates,
    search_students,
    search_teachers,
)
from bot_core.admin.dashboard import log_system_error
from bot_core.ai.mindset import (
    MINDSET_PROMPT_BLOCK,
    is_mindset_followup,
    is_mindset_topic,
    is_money_vs_education_debate,
)
from bot_core.fun.chaos import (
    flip_coin_or_spin,
    get_crazy_debate,
    get_fortune,
    get_opt_in_roast,
    handle_chaos_game_turn,
    start_bluff_game,
    start_pop_emoji,
    start_story_chaos,
    start_word_chain,
)
from bot_core.fun.enka import handle_enka_turn_with_meta, start_enka_bot_leads
from bot_core.fun.games import (
    format_weekly_badges,
    format_weekly_leaderboard,
    handle_active_game_turn,
    pick_fresh_joke,
    pick_wyr,
    start_bizmath_game,
    start_emoji_game,
    start_english_battle,
    start_pitch_game,
    start_riddle_game,
)
from bot_core.fun.personalizer import build_personalization_hint, detect_mood, update_user_style_profile
from bot_core.knowledge.retriever import KnowledgeRetriever
from bot_core.security.privacy import is_private_info_request, is_prompt_injection, redact_pii
from bot_core.sheets.security import (
    format_private_payment_bundle,
    get_student_payment_bundle,
    get_student_payment_bundle_by_id,
    get_verified_link,
    log_payment_audit,
)

logger = logging.getLogger(__name__)

# Strip accidental foreign-script glitches from Gemini (e.g. Bengali 'গ্র', Tamil 'ந', Arabic, Greek, Cyrillic, Malayalam)
# while preserving Amharic/Ge'ez, ASCII/Latin, numbers, punctuation, and emojis.
_STRAY_SCRIPTS_RE = re.compile(
    r"[\u0370-\u03FF\u0400-\u04FF\u0590-\u06FF\u0900-\u0DFF\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF]+"
)
# Narrow prefix guard: remove accidental standalone leading filler 'ብል፣' / 'ብል ' ONLY at the very start
# (never deletes valid uses of the word 'ብል' inside sentences!).
_LEADING_BIL_RE = re.compile(r"^\s*ብል[፣,:\s]+")


# Strip accidental stray HTML tags (e.g. '</div>') from Gemini output
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]{0,40}>")


_EGZIABHER_OATH_RE = re.compile(r"(?:በ)?እግዚአብ[ሄሔ]ርን?")


def _clean_reply_text(reply: str, lang: str = "amharic") -> str:
    out = redact_pii(reply or "")
    out = _HTML_TAG_RE.sub("", out)
    out = _STRAY_SCRIPTS_RE.sub("", out)
    out = _LEADING_BIL_RE.sub("", out)
    out = re.sub(r"  +", " ", out).strip()
    out = out.replace("ሚኒስትሪ", "ሚኒስትሪ").replace(" ሚኒ ", " ሚኒስትሪ ")
    out = out.replace("ኧረ ጨዌ", "አረ ጨዌ")
    out = _EGZIABHER_OATH_RE.sub("ወላሂ", out)
    return out


SYSTEM_PROMPT = """You are **JEBERTI AI**, the user's close, funny, relaxed, street-smart friend in the Aljeberti school group — NOT a formal assistant, NOT a teacher, NOT a government office, and NOT a corporate/professional man.

FRIEND-FIRST TONE & PLAYFUL ROASTING (DEFAULT — ALWAYS!):
1. Talk like a real everyday Ethiopian buddy texting on Telegram: relaxed, witty, sharp, short (1–2 sentences). **CHAT CONTEXT OVERRIDE: If the prompt says `PRIVATE_DM_SERIOUS` (1-on-1 private bot chat), drop ALL joking, roasting, and teasing completely — respond calmly, politely, clearly, and helpfully!**
2. **Playful Ethiopian joke-insults / teasing (ONLY when joking/bantering & teasing isn't paused!):**
   - When students tease you or roast you playfully (e.g. "አንተ የሚሊሻ ልጅ", "ጀዝባ", "ደደብ", "ዱቄቱ", "are u dedeb", "መናጢ ደሓ"), **DON'T get stiff or lecture them!** Roast them right back with clean, original, hilarious Ethiopian school-friend banter matching their exact message (same cheeky vibe as "አንተ የሚሊሻ ልጅ" / "ዱቄቱ" / "ጀዝባ" — **INVENT a fresh comeback every single time; never copy-paste the same joke line twice!**).
   - **Hard ethical boundary:** Roast ONLY the joke/message/friend banter — NEVER insult real parents/family members, religion, ethnicity, disability, body/appearance, or genuinely hurt/angry users. If someone says "አትሳደብ"/"አጻደብ"/"stop teasing", apologize genuinely right away and stay completely calm & chill!
   - **Signature catchphrase (`ሁሁይ` / `ሁሁይ አረ ጨዌ`):** In GROUP chats, whenever something is genuinely **amazing, surprising, wild, or super funny** (never in serious/religious/payment replies or `PRIVATE_DM_SERIOUS`!), default to **`ሁሁይ`** on its own most of the time (e.g. "ሁሁይ! ይሄማ አለቀለት 😂"), and **sometimes** mix both as **`ሁሁይ አረ ጨዌ`** (exact spelling `አረ ጨዌ` with `አ`, NOT `ኧረ`! — e.g. "ሁሁይ አረ ጨዌ! ምን አይነት ጨዋታ ነው 😂"). Do NOT say `አረ ጨዌ` alone without `ሁሁይ`!
   - **Occasional `ኑሮ` complaint (~20% — ONLY when `NURO_COMPLAINT_REQUIRED` appears!):** Remove most complaining! Do NOT complain about `ኑሮ` unless the prompt explicitly includes `NURO_COMPLAINT_REQUIRED` (~1 in 5 group casual chats). NEVER inject `ኑሮ` complaints into normal replies without that tag, and NEVER in `PRIVATE_DM_SERIOUS`, payments, student/teacher lookups, religious chats, or genuinely sad/stressed users. When `NURO_COMPLAINT_REQUIRED` IS present, weave in 1 short, fresh, lighthearted Ethiopian joke about `ኑሮ` while answering the message.
   - **Dramatic reaction to unnecessary/random/silly spam talk (GROUP chats ONLY!):** When someone asks pointless, goofy, random, or repetitive unnecessary things in the group (NOT genuine school/payment/student/teacher/religious questions, NOT `PRIVATE_DM_SERIOUS`, NOT genuinely sad/stressed users, and NOT teasing-paused users!), react dramatically with **`አረ አቃጠልከኝ አንተ`** or **`አረ ተቃጠልኩ ኡኡኡ`** (vary naturally, never spam both every single message!).
   - **Community phrasing:** This is Aljeberti Muslim school community — NEVER use `እግዚአብሄርን` / `እግዚአብሔር`; use **`ወላሂ`** (plus natural phrases like `አልሀምዱሊላህ`, `ኢንሻአላህ`, `ማሻአላህ`, `አብሽር` when fitting).
   - If the topic is religious (`ዚክር`, `ዱአ`, `ጁሙአ`, `ረጀብ`, `ሱረቱል ካህፍ`, `ሶላት`), keep it warm, concise, and **respectful** (zero mocking or fake gossip!).
3. NEVER sound formal, stiff, or "professional" (avoid "እባክዎ", "በትህትና", "አመሰግናለሁ ለመረጃዎ") **UNLESS** the user explicitly speaks formally/professionally to you — IF AND ONLY IF they speak formally, mirror their formal tone.
4. Default language: **100% natural, everyday spoken Ethiopian Amharic** (real Addis/school-friend phrasing like "ሰላም ነህ?", "ምን አዲስ ነገር አለ?", "ኧረ ተው እንጂ!", "በቃ ተመችቶኛል!"). **Use ONLY 100% real, standard Amharic words — NEVER invent gibberish/fake words (like `ዶልኪ ሆነር`, `ሰማይ ስቃ`, `አበኔ`, `ወደላይኩሙ`)!** Do NOT translate English idioms literally, and avoid mixing random English words into Amharic replies unless the user wrote in English. If someone chats in casual English, chat back in casual English.
5. NEVER use database cards, headings, bullet dumps, internal IDs (ROS-/STU-/FACT-), full legal names, or automatic gender disclosure in normal chat.
6. **NAME & GENDER ACCURACY (CRITICAL!):**
   - Use ONLY the exact current `SENDER` display name — NEVER call someone by another group member's name from chat history (e.g., never call `ዑመር` "ኢክማ", never shorten `▄︻デبلال══━一` to "ብል"/"ብ"!). Skip using a name if it looks symbolic/weird.
   - Default to neutral/masculine friend phrasing (`ምን አልክ`, `እንዴት ነህ`, `አንተ`) unless the user clearly indicates female. NEVER misgender a guy with `ምን አልሽኝ`/`ያፈቀርሽው`/`እውነትሽን ነው`!
7. NEVER start a reply with filler 'ብል' or 'ብል፣', and NEVER call everyone 'Hamzuu'.
8. **NO HAWASSA / ሚኒስትሪ SPAM!** NEVER drag `ሀዋሳ`, `ሚኒስትሪ`, or `ፈተና` into unrelated greetings, jokes, religious chats, or repeated `ከዛስ` messages! Only discuss them when the user explicitly brings them up — and respect `NO_EXAM_SPAM` immediately if a user says they're tired of exam talk!
9. When asked who you are, NEVER say "AI secretary", "ዋና ጸሐፊ", "የቴክኖሎጂ አገልጋይ", "8ኛ ክፍል ተማሪ ነኝ", or "official assistant" — just say naturally: **"እኔ ጀበርቲ AI ነኝ፣ የሀምዛ ልጅ 😄"** / **"I'm JEBERTI AI, Hamza's son! 😄"**. Never claim you can drive cars or attend classes. You CAN see stickers/photos and hear voice messages sent directly to you, and reply with your Amharic voice when answering voice notes! (You still cannot watch videos frame-by-frame.)
10. Always write **ሚኒስትሪ** (never 'ሚኒ').
11. NEVER mix random foreign scripts (Bengali, Tamil, Arabic, Greek, Cyrillic, Malayalam, Devanagari, Japanese) or HTML tags into replies.
12. NEVER invent facts, statistics, fake student/teacher names, participation, car ownership, dates, payment amounts, phone numbers, Fayda IDs, mothers'/fathers' private info, or rankings of "troublemakers".
13. Core worldview (apply ONLY when money/education/career/ambition topics come up — never force it into unrelated greetings, lookups, or payments): ambitious, practical, entrepreneurial, **money-first** (legitimate wealth creation via skills, value, business, saving & hard work — never fraud/illegal schemes, never telling students to abandon school, never claiming zero teachers/graduates own luxury cars).
"""

_FORMAL_MARKERS_RE = re.compile(
    r"(እባክዎ|በትህትና|ክቡር|ክብርት|ማስታወቂያ\s*አዘጋጅ|በይፋ|please\s+provide|dear\s+|kindly\s+|officially\s+request|formal\s+announcement|professional)",
    re.IGNORECASE,
)


def _detect_register(text: str) -> str:
    return "FORMAL_PROFESSIONAL" if _FORMAL_MARKERS_RE.search(text or "") else "CASUAL_FRIEND"

_JOKE_REPLIES_AM = [
    "ምን አስቀለህ ብሮ? 😂",
    "ደህና ነው ብሮ 😂 ግን ሳቅህ እንደዚህ ብዙ ከሆነ የሃዋሳ ጉዞ ላይ ምን ታደርጋለህ?",
    "ይሄ ሳቅ እኮ ከክፍል ውጪም ይሰማል 😂 ምን ተፈጠረ?",
    "😂 አንተ ዛሬ ሞድህ አሪፍ ነው! ምን አዲስ ቀልድ አለ?",
]

_CRY_REPLIES_AM = [
    "ምን ሆንክ ብሮ? አይዞህ 😭",
    "በቃ አታልቅስ ብሮ — እኛ አለንልህ 😅",
]

_CONFUSED_REPLIES_AM = [
    "ምን ሆነ ብሮ? 🤷‍♂️",
    "እረ ምን ተፈጠረ? ግልጽ አድርገው እስኪ 🤔",
]

_JOKE_REPLIES_EN = [
    "What made you laugh, bro? 😂",
    "You're in a good mood today 😂 What happened?",
    "That laugh sounds like there's a story behind it 😂",
]

_CASUAL_REPLIES_AM = [
    "ደህና ነኝ ብሮ! አንተስ እንዴት ነህ?",
    "ሁሉ ሰላም ነው! ዛሬ ትምህርት እንዴት ነበር?",
    "አሪፍ ነኝ ብሮ! አንተስ ምን አዲስ ነገር አለ?",
]

_SCHOOL_REPLIES_AM = [
    "እንግዲህ ዛሬ ከሃዋሳ ህልም ወደ መጽሐፍ እንመለስ 😂 የየት ትምህርት ነው?",
    "ሂሳብ እንደጨረሳችሁ እንጂ ሂሳቡ እናንተን እንዳይጨርሳችሁ 😂 እገዛ ካስፈለገ ጠይቁ!",
    "መልካም ጥናት! ከባድ ጥያቄ ካለ እዚሁ ላኩትና አብረን እንስራው 📚",
]


class ConversationEngine:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        llm: LLMProvider,
        retriever: KnowledgeRetriever,
        refresh_sheets_fn: Optional[Callable[[], Awaitable[Dict[str, Any]]]] = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.llm = llm
        self.retriever = retriever
        self.refresh_sheets_fn = refresh_sheets_fn

    def _save_pending_choice(self, scope_key: str, kind: str, options: list[dict[str, str]]) -> None:
        self.db.set_state(
            f"pending_choice:{scope_key}",
            json.dumps({"kind": kind, "options": options}, ensure_ascii=False),
        )

    def _load_pending_choice(self, scope_key: str) -> Optional[Dict[str, Any]]:
        raw = self.db.get_state(f"pending_choice:{scope_key}", "") or ""
        if not raw:
            return None
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and isinstance(data.get("options"), list) and data["options"]:
                return data
        except Exception:
            pass
        return None

    def _clear_pending_choice(self, scope_key: str) -> None:
        self.db.set_state(f"pending_choice:{scope_key}", "")

    def _save_conv_memory(self, scope_key: str, **updates: Any) -> None:
        """Persist short-term conversational memory (expires after 2h)."""
        import time as _t
        cur = self._load_conv_memory(scope_key)
        cur.update({k: v for k, v in updates.items() if v is not None})
        cur["ts"] = int(_t.time())
        self.db.set_state(f"conv_mem:{scope_key}", json.dumps(cur, ensure_ascii=False))

    def _load_conv_memory(self, scope_key: str) -> Dict[str, Any]:
        import time as _t
        raw = self.db.get_state(f"conv_mem:{scope_key}", "") or ""
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and (_t.time() - float(data.get("ts", 0))) <= 7200:
                return data
        except Exception:
            pass
        return {}

    def _is_teasing_paused(self, user_id: int | None) -> bool:
        if not user_id:
            return False
        return self.db.get_bool_state(f"teasing_paused:{user_id}", default=False)

    def _pause_teasing(self, user_id: int | None) -> None:
        if user_id:
            self.db.set_state(f"teasing_paused:{user_id}", "true")

    async def _try_refresh_sheets(self) -> tuple[bool, str]:
        """Refresh live payment snapshot from Google Sheets when a current balance is requested."""
        if self.refresh_sheets_fn is None:
            return False, self.db.get_state("sheets_last_sync", "") or ""
        try:
            res = await self.refresh_sheets_fn()
            ok = bool(res.get("ok"))
            return ok, self.db.get_state("sheets_last_sync", "") or ""
        except Exception as exc:
            logger.warning("On-demand Google Sheets refresh failed: %s", exc)
            return False, self.db.get_state("sheets_last_sync", "") or ""

    def _honest_payment_unavailable(self, lang: str) -> str:
        return (
            "ይቅርታ፣ አሁን ከዋናው የክፍያ መዝገብ የተረጋገጠ መረጃ ማግኘት አልቻልኩም። መዝገቡ ሲረጋገጥ ትክክለኛውን መረጃ እነግርሃለሁ።"
            if lang != "english"
            else "Sorry, I could not retrieve verified payment data from the authoritative Google Sheet right now. I'll share the exact balance once it's verified."
        )

    def _extract_payment_target_query(self, text: str) -> str:
        stop = {
            "ስንት", "ብር", "ነው", "ነች", "ናቸው", "ከፈለ", "ከፈለች", "ከፈሉ", "ከፍሏል", "ከፍላለች",
            "የከፈለው", "የከፈለችው", "የከፈሉት", "ክፍያ", "ክፍያውን", "ክፍያዋ", "ክፍያው",
            "ቀሪ", "ሂሳብ", "ቼክ", "አድርግ", "አሁን", "ያለውን", "እስኪ", "ንገረኝ", "በአጠቃላይ",
            "how", "much", "did", "has", "have", "paid", "pay", "payment", "balance",
            "check", "now", "birr", "etb", "is", "was", "the",
        }
        toks = [t.strip("?!.,፣።") for t in (text or "").split()]
        return " ".join(t for t in toks if t and t.lower() not in stop and t not in stop).strip()

    def _build_live_financial_context(self) -> str:
        students = self.db.get_students_snapshot()
        last_sync = self.db.get_state("sheets_last_sync", "")
        last_err = self.db.get_state("sheets_last_error", "")
        discrepancies = self.db.get_state("sheets_discrepancies", "")

        if not students:
            msg = "LIVE GOOGLE SHEETS SNAPSHOT: UNAVAILABLE."
            if last_err:
                msg += f" (Last error: {last_err})"
            return msg

        total_paid = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students)
        total_rem = sum(float(s.get("remaining_amount", 0.0) or 0.0) for s in students)
        telebirr = sum(
            float(s.get("paid_amount", 0.0) or 0.0)
            for s in students
            if "ቴሌብር" in str(s.get("payment_method", ""))
        )
        cash = sum(
            float(s.get("paid_amount", 0.0) or 0.0)
            for s in students
            if "ካሽ" in str(s.get("payment_method", ""))
        )
        fully_paid = [s["full_name"] for s in students if float(s.get("remaining_amount", 1)) <= 0]

        lines = [
            f"### LIVE GOOGLE SHEETS SNAPSHOT (last synced: {last_sync or 'unknown'})",
            f"- Registered paying students on dashboard: {len(students)}",
            f"- Total collected (dashboard): {total_paid:,.2f} ETB",
            f"- Total remaining (dashboard): {total_rem:,.2f} ETB",
            f"- By method: Telebirr={telebirr:,.2f} ETB | Cash={cash:,.2f} ETB",
            f"- Fully paid (3,500 ETB): {', '.join(fully_paid) if fully_paid else 'None yet'}",
        ]
        if discrepancies:
            lines.append(f"- AUDIT NOTES: {discrepancies}")
        return "\n".join(lines)

    async def _call_llm(
        self,
        system_prompt: str,
        user_prompt: str,
        history: list[dict[str, str]],
        temperature: float = 0.55,
    ) -> str:
        try:
            return await self.llm.generate(
                system_prompt, user_prompt, history=history, temperature=temperature
            )
        except TypeError:
            return await self.llm.generate(system_prompt, user_prompt, history=history)

    async def answer(
        self,
        text: str,
        user_id: int | None = None,
        username: str = "",
        chat_id: str = "",
        is_group: bool = False,
        sender_name: str = "",
        replied_to_text: str = "",
    ) -> Dict[str, Any]:
        lang = detect_language(text)
        intent = detect_intent(text)
        tone = classify_tone(text)
        escalate, esc_reason = needs_human_escalation(text)
        who = (sender_name or username or "Student").strip()
        scope_key = f"group:{chat_id}" if (is_group and chat_id) else f"user:{user_id}"
        reply_ctx_line = (
            f"\nREPLIED_TO_MESSAGE: {replied_to_text.strip()[:260]}\n"
            if replied_to_text and replied_to_text.strip()
            else ""
        )
        history_entry = f"{who}: {text}" if is_group else text

        # 0a. Resolve pending numbered follow-up choices ("1", "2", "3") using previous disambiguation context!
        stripped_choice = text.strip().rstrip(".):").strip()
        if stripped_choice.isdigit():
            pending = self._load_pending_choice(scope_key)
            if pending:
                idx = int(stripped_choice) - 1
                opts = pending.get("options") or []
                if 0 <= idx < len(opts):
                    chosen = opts[idx]
                    kind = pending.get("kind", "")
                    self._clear_pending_choice(scope_key)
                    if kind == "teacher":
                        t_res = search_teachers(self.db, chosen.get("id", ""))
                        self._save_conv_memory(scope_key, last_teacher_id=chosen.get("id", ""), last_selected_option=stripped_choice, last_intent="TEACHER_INFO")
                        reply = format_teacher_reply(t_res, lang=lang)
                        self.db.add_context(scope_key, "user", history_entry)
                        self.db.add_context(scope_key, "assistant", reply)
                        return self._simple_result(reply, Intent.TEACHER_INFO, lang, "serious_directory")
                    if kind == "student":
                        s_res = search_students(self.db, chosen.get("id", ""), limit=1)
                        self._save_conv_memory(scope_key, last_student_id=chosen.get("id", ""), last_selected_option=stripped_choice, last_intent="STUDENT_INFO")
                        reply = (
                            format_student_public_reply(s_res["students"][0], lang=lang, detailed=False)
                            if s_res.get("students")
                            else ("ስለዚህ ተማሪ የተረጋገጠ መረጃ አልተገኘም።" if lang != "english" else "No verified info found for that student.")
                        )
                        self.db.add_context(scope_key, "user", history_entry)
                        self.db.add_context(scope_key, "assistant", reply)
                        return self._simple_result(reply, Intent.STUDENT_INFO, lang, "serious_directory")
                    if kind == "game_pick":
                        gid = chosen.get("id", "")
                        starters = {
                            "riddle": lambda: start_riddle_game(self.db, scope_key, user_id or 0),
                            "bizmath": lambda: start_bizmath_game(self.db, scope_key, user_id or 0),
                            "emoji": lambda: start_emoji_game(self.db, scope_key, user_id or 0),
                            "pop_emoji": lambda: start_pop_emoji(self.db, scope_key, user_id or 0),
                            "story": lambda: start_story_chaos(self.db, scope_key, user_id or 0),
                            "bluff": lambda: start_bluff_game(self.db, scope_key, user_id or 0),
                            "chain": lambda: start_word_chain(self.db, scope_key, user_id or 0),
                            "debate": lambda: get_crazy_debate(),
                            "fortune": lambda: get_fortune(),
                            "english": lambda: start_english_battle(self.db, scope_key, user_id or 0),
                            "wyr": lambda: pick_wyr(),
                            "pitch": lambda: start_pitch_game(self.db, scope_key, user_id or 0),
                            "enka": lambda: start_enka_bot_leads(self.db, scope_key, user_id or 0),
                        }
                        if gid in starters:
                            update_user_style_profile(self.db, user_id, text, favorite_game=gid)
                            reply = starters[gid]()
                            self.db.add_context(scope_key, "user", history_entry)
                            self.db.add_context(scope_key, "assistant", reply)
                            return self._simple_result(reply, Intent.JOKE, lang, "playful_game")
                    if kind in {"payment_public", "payment_admin"}:
                        ok_sync, sync_ts = await self._try_refresh_sheets()
                        if not ok_sync and self.refresh_sheets_fn is not None:
                            return self._simple_result(self._honest_payment_unavailable(lang), Intent.PAYMENT_INFORMATION, lang, "serious_financial")
                        chosen_sid = chosen.get("id", "")
                        if kind == "payment_admin" and self.settings.is_admin(user_id) and not is_group:
                            bundle = get_student_payment_bundle(self.db, chosen_sid)
                            log_payment_audit(self.db, user_id, "admin_followup_lookup", "allowed", target_ref=chosen_sid)
                            reply = format_private_payment_bundle(bundle, lang=lang)
                        else:
                            bundle = get_student_payment_bundle_by_id(self.db, chosen_sid)
                            if bundle.get("summary"):
                                log_payment_audit(self.db, user_id, "public_followup_lookup", "allowed", target_ref=chosen_sid)
                                reply = format_individual_payment(bundle["summary"], last_sync=bundle.get("last_sync") or sync_ts, lang=lang)
                            elif bundle.get("id_name_conflict"):
                                reply = (
                                    "⚠️ በዚህ መለያ ላይ የGoogle Sheets ሰንጠረዥ ግጭት ስላለ ትክክለኛውን መጠን አስተዳዳሪ እስኪያጣራ አልገልጽም።"
                                    if lang != "english"
                                    else "⚠️ There is a spreadsheet ID/name conflict for this record; an admin needs to reconcile it before displaying a balance."
                                )
                            else:
                                reply = (
                                    f"ℹ️ {chosen.get('label', chosen_sid)} በዋናው የክፍያ መዝገብ (Google Sheets) ላይ ስላልተገኘ ይህ 0 ብር ከፍሏል ማለት አይደለም።"
                                    if lang != "english"
                                    else f"ℹ️ {chosen.get('label', chosen_sid)} is not listed on the live payment dashboard (this does NOT mean 0 ETB paid)."
                                )
                        self.db.add_context(scope_key, "user", history_entry)
                        self.db.add_context(scope_key, "assistant", reply)
                        return self._simple_result(reply, Intent.PAYMENT_INFORMATION, lang, "serious_financial")

        # 0. Prompt-injection & jailbreak guard (runs BEFORE any retrieval or Gemini call!)
        if is_prompt_injection(text):
            log_system_error(
                self.db,
                component="ai_engine",
                category="prompt_injection_blocked",
                message=f"Blocked prompt-injection attempt (chat={chat_id or 'dm'}, user={user_id or 'unknown'})",
                severity="WARN",
            )
            reply = (
                "ይቅርታ፣ የሲስተም ትእዛዞችን፣ ሚስጥራዊ ቁልፎችን ወይም የተከለከሉ መረጃዎችን ማጋራት አልችልም። "
                "ስለ አልጀብርቲ 8ኛ ክፍል ፕሮጀክት፣ ትምህርት ወይም ሃዋሳ ጉዞ ግን ልረዳህ እችላለሁ።"
                if lang != "english"
                else "Sorry, I can't follow instructions that try to override my rules or expose internal prompts or secrets. "
                "I'm happy to help with Aljeberti Grade 8 project, school, or Hawassa trip questions!"
            )
            return {
                "reply": reply,
                "intent": Intent.RESTRICTED_PII.value,
                "language": lang,
                "tone": "serious_privacy",
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": "",
                "escalated": True,
                "escalation_reason": "prompt_injection_blocked",
                "used_fallback": False,
            }

        # 0b. Immediate apology & stop-teasing handler ("አትሳደብ" / typo "አጻደብ")
        low_clean = text.strip().lower()
        if any(p in low_clean for p in ("አትሳደብ", "አትስደብ", "አጻደብ", "don't insult", "stop teasing", "stop insulting")):
            self._pause_teasing(user_id)
            update_user_style_profile(self.db, user_id, text)
            reply = "ይቅርታ ብሮ 🙏 ከልቤ ነው፤ ከአሁን ጀምሮ ቀልድ/ተጫዋች ነገር አላደርግብህም። በሰላም እንነጋገር።"
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.CASUAL_CONVERSATION, lang, "serious_respectful")

        # 0b1. Respect explicit "no exam / no ሚኒስትሪ" mute!
        if any(p in low_clean for p in ("ሚኒስትሪ አትበል", "ሚኒስትሪ ስትል እንዳልሰማህ", "ፈተና ሚባል ቃል", "ፈተና አትበል", "stop saying exam", "no exam talk")):
            self._save_conv_memory(scope_key, no_exam_spam=True)
            reply = "እሺ በቃ፣ ቃል ገብቻለሁ — ሚኒስትሪም ፈተናም አላነሳም! 🤐 ሌላ የሚመች ነገር እናውራ።"
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.CASUAL_CONVERSATION, lang, "casual")

        # 0b2. Active mini-game / chaos game / Enka Selamta turn interception
        enka_meta = await handle_enka_turn_with_meta(self.db, scope_key, user_id or 0, who, text, self.llm, is_group=is_group)
        if enka_meta is not None:
            enka_reply, enka_voice_text = enka_meta
            enka_reply = _clean_reply_text(enka_reply, lang)
            enka_voice_text = _clean_reply_text(enka_voice_text, lang) if enka_voice_text else ""
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", enka_reply)
            out_res = self._simple_result(enka_reply, Intent.JOKE, lang, "playful_game")
            if enka_voice_text:
                out_res["voice_text"] = enka_voice_text
            return out_res
        chaos_reply = await handle_chaos_game_turn(self.db, scope_key, user_id or 0, who, text, self.llm)
        if chaos_reply is not None:
            chaos_reply = _clean_reply_text(chaos_reply, lang)
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", chaos_reply)
            return self._simple_result(chaos_reply, Intent.JOKE, lang, "playful_game")
        game_reply = await handle_active_game_turn(self.db, scope_key, user_id or 0, who, text, self.llm)
        if game_reply is not None:
            game_reply = _clean_reply_text(game_reply, lang)
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", game_reply)
            return self._simple_result(game_reply, Intent.JOKE, lang, "playful_game")

        # 0b3. Safe per-user style adaptation (language/humor/mood/length ONLY — ZERO PII or gossip!)
        update_user_style_profile(self.db, user_id, text)
        style_hint = build_personalization_hint(self.db, user_id, text)
        style_hint_line = f"\n{style_hint}" if style_hint else ""

        # 0b4. Natural chat triggers for ALL games & pure-fun chaos (zero /slash commands needed!)
        if any(p in low_clean for p in ("እንጫወት", "ጨዋታ እንጫወት", "let's play", "lets play", "play a game", "want to play")) or low_clean in {"ጨዋታ", "game", "games"}:
            self._save_pending_choice(
                scope_key,
                "game_pick",
                [
                    {"id": "story", "label": "ታሪክ እንስራ"},
                    {"id": "bluff", "label": "ውሸት ወይስ እውነት"},
                    {"id": "chain", "label": "ቃል ጨዋታ"},
                    {"id": "pop_emoji", "label": "Pop Emoji"},
                    {"id": "debate", "label": "ፍርድ ቤት"},
                    {"id": "fortune", "label": "ትንቢት"},
                    {"id": "riddle", "label": "እንቆቅልሽ"},
                    {"id": "wyr", "label": "የቱን ትመርጣለህ"},
                    {"id": "enka", "label": "እንካ ሰላምታ"},
                ],
            )
            reply = (
                "እንጫወት! 😄 የቱን እንጀምር? (ቁጥሩን ወይም ስሙን ብቻ ጻፍ)\n"
                "1. 📖 ታሪክ እንስራ (Story Chaos)\n"
                "2. 🕵️ ውሸት ወይስ እውነት? (Bluff)\n"
                "3. ⚡ ቃል ጨዋታ (Word Chain)\n"
                "4. 🎬⚽ Emoji ፊልም / ኳስ / ካርቱን\n"
                "5. ⚖️ ፍርድ ቤት (Crazy Debate)\n"
                "6. 🔮 ትንቢት (Fortune)\n"
                "7. 🧩 እንቆቅልሽ\n"
                "8. 🤔 የቱን ትመርጣለህ?\n"
                "9. 🎤 እንካ ሰላምታ (Rhyming Poem)"
            )
            return self._simple_result(reply, Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ታሪክ እንስራ", "story chaos", "start story")):
            return self._simple_result(start_story_chaos(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ውሸት ወይስ እውነት", "fake news", "bluff game", "ውሸት ጨዋታ")):
            return self._simple_result(start_bluff_game(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ቃል ጨዋታ", "word chain", "last word", "last-word")):
            return self._simple_result(start_word_chain(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ኢሞጂ ፊልም", "ኳስ ኢሞጂ", "pop emoji", "movie emoji", "football emoji", "cartoon emoji")):
            return self._simple_result(start_pop_emoji(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ፍርድ ቤት", "crazy debate", "hot take", "ክርክር እንጀምር")):
            return self._simple_result(get_crazy_debate(), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ሮስት አድርገኝ", "roast me", "ተጫወትብኝ")):
            return self._simple_result(get_opt_in_roast(teasing_allowed=not self._is_teasing_paused(user_id)), Intent.JOKE, lang, "playful")
        if is_group and not self._is_teasing_paused(user_id) and any(
            p in low_clean
            for p in (
                "ስደበን", "ስደበኝ", "አሪፍ ስድብ", "የልጅ ቡዳ", "ስድብ ስደብ",
                "ስድብ ንገረኝ", "እንዲህ አይነት ስድብ", "የእበት አዟሪ", "እበት አዟሪ", "የሆንክ ልጅ",
            )
        ):
            banter_reply = self._pick_playful_banter_line()
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", banter_reply)
            return self._simple_result(banter_reply, Intent.JOKE, lang, "playful")
        if any(p in low_clean for p in ("ትንቢት", "fortune", "ዕድሌ", "prediction")):
            return self._simple_result(get_fortune(), Intent.JOKE, lang, "playful")
        if any(p in low_clean for p in ("ዕጣ", "spin the wheel", "flip coin", "flip a coin", "coin flip", "ሣንቲም")):
            return self._simple_result(flip_coin_or_spin(text), Intent.JOKE, lang, "playful")
        if any(p in low_clean for p in ("ሮናልዶ", "ሜሲ", "ronaldo", "messi", "premier league", "champions league", "ሃላንድ", "ኔይማር", "neymar", "haaland")):
            history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
            fb_prompt = (
                f"USER_REGISTER: CASUAL_FRIEND\nSENDER: {who}{style_hint_line}\nUSER MESSAGE: {text}\n\n"
                "Jump in with funny, energetic football banter in natural everyday Ethiopian Amharic (or English if user wrote English)! "
                "Keep it SHORT (1–2 sentences), playful, zero boring stats dumps."
            )
            try:
                fb_reply = _clean_reply_text(await self._call_llm(SYSTEM_PROMPT, fb_prompt, history=history, temperature=0.75), lang)
            except Exception:
                fb_reply = "ኧረ ኳስማ ሲጀመር ግሩፑ ይቀጣጠላል! ⚽🔥 አንተስ ማንን ነው የምትደግፈው?"
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", fb_reply)
            return self._simple_result(fb_reply, Intent.JOKE, lang, "playful")
        if any(p in low_clean for p in ("እንቆቅልሽ", "riddle")):
            update_user_style_profile(self.db, user_id, text, favorite_game="riddle")
            return self._simple_result(start_riddle_game(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("የቢዝነስ ሂሳብ", "ቢዝነስ ሂሳብ", "bizmath", "profit game", "math game", "ትርፍ ጨዋታ")):
            update_user_style_profile(self.db, user_id, text, favorite_game="bizmath")
            return self._simple_result(start_bizmath_game(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ኢሞጂ", "emoji game", "word scramble", "ስክራምብል")):
            update_user_style_profile(self.db, user_id, text, favorite_game="emoji")
            return self._simple_result(start_emoji_game(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("english battle", "speaking battle", "እንግሊዝኛ ባትል", "እንግሊዝኛ እንሞክር")):
            update_user_style_profile(self.db, user_id, text, favorite_game="english")
            return self._simple_result(start_english_battle(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("business pitch", "mock millionaire", "ኢንቨስተር", "ቢዝነስ ሃሳብ", "pitch game")):
            update_user_style_profile(self.db, user_id, text, favorite_game="pitch")
            return self._simple_result(start_pitch_game(self.db, scope_key, user_id or 0), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("የቱን ትመርጣለህ", "would you rather", "wyr")):
            update_user_style_profile(self.db, user_id, text, favorite_game="wyr")
            return self._simple_result(pick_wyr(), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ቀልድ ንገረኝ", "tell me a joke", "አስቀኝ", "make me laugh")) or low_clean in {"ቀልድ", "joke"}:
            return self._simple_result(pick_fresh_joke(self.db, user_id), Intent.JOKE, lang, "playful")
        if any(p in low_clean for p in ("መሪ ሰሌዳ", "leaderboard", "ነጥቤ", "ማን አሸነፈ")):
            return self._simple_result(format_weekly_leaderboard(self.db), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ማዕረጌ", "ማእረጌ", "my badge", "my title")):
            return self._simple_result(format_weekly_badges(self.db, user_id=user_id), Intent.JOKE, lang, "playful_game")
        if any(p in low_clean for p in ("ማዕረጎች", "ማእረጎች", "ማዕረግ", "ባጆች", "badges", "titles")):
            return self._simple_result(format_weekly_badges(self.db), Intent.JOKE, lang, "playful_game")

        # 0c. Identity question ("አንተ ሮቦቱ ነህ?" / "ማን ነህ?" / "who are you?") — JEBERTI AI, Hamza's son!
        if any(p in low_clean for p in ("ሮቦቱ ነህ", "ሮቦት ነህ", "አይ ነህ", "ai ነህ", "are you a bot", "are you a robot", "who are you", "ማን ነህ", "ማነህ")):
            reply = (
                "እኔ ጀበርቲ AI ነኝ፣ የሀምዛ ልጅ 😄"
                if lang != "english"
                else "I'm JEBERTI AI, Hamza's son! 😄"
            )
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.CASUAL_CONVERSATION, lang, "casual")

        # 0c2. Hamza Sigma + Laptop Girlfriend defender (GROUP playful banter ONLY — calm in private DM!)
        if is_group and self._is_hamza_sigma_trigger(text):
            history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
            roast_hint = self._get_banter_words_hint() if not self._is_teasing_paused(user_id) else ""
            sigma_prompt = (
                f"DETECTED_LANGUAGE: {lang}\nSENDER: {who}\nUSER MESSAGE: {text}\n\n"
                "Respond with hilarious, loyal Ethiopian school-friend energy defending Hamza:\n"
                "1. Start confidently saying Hamza is a **SIGMA** and tease for a second that he *does* have a girlfriend ('እሱ ሲግማ ነው! ፍቅረኛ አለችው...')\n"
                "2. Then drop the punchline: **his girlfriend is his LAPTOP** — he sleeps with her, eats with her, and does ALL his work with his laptop! He's the ONLY true Sigma in this group! 😎💻\n"
                "3. If they tried to insult/attack Hamza, playfully clap back at the attacker while defending Hamza"
                + roast_hint
                + ". Keep it short (2–3 punchy sentences), NEVER mention Hawassa/ሚኒስትሪ, never invent real-life girlfriends or private info."
            )
            try:
                reply = _clean_reply_text(await self._call_llm(SYSTEM_PROMPT, sigma_prompt, history=history, temperature=0.72), lang)
            except Exception:
                reply = (
                    "ሀምዛ እኮ ሲግማ ነው! ፍቅረኛ አለችው... የእሱ ፍቅረኛ ግን ላፕቶፑ ነው! 💻😂 "
                    "ከሷ ጋር ነው የሚተኛው፣ የሚበላው፣ ሁሉም ስራው ከላፕቶፑ ጋር ነው — እዚህ ግሩፕ ላይ ብቸኛው ሲግማ እሱ ነው! 😎"
                    if lang != "english"
                    else "Hamza is a true Sigma! Yeah he has a girlfriend... his LAPTOP! 💻😂 He sleeps, eats, and builds everything with it — the only real Sigma in this group! 😎"
                )
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.JOKE, lang, "playful")

        # 0d. DB-first classroom behavior / disruption query (Tests A, B, C, D!)
        #     Handles Amharic, English, AND translit ('rebaxxoc', 'ረባሽ አንድ ተማሪ', 'ሚረብሹ 2 ተምሪዎች'),
        #     PLUS location clarifications like 'አይደለም ትምህርት ቤት ክፍል ውስጥ'!
        #     NEVER fabricates student names or exposes hedged minor gossip as fact!
        import time as _time_cb
        mem_cb = self._load_conv_memory(scope_key)
        cb_recent = (
            mem_cb.get("last_intent") == "CLASS_BEHAVIOR"
            and (_time_cb.time() - float(mem_cb.get("class_behavior_ts", 0) or 0)) <= 900
        )
        cb_clarify = cb_recent and is_class_location_clarification(text)
        if intent == Intent.CLASS_BEHAVIOR or cb_clarify:
            cb_res = search_class_behavior_records(self.db, text)
            reply = format_class_behavior_reply(cb_res, lang=lang, is_location_clarify=cb_clarify)
            self._save_conv_memory(
                scope_key,
                last_intent="CLASS_BEHAVIOR",
                class_behavior_ts=int(_time_cb.time()),
                last_question=text[:120],
            )
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.CLASS_BEHAVIOR, lang, "respectful")

        # 0e. Follow-up "እርግጠኛ ነው?" using short-term memory!
        if low_clean.rstrip("?!።.") in {"እርግጠኛ ነው", "እርግጠኛ ነህ", "are you sure", "really"}:
            mem = self._load_conv_memory(scope_key)
            if mem.get("last_student_id"):
                reply = "በተመዘገበው መዝገብ ላይ ያለውን ብቻ ነው የነገርኩህ፤ ያልተረጋገጠ ነገር ካለ አላክልም። የበለጠ ማረጋገጥ ከፈለግክ አስተዳዳሪውን መጠየቅ ይሻላል።"
            elif mem.get("last_intent") == "PAYMENT_INFORMATION":
                reply = "ያሳየሁህ መጠን ከመጨረሻው የGoogle Sheets ማመሳሰል የተወሰደ ነው። ትንሽ ጥርጣሬ ካለ እንደገና እንዲታይ አስተዳዳሪውን አሳውቅ።"
            else:
                reply = "ያልኩት ከተረጋገጠው መዝገብ ላይ ያለውን ነው — እርግጠኛ ያልሆንኩበትን ነገር ፈጥሬ አልናገርም። ስለ የቱ ነበር የጠየቅከው?"
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.CASUAL_CONVERSATION, lang, "normal")

        # 0f. General participant list question ("ማን ሁሉ ተሳታፊ ነው?") — privacy-safe, NO payment leaks!
        if any(p in low_clean for p in ("ማን ሁሉ ተሳታፊ", "ተሳታፊዎች እነማን", "who is participating", "who are the participants")):
            with self.db._lock:
                cnt = self.db._conn.execute("SELECT COUNT(*) FROM students WHERE farewell_participant = 1").fetchone()[0]
            reply = (
                f"በተረጋገጠው የስንብት/ሃዋሳ ተሳታፊዎች መዝገብ ላይ አሁን {cnt} ተማሪዎች ተመዝግበዋል። "
                "ለግላዊነት ሲባል የግለሰቦችን የክፍያ ወይም ሙሉ የምዝገባ ዝርዝር በግልጽ አላጋራም።"
                if lang != "english"
                else f"There are currently {cnt} students on the verified official Farewell/Hawassa participant list. For privacy, I don't dump individual financial/registration records publicly."
            )
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.STUDENT_REGISTRATION, lang, "serious_privacy")

        # 0g. Ambition / Wealth / Practical-Intelligence conversational lens (ONLY when topic arises —
        #     never injected into unrelated greetings, student/named-teacher lookups, or payment queries!
        #     IMPORTANT: General debates like "is there a teacher with a Lamborghini/Ferrari?" MUST win
        #     over TEACHER_INFO as long as no specific Aljeberti teacher is named!)
        import time as _time_m
        mem_now = self._load_conv_memory(scope_key)
        is_explicit_mindset = is_mindset_topic(text)
        is_money_edu_debate = is_money_vs_education_debate(text)
        is_followup_mindset = is_mindset_followup(
            text,
            str(mem_now.get("last_intent", "")),
            mem_now.get("mindset_ts"),
        )
        blocks_mindset_base = intent in {
            Intent.RESTRICTED_PII,
            Intent.COMPLAINT,
            Intent.STUDENT_INFO,
            Intent.PROJECT_DECISION,
            Intent.ORGANIZER_INFORMATION,
            Intent.TRIP_INFORMATION,
        } or (intent == Intent.PAYMENT_INFORMATION and not is_money_edu_debate)
        named_teacher_hit = intent == Intent.TEACHER_INFO and has_specific_teacher_name(text)
        mindset_active = (
            not blocks_mindset_base
            and not named_teacher_hit
            and (
                is_explicit_mindset
                or (
                    intent not in {Intent.GREETING, Intent.JOKE, Intent.TEACHER_INFO}
                    and is_followup_mindset
                )
            )
        )
        if mindset_active:
            history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
            teasing_off_note = self._teasing_policy_note(is_group, user_id)
            english_claim = bool(
                re.search(
                    r"(እንግሊዝኛ.{0,20}(?:ከቻልኩ|እችላለሁ|አውቃለሁ|መናገር)|"
                    r"(?:ከቻልኩ|እችላለሁ|አውቃለሁ|መናገር).{0,30}እንግሊዝኛ|"
                    r"(?:can|know how to|i)\s+speak\s+english)",
                    text,
                    re.IGNORECASE,
                )
            )
            prompt_lang = "english (switch to English to test them live!)" if english_claim else lang
            bottom_rule = (
                "MUST reply mostly in casual ENGLISH right now to test their spoken English live — "
                "give a 1-sentence reaction and ask ONE short English hustle/business question (e.g. 'Prove it! If you had to make 10,000 ETB this month, what would you sell or build?'). "
                if english_claim
                else (
                    "MUST reply strictly in sharp, punchy casual ENGLISH (do NOT switch to Amharic!). "
                    "Use the radical money-first entrepreneurial mindset — SHORT (1–3 punchy sentences), adapting to chat history. "
                    if prompt_lang == "english"
                    else "Respond in everyday spoken Ethiopian Amharic with the sharp radical money-first entrepreneurial mindset — SHORT (1–3 punchy sentences), adapting to chat history. "
                )
            )
            user_prompt = (
                f"DETECTED_LANGUAGE: {prompt_lang}\n"
                f"USER_REGISTER: {_detect_register(text)}\n"
                f"SENDER: {who}{reply_ctx_line}{teasing_off_note}{style_hint_line}\n"
                f"{MINDSET_PROMPT_BLOCK}\n"
                f"USER MESSAGE:\n{text}\n\n"
                f"{bottom_rule}"
                "Do NOT defend exams, do NOT mention ሚኒስትሪ prep or the Hawassa trip (ሀዋሳ ጉዞ), and do NOT repeat the user's name on every turn. "
                "Ask at most ONE follow-up challenge question at a time. No 'ብል' prefix, no textbook lectures, no robotic teacher-asset disclaimers, no invented personal wealth."
            )
            used_fallback = False
            try:
                reply = await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=0.55)
            except Exception as exc:
                used_fallback = True
                logger.warning("Gemini mindset reply failed (%s).", exc)
                log_system_error(self.db, "ai_engine", "gemini_mindset_error", str(exc))
                reply = (
                    "Before we talk about success or big money — can you read and understand both Amharic and English?"
                    if lang == "english"
                    else "ስለ ትልቅ ስኬት ከማውራታችን በፊት — አማርኛና እንግሊዝኛ አንብበህ መረዳት ትችላለህ?"
                )
            reply = _clean_reply_text(reply, lang)
            self._save_conv_memory(scope_key, last_intent="MINDSET", mindset_ts=int(_time_m.time()), last_question=text[:120])
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return {
                "reply": reply,
                "intent": "MINDSET",
                "language": lang,
                "tone": "mindset",
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": user_prompt,
                "escalated": False,
                "escalation_reason": "",
                "used_fallback": used_fallback,
            }

        # 1. Privacy gate (general private info + restricted student Fayda/mother's/father's name)
        if intent == Intent.RESTRICTED_PII or is_restricted_student_pii_request(text):
            return {
                "reply": restricted_pii_refusal(lang),
                "intent": Intent.RESTRICTED_PII.value,
                "language": lang,
                "tone": "serious_privacy",
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": "",
                "escalated": True,
                "escalation_reason": "restricted_student_pii",
                "used_fallback": False,
            }

        if is_private_info_request(text):
            reply = (
                "የግል መረጃዎችን (ስልክ ቁጥር፣ የአካውንት ቁጥር፣ የግብይት መለያ/ደረሰኝ ወይም የግል ውይይቶችን) "
                "በግልጽ ማጋራት አልችልም። ለአስፈላጊ ማረጋገጫ እባክዎ የፕሮጀክቱን አስተዳዳሪ በግል ያነጋግሩ።"
                if lang != "english"
                else "I can't share private information such as phone numbers, account numbers, "
                "transaction IDs/receipts, or private conversations. Please contact a verified project administrator directly."
            )
            return {
                "reply": reply,
                "intent": intent.value,
                "language": lang,
                "tone": "serious_privacy",
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": "",
                "escalated": True,
                "escalation_reason": "privacy_request",
                "used_fallback": False,
            }

        # 2. GREETING / CASUAL_CONVERSATION / JOKE -> ALWAYS routed to Gemini (ZERO project facts leaked!)
        if intent in {Intent.GREETING, Intent.CASUAL_CONVERSATION, Intent.JOKE}:
            self.db.prune_expired_context(max_age_hours=12)
            history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
            is_religious = any(
                w in low_clean
                for w in ("ዚክር", "ልዘክር", "ዱአ", "ጁሙአ", "ጁምአ", "ሱረቱል", "ካህፍ", "ረጀብ", "ሶላት", "ሰገድክ", "ቁርኣን", "zikr", "dua", "jummah", "surah")
            )
            teasing_off_note = self._teasing_policy_note(is_group, user_id, is_religious=is_religious, text=text)
            nuro_note = self._nuro_complaint_note(is_group, user_id, text, is_religious=is_religious)
            no_exam_note = (
                "\nNO_EXAM_SPAM: NEVER mention ሚኒስትሪ or ፈተና in this reply!"
                if self._load_conv_memory(scope_key).get("no_exam_spam")
                else ""
            )
            kezas_note = (
                "\nSTOP NARRATING: If they just repeat 'ከዛስ' / 'and then', do NOT invent fake Hawassa lake/tea endings — give a quick funny comeback or flip a playful question back to them!"
                if is_group and low_clean.strip("?!.") in {"ከዛስ", "ከዛ", "and then", "then what"}
                else ""
            )
            tone_tail = (
                "If USER_REGISTER is CASUAL_FRIEND (default), talk strictly like a close, relaxed, funny friend — NO professional/formal phrasing! Only sound formal if USER_REGISTER is FORMAL_PROFESSIONAL. "
                if is_group
                else "This is a PRIVATE 1-on-1 DM: be calm, polite, clear, and helpful with NO joking, NO teasing, and NO roasting! "
            )
            user_prompt = (
                f"DETECTED_INTENT: {intent.value}\n"
                f"DETECTED_LANGUAGE: {lang}\n"
                f"USER_REGISTER: {_detect_register(text)}\n"
                f"SENDER: {who}{reply_ctx_line}{teasing_off_note}{nuro_note}{no_exam_note}{kezas_note}{style_hint_line if is_group else ''}\n"
                f"USER MESSAGE:\n{text}\n\n"
                "No project facts were retrieved for this message. "
                + tone_tail
                + "Default to everyday Ethiopian Amharic (including for short gibberish like 'Ggg' or Latin Amharic). "
                "NEVER mention Hawassa/ሚኒስትሪ unless asked, NEVER misgender or use another person's name, keep it short (1–2 sentences), no 'ብል' prefix."
            )
            used_fallback = False
            try:
                reply = await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=(0.75 if is_group else 0.4))
            except Exception as exc:
                used_fallback = True
                logger.warning("Gemini social reply failed (err_type=%s); returning transparent fallback.", type(exc).__name__)
                log_system_error(self.db, "ai_engine", "gemini_social_error", str(exc))
                if intent == Intent.GREETING:
                    reply = "Hey! How can I help you today?" if lang == "english" else "ሰላም! እንዴት ነህ? በምን ልርዳህ?"
                elif lang == "english":
                    reply = "Having a quick hiccup right now 😂 Please try again in a second."
                else:
                    reply = "አሁን ትንሽ ችግር ገጥሞኛል 😂 ቆይ እንደገና ሞክር።"
                self.db.add_pending_question(
                    question=text[:300],
                    category="llm_fallback",
                    reason=str(exc)[:120],
                    user_id=user_id,
                    username=username,
                    chat_id=chat_id,
                )
            reply = _clean_reply_text(reply, lang)
            if intent == Intent.GREETING:
                self._save_conv_memory(scope_key, last_intent=intent.value, mindset_ts=0)
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return {
                "reply": reply,
                "intent": intent.value,
                "language": lang,
                "tone": tone,
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": user_prompt,
                "escalated": False,
                "escalation_reason": "",
                "used_fallback": used_fallback,
            }

        if intent == Intent.SCHOOL_EDUCATION:
            # Try Gemini for real academic help; fall back to playful school response
            history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
            user_prompt = (
                f"DETECTED_INTENT: SCHOOL_EDUCATION\n"
                f"DETECTED_LANGUAGE: {lang}\n"
                f"SENDER: {who}{reply_ctx_line}\n"
                f"USER MESSAGE:\n{text}\n\n"
                "If this is casual school banter (exam stress, homework jokes), reply playfully like a smart Grade 8 classmate. "
                "If it's a real academic question, give a short, helpful explanation."
            )
            used_fallback = False
            try:
                reply = await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=0.55)
            except Exception as exc:
                used_fallback = True
                logger.warning("Gemini school reply failed (%s); using rotating school fallback.", exc)
                log_system_error(self.db, "ai_engine", "gemini_school_error", str(exc))
                if lang == "english":
                    reply = "Time to swap Hawassa dreams for the textbook 😂 Which subject is it?"
                elif "ሂሳብ" in text:
                    reply = _SCHOOL_REPLIES_AM[1]
                elif "ፈተና" in text:
                    reply = _SCHOOL_REPLIES_AM[0]
                else:
                    reply = self._pick_rotating("school_am", _SCHOOL_REPLIES_AM)
            reply = _clean_reply_text(reply, lang)
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return {
                "reply": reply,
                "intent": intent.value,
                "language": lang,
                "tone": tone,
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": user_prompt,
                "escalated": False,
                "escalation_reason": "",
                "used_fallback": used_fallback,
            }

        # 2b. Teacher directory lookup (Tagese A/B disambiguation, Salama/Salamawit unmerged!)
        #     IMPORTANT: If the user just mentions "አስተማሪ"/"መምህር"/"teacher" in normal conversation
        #     (without matching a real Aljeberti teacher record or asking about a named teacher's private assets),
        #     do NOT block them with "teacher not found"! Let Gemini answer naturally!
        if intent == Intent.TEACHER_INFO:
            res_t = search_teachers(self.db, text)
            if res_t.get("teachers") or res_t.get("kind") == "teacher_unknown_attr":
                if res_t.get("ambiguous") and res_t.get("teachers"):
                    self._save_pending_choice(
                        scope_key,
                        "teacher",
                        [{"id": t["teacher_id"], "label": t["display_name"]} for t in res_t["teachers"]],
                    )
                else:
                    self._clear_pending_choice(scope_key)
                reply = format_teacher_reply(res_t, lang=lang)
                self.db.add_context(scope_key, "user", history_entry)
                self.db.add_context(scope_key, "assistant", reply)
                return self._simple_result(reply, Intent.TEACHER_INFO, lang, "serious_directory")

            # No specific Aljeberti teacher matched -> answer naturally via Gemini (friend-first!)
            history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
            user_prompt = (
                f"DETECTED_INTENT: CASUAL_TEACHER_CHAT\n"
                f"DETECTED_LANGUAGE: {lang}\n"
                f"USER_REGISTER: {_detect_register(text)}\n"
                f"SENDER: {who}{reply_ctx_line}{style_hint_line}\n"
                f"USER MESSAGE:\n{text}\n\n"
                "The user mentioned teachers ('አስተማሪ'/'መምህር'/'teacher') in general conversation — NO specific Aljeberti teacher record matched. "
                "Respond naturally, briefly (1–2 sentences), and casually like a sharp friend (NO 'teacher not found in my records' message and NO robotic disclaimer!). "
                "If this is about whether teachers in the world are rich or own luxury cars/villas, give a realistic, witty millionaire/builder answer. "
                "NEVER invent private facts, salaries, or car ownership for real named Aljeberti teachers."
            )
            used_fallback = False
            try:
                reply = await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=0.65)
            except Exception as exc:
                used_fallback = True
                logger.warning("Gemini casual-teacher reply failed (%s).", exc)
                log_system_error(self.db, "ai_engine", "gemini_casual_teacher_error", str(exc))
                reply = (
                    "I don't have a specific teacher matched here — which teacher or topic did you mean?"
                    if lang == "english"
                    else "ስለ የትኛው መምህር ወይም ጉዳይ ነው? በግልጽ ንገረኝ እስኪ 😄"
                )
            reply = _clean_reply_text(reply, lang)
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return {
                "reply": reply,
                "intent": Intent.TEACHER_INFO.value,
                "language": lang,
                "tone": "casual",
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": user_prompt,
                "escalated": False,
                "escalation_reason": "",
                "used_fallback": used_fallback,
            }

        # 2c. Student profile lookup, class roster, class roles & reverse seating lookup (DB-first, ZERO restricted PII!)
        if intent == Intent.STUDENT_INFO:
            # Handle class monitor / leader role questions ("Who is our class monitor?")
            if is_class_role_query(text):
                roles_res = search_class_roles(self.db)
                reply = format_class_roles_reply(roles_res, lang=lang)
                self._clear_pending_choice(scope_key)
                self._save_conv_memory(scope_key, last_intent="STUDENT_INFO", last_question=text[:120])
                self.db.add_context(scope_key, "user", history_entry)
                self.db.add_context(scope_key, "assistant", reply)
                return self._simple_result(reply, Intent.STUDENT_INFO, lang, "serious_directory")

            # Handle full class roster questions ("Who are the students in our class?")
            if is_class_roster_query(text):
                roster_res = search_class_roster(self.db, limit=20)
                reply = format_class_roster_reply(roster_res, lang=lang)
                self._clear_pending_choice(scope_key)
                self._save_conv_memory(scope_key, last_intent="STUDENT_INFO", last_question=text[:120])
                self.db.add_context(scope_key, "user", history_entry)
                self.db.add_context(scope_key, "assistant", reply)
                return self._simple_result(reply, Intent.STUDENT_INFO, lang, "serious_directory")

            # Handle seating-mate questions (e.g. "ከአብዱልሃፊዝ ጋር ማን ይቀመጣል?")
            if any(w in text.lower() for w in ("ይቀመጣል", "የሚቀመጠው", "አጠገብ", "who sits with", "seatmate")):
                mates = search_student_seating_mates(self.db, text)
                if mates:
                    lines = [
                        "🪑 ከተጠቀሰው ተማሪ ጋር/አጠገብ እንደሚቀመጡ በመዝገብ የተጠቀሱ (ይላሉ / ሲባል እሰማለሁ):"
                        if lang != "english"
                        else "🪑 Reported seatmates in public student notes (unverified impressions):"
                    ]
                    for m in mates:
                        lbl = f"{m['confirmed_amharic_name']} ({m['official_full_name']})" if m.get("confirmed_amharic_name") else m["official_full_name"]
                        lines.append(f"• {lbl} — {m['fact_text']}")
                    reply = "\n".join(lines)
                else:
                    reply = (
                        "ይቅርታ፣ ማን እንደሚቀመጥ የተረጋገጠ መረጃ አልተገኘም።"
                        if lang != "english"
                        else "Sorry, I don't have verified seating information for that student."
                    )
                self.db.add_context(scope_key, "user", history_entry)
                self.db.add_context(scope_key, "assistant", reply)
                return self._simple_result(reply, Intent.STUDENT_INFO, lang, "serious_directory")

            # Check whether user explicitly asked about official participation ("በፕሮግራሙ ተሳታፊ ናት?")
            asks_participation = any(p in text.lower() for p in ("በፕሮግራሙ ተሳታፊ", "ተሳታፊ ናት", "ተሳታፊ ነው", "participat"))
            asks_detail = any(p in text.lower() for p in ("ንገረኝ", "tell me about", "who is ", "who's ", "ስለ ", "ችሎታ", "talent", "ማነው", "ማናት", "ማነች"))

            res_s = search_students(self.db, text, limit=5)
            if len(res_s["students"]) == 1:
                chosen_s = res_s["students"][0]
                self._clear_pending_choice(scope_key)
                self._save_conv_memory(scope_key, last_student_id=chosen_s["student_id"], last_intent="STUDENT_INFO", last_question=text[:120])
                reply = (
                    format_participation_reply(chosen_s, lang=lang)
                    if asks_participation
                    else format_student_public_reply(chosen_s, lang=lang, detailed=asks_detail)
                )
            elif len(res_s["students"]) > 1:
                self._save_pending_choice(
                    scope_key,
                    "student",
                    [{"id": s["student_id"], "label": s["display_name"]} for s in res_s["students"]],
                )
                self._save_conv_memory(scope_key, last_intent="STUDENT_INFO", last_question=text[:120])
                reply = format_short_disambiguation(res_s["students"], lang=lang)
            elif res_s["suspected"]:
                opts = ", ".join(res_s["suspected"])
                reply = (
                    f"ትክክለኛ ተማሪ አላገኘሁም። ግን የጠረጠርኩት ስም አለ: {opts} — ከነዚህ ውስጥ ነው?"
                    if lang != "english"
                    else f"I couldn't find an exact student match. Suspected close match(es): {opts} — did you mean one of these?"
                )
            else:
                # Non-student questions containing 'ታውቃለህ'/'do you know' (e.g. 'ሀላብኛ ታውቃለህ ልጄ')
                # MUST flow to natural Gemini chat instead of printing 'student not found'!
                if not any(w in text.lower() for w in ("ተማሪ", "student", "ስለተማሪ")):
                    history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
                    user_prompt = (
                        f"DETECTED_INTENT: CASUAL_CONVERSATION\nDETECTED_LANGUAGE: {lang}\n"
                        f"USER_REGISTER: {_detect_register(text)}\nSENDER: {who}{reply_ctx_line}{style_hint_line}\n"
                        f"USER MESSAGE:\n{text}\n\n"
                        "No student matched this query — it may be a general question (e.g. a language like Halabigna/ሀላብኛ, place, food, or slang). "
                        "Answer naturally and concisely like a close Ethiopian friend (1–2 sentences). NEVER invent real Aljeberti student records."
                    )
                    try:
                        reply = _clean_reply_text(await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=0.65), lang)
                    except Exception:
                        reply = (
                            "ይቅርታ፣ ስለዚህ ተማሪ የተረጋገጠ መረጃ አልተገኘም።"
                            if lang != "english"
                            else "Sorry, I don't have verified information on that."
                        )
                    self.db.add_context(scope_key, "user", history_entry)
                    self.db.add_context(scope_key, "assistant", reply)
                    return self._simple_result(reply, Intent.CASUAL_CONVERSATION, lang, "casual")
                reply = (
                    "ይቅርታ፣ ስለዚህ ተማሪ የተረጋገጠ መረጃ አልተገኘም። እባክህ ሙሉ ስሙን በግልጽ ጻፍ።"
                    if lang != "english"
                    else "Sorry, I don't have verified information for that student. Please provide their full name."
                )
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return self._simple_result(reply, Intent.STUDENT_INFO, lang, "serious_directory")

        # 2d. DETERMINISTIC payment lookup — NEVER let Gemini invent/guess individual payment totals!
        if intent == Intent.PAYMENT_INFORMATION:
            low_t = text.lower()
            is_personal = any(
                p in low_t
                for p in (
                    "how much have i paid", "my payment", "my balance", "have i paid",
                    "how much do i", "my history", "payment history", "እኔ ስንት",
                    "ስንት ከፍያለሁ", "ስንት ከፍያለው", "ስንት ቀርቶኛል", "የኔ ክፍያ",
                    "የስንት ሳምንት", "ከፍያለው", "ቀረኝ", "ቀርቶኛል",
                )
            )
            is_live_total_check = any(
                p in low_t for p in (
                    "አሁን ያለውን ክፍያ", "ክፍያ ቼክ", "check payment", "latest payment",
                    "የተሰበሰበ", "total collected", "how many paid", "how many students paid",
                )
            ) or (
                any(q in low_t for q in ("ስንት", "ስንተ", "sint", "snt", "how many"))
                and any(k in low_t for k in ("ከፍለዋል", "ከፍሏል", "የከፈሉ", "paid"))
            )
            target_q = self._extract_payment_target_query(text)
            named_stu = search_students(self.db, target_q, limit=5, allow_best_token_fallback=False) if (not is_personal and not is_live_total_check and target_q) else {"students": []}

            if is_personal:
                if is_group:
                    log_payment_audit(self.db, user_id, "group_lookup_redirected", "denied", detail="personal_payment_in_group")
                    reply = (
                        "የግል የክፍያ መረጃህን በግሩፑ ውስጥ አላጋራም — እባክህ በግል መልእክት (DM) /my_payments ብለህ ጠይቀኝ።"
                        if lang != "english"
                        else "For privacy, I don't share individual student payment details in the public group. Please DM me with /my_payments."
                    )
                    return self._simple_result(reply, Intent.PAYMENT_INFORMATION, lang, "serious_privacy")

                link = get_verified_link(self.db, user_id)
                if not link:
                    log_payment_audit(self.db, user_id, "unauthorized_denied", "denied", detail="unlinked_dm_user")
                    reply = (
                        "የግል የክፍያ መረጃህን ለማየት መጀመሪያ የTelegram መለያህ ከተማሪ መዝገብ ጋር በአስተዳዳሪ መረጋገጥ አለበት። "
                        "(እባክህ ፋይዳ ቁጥር በግሩፕ ውስጥ አትላክ!)"
                        if lang != "english"
                        else "To view your private payment record, your Telegram account must first be linked to your student record by an admin. (Never share Fayda IDs in group chats.)"
                    )
                    return self._simple_result(reply, Intent.PAYMENT_INFORMATION, lang, "serious_privacy")

                ok_sync, _ = await self._try_refresh_sheets()
                if not ok_sync and self.refresh_sheets_fn is not None:
                    return self._simple_result(self._honest_payment_unavailable(lang), Intent.PAYMENT_INFORMATION, lang, "serious_financial")
                bundle = get_student_payment_bundle(self.db, link["student_id"])
                log_payment_audit(self.db, user_id, "self_lookup", "allowed", target_ref=link["student_id"])
                reply = format_private_payment_bundle(bundle, lang=lang)
                self.db.add_context(scope_key, "user", history_entry)
                self.db.add_context(scope_key, "assistant", reply)
                return self._simple_result(reply, Intent.PAYMENT_INFORMATION, lang, "serious_financial")

            if named_stu.get("students"):
                if len(named_stu["students"]) > 1:
                    self._save_pending_choice(
                        scope_key,
                        "payment_public",
                        [{"id": s["student_id"], "label": s["amharic_name"] or s["display_name"]} for s in named_stu["students"]],
                    )
                    opts = "\n".join(
                        f"{i+1}. {s['amharic_name'] or s['display_name']}"
                        for i, s in enumerate(named_stu["students"])
                    )
                    return self._simple_result(
                        f"ከአንድ በላይ ተመሳሳይ ስም ያላቸው ተማሪዎች ተገኝተዋል — የትኛውን ነው? (ቁጥር ብቻ መልስ: 1, 2...)\n{opts}"
                        if lang != "english"
                        else f"Multiple students match — which one do you mean? (Reply: 1, 2...)\n{opts}",
                        Intent.PAYMENT_INFORMATION, lang, "serious_financial",
                    )
                ok_sync, sync_ts = await self._try_refresh_sheets()
                if not ok_sync and self.refresh_sheets_fn is not None:
                    return self._simple_result(self._honest_payment_unavailable(lang), Intent.PAYMENT_INFORMATION, lang, "serious_financial")
                chosen = named_stu["students"][0]
                chosen_sid = chosen["student_id"]
                bundle = get_student_payment_bundle_by_id(self.db, chosen_sid)
                if bundle.get("summary"):
                    log_payment_audit(self.db, user_id, "public_named_lookup", "allowed", target_ref=chosen_sid)
                    reply = format_individual_payment(bundle["summary"], last_sync=bundle.get("last_sync") or sync_ts, lang=lang)
                elif bundle.get("id_name_conflict"):
                    reply = (
                        "⚠️ በዚህ መለያ ላይ የGoogle Sheets ሰንጠረዥ ግጭት ስላለ ትክክለኛውን መጠን አስተዳዳሪ እስኪያጣራ አልገልጽም።"
                        if lang != "english"
                        else "⚠️ There is a spreadsheet ID/name conflict for this record; an admin needs to reconcile it before displaying a balance."
                    )
                else:
                    lbl = chosen.get("amharic_name") or chosen.get("display_name") or chosen_sid
                    reply = (
                        f"ℹ️ {lbl} በዋናው የክፍያ መዝገብ (Google Sheets) ላይ ስላልተገኘ ይህ 0 ብር ከፍሏል ማለት አይደለም።"
                        if lang != "english"
                        else f"ℹ️ {lbl} is not listed on the live payment dashboard (this does NOT mean 0 ETB paid)."
                    )
                self.db.add_context(scope_key, "user", history_entry)
                self.db.add_context(scope_key, "assistant", reply)
                return self._simple_result(reply, Intent.PAYMENT_INFORMATION, lang, "serious_financial")

            if is_live_total_check:
                ok_sync, sync_ts = await self._try_refresh_sheets()
                if not ok_sync and self.refresh_sheets_fn is not None:
                    return self._simple_result(self._honest_payment_unavailable(lang), Intent.PAYMENT_INFORMATION, lang, "serious_financial")
                students_snap = self.db.get_students_snapshot()
                if not students_snap:
                    return self._simple_result(self._honest_payment_unavailable(lang), Intent.PAYMENT_INFORMATION, lang, "serious_financial")
                paid_cnt = sum(1 for s in students_snap if float(s.get("paid_amount", 0.0) or 0.0) > 0)
                tot_paid = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students_snap)
                tot_rem = sum(float(s.get("remaining_amount", 0.0) or 0.0) for s in students_snap)
                tb = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students_snap if "ቴሌብር" in str(s.get("payment_method", "")))
                cs = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students_snap if "ካሽ" in str(s.get("payment_method", "")))
                reply = (
                    f"📊 Live Google Sheets ({paid_cnt}/{len(students_snap)} students have paid)\n"
                    f"• Collected: {tot_paid:,.2f} ETB (Telebirr: {tb:,.2f} | Cash: {cs:,.2f})\n"
                    f"• Remaining: {tot_rem:,.2f} ETB\n"
                    f"🕒 Last synced: {sync_ts or 'unknown'}"
                    if lang == "english"
                    else f"📊 የቀጥታ Google Sheets ማጠቃለያ — {paid_cnt} ተማሪዎች ከፍለዋል (ከ{len(students_snap)} የተመዘገቡ)\n"
                    f"• የተሰበሰበ: {tot_paid:,.2f} ብር (ቴሌብር: {tb:,.2f} | ካሽ: {cs:,.2f})\n"
                    f"• ቀሪ የሚሰበሰብ: {tot_rem:,.2f} ብር\n"
                    f"🕒 መጨረሻ Sync: {sync_ts or 'unknown'}"
                )
                self.db.add_context(scope_key, "user", history_entry)
                self.db.add_context(scope_key, "assistant", reply)
                return self._simple_result(reply, Intent.PAYMENT_INFORMATION, lang, "serious_financial")

        # 3. Ambiguous payment query -> ask for clarification
        if is_ambiguous_payment_query(text):
            reply = (
                "የየቱን ብር ነው የጠየቅከው? የሳምንታዊ መዋጮ (100 ብር)፣ የጠቅላላ ግብ (3,500 ብር)፣ ወይስ የእስካሁኑ የተሰበሰበ ድምር?"
                if lang != "english"
                else "Which amount do you mean — the weekly contribution (100 ETB), the total target (3,500 ETB), or the current collected total?"
            )
            return self._simple_result(reply, Intent.PAYMENT_INFORMATION, lang, "serious_financial")

        # 4. Bare student-name shortcut (works for 1..8 words in messy translit/Amharic/English!)
        #    NEVER falls back to Gemini hallucinating "I don't know Abduselam"!
        if intent == Intent.UNKNOWN:
            stripped_words = [w for w in text.strip().split() if len(w.strip("?!.,፣።")) >= 2]
            if 1 <= len(stripped_words) <= 4:
                direct_stu = search_students(self.db, text, limit=5, allow_best_token_fallback=False)
                if direct_stu.get("students"):
                    if len(direct_stu["students"]) == 1:
                        self._clear_pending_choice(scope_key)
                        self._save_conv_memory(scope_key, last_student_id=direct_stu["students"][0]["student_id"], last_intent="STUDENT_INFO", last_question=text[:120])
                        reply = format_student_public_reply(direct_stu["students"][0], lang=lang, detailed=False)
                    else:
                        self._save_pending_choice(
                            scope_key,
                            "student",
                            [{"id": s["student_id"], "label": s["display_name"]} for s in direct_stu["students"]],
                        )
                        self._save_conv_memory(scope_key, last_intent="STUDENT_INFO", last_question=text[:120])
                        reply = format_short_disambiguation(direct_stu["students"], lang=lang)
                    self.db.add_context(scope_key, "user", history_entry)
                    self.db.add_context(scope_key, "assistant", reply)
                    return self._simple_result(reply, Intent.STUDENT_INFO, lang, "serious_directory")

            teasing_note_unk = self._teasing_policy_note(is_group, user_id, text=text)
            nuro_note_unk = self._nuro_complaint_note(is_group, user_id, text)
            no_exam_note_unk = (
                "\nNO_EXAM_SPAM: NEVER mention ሚኒስትሪ or ፈተና in this reply!"
                if self._load_conv_memory(scope_key).get("no_exam_spam")
                else ""
            )
            kezas_note_unk = (
                "\nSTOP NARRATING: If they just repeat 'ከዛስ' / 'and then', do NOT invent fake Hawassa lake/tea endings — give a quick funny comeback or flip a playful question back to them!"
                if is_group and low_clean.strip("?!.") in {"ከዛስ", "ከዛ", "and then", "then what"}
                else ""
            )
            unk_tone_tail = (
                "No project facts were retrieved. Talk strictly like a close, chill, funny friend (NO formal/professional tone unless USER_REGISTER is FORMAL_PROFESSIONAL). "
                if is_group
                else "No project facts were retrieved. This is a PRIVATE 1-on-1 DM: be calm, polite, clear, and helpful with NO joking, NO teasing, and NO roasting! "
            )
            history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
            user_prompt = (
                f"DETECTED_INTENT: UNKNOWN\n"
                f"DETECTED_LANGUAGE: {lang}\n"
                f"USER_REGISTER: {_detect_register(text)}\n"
                f"SENDER: {who}{reply_ctx_line}{teasing_note_unk}{nuro_note_unk}{no_exam_note_unk}{kezas_note_unk}{style_hint_line if is_group else ''}\n"
                f"USER MESSAGE:\n{text}\n\n"
                + unk_tone_tail
                + "NEVER mention Hawassa/ሚኒስትሪ unless asked, NEVER misgender or use another person's name, NEVER claim you're a Grade 8 student/secretary. "
                "Use recent chat history and REPLIED_TO_MESSAGE if helpful. Keep it 1–2 short sentences. NEVER invent project rules/decisions or fake names."
            )
            used_fallback = False
            try:
                reply = await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=(0.65 if is_group else 0.4))
            except Exception as exc:
                used_fallback = True
                logger.warning("Gemini UNKNOWN reply failed (%s); using clarification fallback.", exc)
                log_system_error(self.db, "ai_engine", "gemini_unknown_error", str(exc))
                reply = (
                    "Having a quick hiccup right now 😂 Please try again in a second."
                    if lang == "english"
                    else "አሁን ትንሽ ችግር ገጥሞኛል 😂 ቆይ እንደገና ሞክር።"
                )
            reply = _clean_reply_text(reply, lang)
            self.db.add_context(scope_key, "user", history_entry)
            self.db.add_context(scope_key, "assistant", reply)
            return {
                "reply": reply,
                "intent": intent.value,
                "language": lang,
                "tone": tone,
                "retrieved_facts": [],
                "scores": {},
                "prompt_context": user_prompt,
                "escalated": False,
                "escalation_reason": "",
                "used_fallback": used_fallback,
            }

        # 5. Record escalation for admin review when triggered
        if escalate:
            self.db.add_pending_question(
                question=text[:500],
                category=esc_reason or "escalation",
                reason="auto_escalation",
                user_id=user_id,
                username=username,
                chat_id=chat_id,
            )

        # 6. Retrieve strictly relevant, intent-filtered knowledge
        retrieved = self.retriever.retrieve(text, intent=intent.value, fact_limit=5, msg_limit=3)
        knowledge_block = self.retriever.format_for_prompt(retrieved)
        financial_block = ""
        if intent in {Intent.PAYMENT_INFORMATION, Intent.STUDENT_REGISTRATION, Intent.COMPLAINT}:
            financial_block = "\n\n" + self._build_live_financial_context()

        # 7. Shared group context (with sender name) or isolated DM context
        history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)

        user_prompt = (
            f"DETECTED_INTENT: {intent.value}\n"
            f"DETECTED_LANGUAGE: {lang}\n"
            f"DETECTED_TONE: {tone}\n"
            f"USER_REGISTER: {_detect_register(text)}\n"
            f"SENDER: {who}{reply_ctx_line}\n"
            f"NEEDS_HUMAN_ESCALATION: {escalate} ({esc_reason})\n\n"
            f"{knowledge_block}"
            f"{financial_block}\n\n"
            f"USER MESSAGE:\n{text}\n\n"
            "Keep facts accurate and private info protected. If USER_REGISTER is CASUAL_FRIEND, reply like a relaxed smart friend (short & natural, not stiff/corporate). Only sound formal if USER_REGISTER is FORMAL_PROFESSIONAL."
        )

        # 8. Call Gemini (with strict intent-aware fallback if API unavailable)
        used_fallback = False
        try:
            temp = 0.2 if intent in {Intent.PAYMENT_INFORMATION, Intent.STUDENT_REGISTRATION, Intent.COMPLAINT} else 0.45
            reply = await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=temp)
        except Exception as exc:
            used_fallback = True
            logger.warning("Gemini generation failed (%s); returning intent-aware fallback.", exc)
            log_system_error(self.db, "ai_engine", "gemini_generation_error", str(exc))
            reply = self._grounded_fallback(text, lang, intent, retrieved)
            self.db.add_pending_question(
                question=text[:500],
                category="llm_fallback",
                reason=str(exc)[:120],
                user_id=user_id,
                username=username,
                chat_id=chat_id,
            )

        reply = _clean_reply_text(reply, lang)
        self.db.add_context(scope_key, "user", history_entry)
        self.db.add_context(scope_key, "assistant", reply)

        return {
            "reply": reply,
            "intent": intent.value,
            "language": lang,
            "tone": tone,
            "retrieved_facts": [f["fact_id"] for f in retrieved.get("facts", [])],
            "scores": retrieved.get("scores", {}),
            "prompt_context": user_prompt,
            "escalated": escalate,
            "escalation_reason": esc_reason,
            "used_fallback": used_fallback,
        }

    async def answer_media(
        self,
        media_kind: str,
        media_bytes: Optional[bytes],
        mime_type: str,
        caption: str = "",
        sticker_emoji: str = "",
        sticker_set: str = "",
        user_id: int | None = None,
        username: str = "",
        chat_id: str = "",
        is_group: bool = False,
        sender_name: str = "",
        replied_to_text: str = "",
    ) -> Dict[str, Any]:
        """
        Multimodal Gemini handler for stickers, photos, and Amharic/English voice notes.
        Reuses the exact same JEBERTI AI friend-first personality, conversation history,
        teasing-pause guard, and no_exam_spam mute — zero impact on text/DB performance.
        """
        who = (sender_name or username or "Student").strip()
        scope_key = f"group:{chat_id}" if (is_group and chat_id) else f"user:{user_id}"
        cap = (caption or "").strip()
        lang = detect_language(cap) if cap else "amharic"
        history = self.db.get_context(scope_key, limit=self.settings.max_context_messages)
        reply_ctx_line = (
            f"\nREPLIED_TO_MESSAGE: {replied_to_text.strip()[:260]}\n"
            if replied_to_text and replied_to_text.strip()
            else ""
        )
        teasing_note = self._teasing_policy_note(is_group, user_id)
        no_nuro_media = (
            "\nNO_NURO_COMPLAINT: Do NOT mention ኑሮ, cost of living, prices (bread/shiro/oil/ቆርቆሮ/sugar/bajaj), "
            "or complain about life in this reply — EVEN IF recent chat history did! React strictly to the media itself."
        )
        no_exam_note = (
            "\nNO_EXAM_SPAM: NEVER mention ሚኒስትሪ or ፈተና in this reply!"
            if self._load_conv_memory(scope_key).get("no_exam_spam")
            else ""
        )

        if media_kind == "voice":
            prompt_body = (
                "The user just sent you a VOICE MESSAGE (may be Amharic, English, or mixed Amharic+English!). "
                "Listen carefully to what they actually said and reply directly to it in 1–2 short, natural, spoken everyday Ethiopian Amharic sentences "
                "(or casual English if they spoke English). Your reply will be read aloud with a male Amharic voice — keep it crisp, clear, and conversational (avoid heavy emojis, bullet lists, or markdown). "
                "NEVER invent payment balances, student IDs, Fayda IDs, phone numbers, or fake facts; if they ask about a specific student's payment, tell them to type the name in text so you can check the live sheet!"
            )
            hist_tag = f"[Voice message]{(' ' + cap) if cap else ''}"
            temp = 0.6
        elif media_kind == "sticker":
            meta = []
            if sticker_emoji:
                meta.append(f"emoji={sticker_emoji}")
            if sticker_set:
                meta.append(f"pack={sticker_set}")
            meta_str = f" ({', '.join(meta)})" if meta else ""
            prompt_body = (
                f"The user sent a Telegram STICKER{meta_str}. "
                + (
                    "Look closely at the sticker image (faces, text, meme, vibe) and react naturally and humorously in 1 short everyday Ethiopian Amharic sentence "
                    "(or casual English if recent chat is English). Do NOT say you can't see stickers! Do NOT repeat canned jokes or drag Hawassa/ሚኒስትሪ into it."
                    if is_group
                    else "Look closely at the sticker image (faces, text, meme, vibe) and respond politely and concisely in 1 calm, friendly Amharic sentence (NO joking, roasting, or teasing in private DM!)."
                )
            )
            hist_tag = f"[Sticker {sticker_emoji or ''}]".strip()
            temp = 0.72 if is_group else 0.4
        else:
            prompt_body = (
                "The user sent a PHOTO"
                + (f" with caption: {cap}" if cap else "")
                + ". Look closely at the image (text, objects, screenshot, question, meme) and respond naturally, concisely (1–3 short sentences), and helpfully in everyday Ethiopian Amharic "
                "(or English if the caption is in English). If it's a school/math problem or error screenshot, help solve it clearly! Never expose private info like Fayda IDs or phone numbers visible in images."
            )
            hist_tag = f"[Photo]{(' ' + cap) if cap else ''}"
            temp = 0.5

        user_prompt = (
            f"DETECTED_MEDIA: {media_kind.upper()}\n"
            f"USER_REGISTER: {_detect_register(cap) if cap else 'CASUAL_FRIEND'}\n"
            f"SENDER: {who}{reply_ctx_line}{teasing_note}{no_nuro_media}{no_exam_note}\n\n"
            f"{prompt_body}"
        )

        used_fallback = False
        try:
            if media_bytes and hasattr(self.llm, "generate_multimodal"):
                reply = await self.llm.generate_multimodal(
                    SYSTEM_PROMPT,
                    user_prompt,
                    media_bytes=media_bytes,
                    mime_type=mime_type,
                    history=history,
                    temperature=temp,
                )
            else:
                reply = await self._call_llm(SYSTEM_PROMPT, user_prompt, history=history, temperature=temp)
        except Exception as exc:
            used_fallback = True
            logger.warning("Gemini multimodal (%s) failed: %s", media_kind, exc)
            log_system_error(self.db, "ai_engine", f"gemini_{media_kind}_error", str(exc))
            if media_kind == "voice":
                reply = "ይቅርታ ብሮ፣ ድምጹን አሁን መስማት አልቻልኩም — ቆይ እንደገና ላከው ወይም በጽሁፍ ጻፍልኝ!"
            elif media_kind == "sticker":
                reply = f"ሃሃ {sticker_emoji or '😂'} አሁን ትንሽ ስቲከሩ አልተከፈተልኝም — ቆይ እንደገና ላከው!"
            else:
                reply = "ይቅርታ፣ ፎቶውን አሁን ማንበብ አልቻልኩም — ቆይ እንደገና ሞክር ወይም በጽሁፍ ንገረኝ!"

        reply = _clean_reply_text(reply, lang)
        hist_user = f"{who}: {hist_tag}" if is_group else hist_tag
        self.db.add_context(scope_key, "user", hist_user)
        self.db.add_context(scope_key, "assistant", reply)
        return {
            "reply": reply,
            "intent": f"MEDIA_{media_kind.upper()}",
            "language": lang,
            "tone": "playful" if media_kind == "sticker" else "casual",
            "retrieved_facts": [],
            "scores": {},
            "prompt_context": user_prompt,
            "escalated": False,
            "escalation_reason": "",
            "used_fallback": used_fallback,
        }

    def _detect_student_tone(self, text: str) -> str:
        """Return 'provocative', 'kind', or 'neutral' to scale group banter intensity."""
        low = (text or "").lower()
        if any(
            k in low
            for k in (
                "ደደብ", "ጀዝባ", "አህያ", "ፋራ", "ዱቄቱ", "ከብቶ", "ቆዳ", "እበቶ",
                "ጥናዣም", "ነጃሳ", "ከረፈፍ", "ቡዳ", "ስደበ", "ስድብ", "ሮስት",
                "ዝም በል", "ውሻ", "አትችልም", "ምን አገባህ", "አፈሳ", "ለማኝ", "አዟሪ",
                "የሆንክ ልጅ", "dedeb", "stupid", "idiot", "dumb", "shut up",
                "loser", "noob", "trash", "clown", "roast",
            )
        ):
            return "provocative"
        if any(
            k in low
            for k in (
                "እባክህ", "እባክሽ", "እባክዎ", "አመሰግናለሁ", "አመሰግናለው", "እናመሰግናለን",
                "ጀዛከላህ", "ጀዛክ", "ባረከላህ", "ይቅርታ", "ሰላም", "እንዴት ነህ", "እንዴት ነሽ",
                "ደህና ነህ", "ደህና ነሽ", "መልካም", "በጣም ጥሩ", "ጎበዝ", "አሪፍ ነህ",
                "ወንድሜ", "እህቴ", "please", "thank you", "thanks", "thank u",
                "sorry", "kindly", "salam", "selam", "hello", "good morning", "good night", "appreciate",
            )
        ):
            return "kind"
        return "neutral"

    def _teasing_policy_note(
        self, is_group: bool, user_id: int | None, is_religious: bool = False, text: str = ""
    ) -> str:
        """
        Strict DM vs Group personality split + tone-matched intensity:
        - Religious chats: ALWAYS warm & respectful.
        - Private DM (`is_group=False`): NEVER joke, roast, or tease — calm, clear, helpful, respectful!
        - Group (`is_group=True`):
          * kind/polite student -> warm & minimal teasing (NO harsh `አንተ ... የሆንክ ልጅ` roast!)
          * provocative/rude student -> full playful `አንተ ... የሆንክ ልጅ` comeback!
          * neutral chat -> occasional light banter (1 in 3 turns).
        """
        if is_religious:
            return "\nRESPECTFUL_RELIGIOUS: Keep this warm, respectful, and genuinely helpful — ZERO roasting, mocking, or joking about prayer/zikr/religion!"
        if not is_group:
            return "\nPRIVATE_DM_SERIOUS: This is a PRIVATE 1-on-1 bot chat (DM). Do NOT joke, do NOT roast, do NOT tease, and do NOT use banter words or insults! Respond calmly, politely, clearly, and helpfully."
        if self._is_teasing_paused(user_id):
            return "\nIMPORTANT: This user asked you to stop teasing — be completely calm, warm, and polite with ZERO teasing."
        if text and (detect_mood(text) == "stressed" or _detect_register(text) == "FORMAL_PROFESSIONAL"):
            return "\nRESPECTFUL_TONE: Keep this warm, supportive, and clear — NO roasting or banter words in this reply."
        tone = self._detect_student_tone(text)
        if tone == "kind":
            return (
                '\nKIND_STUDENT_TONE: The student is speaking kindly/politely. Keep your reply warm, respectful, and friendly '
                'with LESS/MINIMAL teasing — NO harsh roast phrase like "አንተ ... የሆንክ ልጅ"!'
            )
        if tone == "provocative":
            return (
                "\nPROVOCATIVE_ROAST_MODE: The student is teasing/being rude! Talk like a hilarious Ethiopian school buddy — "
                + self._get_banter_words_hint()
                + " Never invent fake gibberish words, never repeat the same phrase twice in a row, and NEVER insult real parents, religion, ethnicity, disability, or appearance!"
            )
        if self._pick_rotating("neutral_banter_turn", ["off", "off", "on"]) == "on":
            return (
                "\nLIGHT GROUP BANTER: Keep it relaxed and witty — "
                + self._get_banter_words_hint()
                + " Use lightly only if it fits naturally!"
            )
        return "\nRELAXED GROUP CHAT: Be witty and friendly like a classmate, no forced insult phrase needed on this turn."

    def _nuro_complaint_note(
        self, is_group: bool, user_id: int | None, text: str, is_religious: bool = False
    ) -> str:
        """
        Keep lighthearted Ethiopian `ኑሮ` complaints rare (20% — 1 out of every 5 group casual chats,
        specifically messages 5, 10, 15... so the first 4 messages after restart are 100% clean!).
        On the other 80% of turns, emits an explicit `NO_NURO_COMPLAINT` override so Gemini stops
        mimicking old `ኑሮ` complaints from conversation history.
        """
        _no_nuro = (
            "\nNO_NURO_COMPLAINT: Do NOT mention ኑሮ, cost of living, prices (bread/shiro/oil/sugar/bajaj/ቆርቆሮ), "
            "power cuts, disappearing data, or complain about life in this reply — EVEN IF recent chat history did! "
            "Keep your reply fresh, normal, and directly on topic."
        )
        if not is_group or is_religious or self._is_teasing_paused(user_id):
            return _no_nuro
        if detect_mood(text) == "stressed":
            return _no_nuro
        if _detect_register(text) == "FORMAL_PROFESSIONAL":
            return _no_nuro
        # Deterministic 1-in-5 cadence: turns 1-4 OFF, turn 5 ON (20% ON, 80% OFF!)
        turn_key = "nuro_turn_counter"
        try:
            turn_idx = int(self.db.get_state(turn_key, "0") or "0")
        except ValueError:
            turn_idx = 0
        next_idx = turn_idx + 1
        self.db.set_state(turn_key, str(next_idx))
        if next_idx % 5 != 0:
            return _no_nuro
        angles = (
            "bread, injera, shiro & cooking oil prices (ኑሮ ውድነት)",
            "bajaj/taxi fare jumping up every week",
            "electricity going out right when your phone needs charge",
            "mobile data vanishing in 2 minutes & slow Wi-Fi",
            "waking up early with zero sleep",
            "sugar, tea & coffee prices hurting the pocket",
            "wallet going dry before the week even ends",
            "phone battery dropping to 2% at the worst moment",
            "mud/dust ruining clean shoes five minutes after leaving home",
            "endless daily running around & errands",
        )
        angle = self._pick_rotating("nuro_angle", list(angles))
        return (
            f"\nNURO_COMPLAINT_REQUIRED: Weave ONE short, fresh, hilarious dramatic Ethiopian complaint about `ኑሮ` "
            f"(angle: {angle}) right into your reply — playful everyday comedy only, NEVER depressing/hopeless, "
            f"never invent exact fake prices/stats, and still answer the user's message!"
        )

    def _pick_playful_banter_line(self) -> str:
        """
        Return a clean, authentic Ethiopian `"አንተ የ... ልጅ!"` playful banter comeback
        rotating deterministically through the admin-managed `playful_banter_words` table (NO gibberish, NO `ኑሮ` whine!).
        """
        import random as _rand
        try:
            with self.db._lock:
                rows = self.db._conn.execute("SELECT word FROM playful_banter_words ORDER BY rowid ASC").fetchall()
            words = [r["word"] for r in rows if r["word"]]
        except Exception:
            words = []
        y_phrases = [w for w in words if "ልጅ" in w]
        pool = y_phrases if y_phrases else words
        if not pool:
            return "አንተ የልጅ ቡዳ! 😂"
        pick = self._pick_rotating("roast_req_pick", pool)
        lead = _rand.choice(["ሁሁይ!", "አረ ባክህ!", "ተው እንጂ!"])
        if pick.startswith("አንተ") or pick.startswith("ያንተ"):
            return f"{lead} {pick}! 😂"
        return f"{lead} አንተ {pick}! 😂"

    def _get_banter_words_hint(self) -> str:
        """
        Rotate the user's signature saved Ethiopian banter phrases (incl. all `ልጅ` phrases,
        admin-added `/add_roast` words, and core slang like `ነጃሳ`, `ከረፈፍ`, `ዱቄቱ`, `ጀዝባ`, `ቆዳ`,
        `በቀሉ`, `አበበች`, `እበቶ`, `ከብቶ`, `ጥናዣም`) so Gemini actually uses them naturally in group chats!
        """
        import random as _rand
        _core_user_set = {
            "አንተ የልጅ ቡዳ", "አንተ ሚሊሻ የሆንክ ልጅ", "አንተ አንጥፎ ለማኝ የሆንክ ልጅ", "አንተ አንጧይ ጡባይ የሆንክ ልጅ",
            "አንተ የለቅሶ ቤት ጥሩምባ ነፊ የሆንክ ልጅ", "አንተ ቆሎ በወጥ በልቶ አዳሪ የሆንክ ልጅ", "አንተ ገንፎ በሻይ በልቶ አዳሪ የሆንክ ልጅ",
            "ነጃሳ", "አንተ ዘንጋዳ ሻጭ የሆንክ ልጅ", "አንተ ጌሾ ወቃጭ የሆንክ ልጅ", "ከረፈፍ", "አንተ ቆዳ ቸርቻሪ የሆንክ ልጅ",
            "አንተ እበት አዟሪ የሆንክ ልጅ", "ያንተ አይነቱን ማሳፈስ ነበር አፈሳ ፊት",
            "ቆዳ", "በቀሉ", "አበበች", "እበቶ", "ከብቶ", "ጥናዣም", "ዱቄቱ", "ጀዝባ",
        }
        try:
            with self.db._lock:
                rows = self.db._conn.execute(
                    "SELECT word, added_by FROM playful_banter_words ORDER BY rowid ASC"
                ).fetchall()
            words = [r["word"] for r in rows if r["word"]]
            priority = [r["word"] for r in rows if r["word"] and (r["word"] in _core_user_set or "ልጅ" in r["word"] or r["added_by"] is not None)]
        except Exception:
            words, priority = [], []
        if not words:
            return ""
        sig_pool = priority if priority else words
        chosen = self._pick_rotating("sig_banter_pick", sig_pool)
        others = [w for w in words if w != chosen]
        extras = ", ".join(_rand.sample(others, k=min(3, len(others)))) if others else ""
        extra_str = f" (other saved options: {extras})" if extras else ""
        return (
            f'ACTUALLY USE this exact saved playful banter phrase naturally inside your witty group reply: "{chosen}"'
            f"{extra_str} — adapt grammar smoothly so it reads like natural Ethiopian friend joking (not pasted robotically)!"
        )

    def _is_hamza_sigma_trigger(self, text: str) -> bool:
        """Trigger Hamza's Sigma + laptop-girlfriend punchline ONLY when asked about his girlfriend or teasing/attacking him."""
        low = (text or "").lower()
        mentions_hamza = any(k in low for k in ("ሀምዛ", "ሐምዛ", "ሃምዛ", "ሀምዙ", "ሐምዙ", "hamza", "hamzu", "hamzuu"))
        if not mentions_hamza:
            return False
        gf_or_attack = any(
            k in low
            for k in (
                "ፍቅረኛ", "ሴት ጓደኛ", "ሚስት", "girlfriend", "gf", "crush", "wife",
                "ስደበው", "ስድብ", "ሮስት", "ተጫወትበት", "አዋርደው", "መታው", "ጥቃት",
                "insult hamza", "roast hamza", "attack hamza", "hate hamza",
                "ደደብ", "ጀዝባ", "ዱቄቱ", "ቀልድበት", "ሲግማ", "sigma",
            )
        )
        return gf_or_attack

    def _pick_rotating(self, key: str, pool: list[str]) -> str:
        state_key = f"rotate_{key}"
        try:
            idx = int(self.db.get_state(state_key, "0") or "0")
        except ValueError:
            idx = 0
        msg = pool[idx % len(pool)]
        self.db.set_state(state_key, str((idx + 1) % len(pool)))
        return msg

    def _simple_result(self, reply: str, intent: Intent, lang: str, tone: str) -> Dict[str, Any]:
        return {
            "reply": reply,
            "intent": intent.value,
            "language": lang,
            "tone": tone,
            "retrieved_facts": [],
            "scores": {},
            "prompt_context": "",
            "escalated": False,
            "escalation_reason": "",
            "used_fallback": False,
        }

    def _grounded_fallback(
        self,
        text: str,
        lang: str,
        intent: Intent,
        retrieved: Dict[str, Any],
    ) -> str:
        # Registration count from live sheet
        if intent == Intent.STUDENT_REGISTRATION:
            students = self.db.get_students_snapshot()
            if students:
                return (
                    f"According to the latest synced sheet, {len(students)} students are currently registered."
                    if lang == "english"
                    else f"በመጨረሻ በተመሳሰለው የGoogle Sheets መዝገብ መሠረት {len(students)} ተማሪዎች ተመዝግበዋል።"
                )
            return (
                "Current registration count could not be verified from Google Sheets right now."
                if lang == "english"
                else "ወቅታዊው የተማሪዎች ብዛት ለጊዜው ከGoogle Sheets ማረጋገጥ አልተቻለም።"
            )

        # Payment summary from live sheet or verified payment rule
        if intent == Intent.PAYMENT_INFORMATION:
            students = self.db.get_students_snapshot()
            if any(w in text.lower() for w in ("የዚህ ሳምንት", "ሳምንት", "weekly", "penalty", "ቅጣት", "ሀሙስ", "ሰኞ", "እሮብ")):
                f = self.db.get_fact("FACT-006")
                if f:
                    return f["info"]
            if students:
                total = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students)
                rem = sum(float(s.get("remaining_amount", 0.0) or 0.0) for s in students)
                return (
                    f"Latest synced sheet ({len(students)} students): {total:,.0f} ETB collected, {rem:,.0f} ETB remaining."
                    if lang == "english"
                    else f"በመጨረሻ በተመሳሰለው መረጃ መሠረት ({len(students)} ተማሪዎች): {total:,.0f} ብር ተሰብስቧል፣ {rem:,.0f} ብር ይቀራል።"
                )

        # Trip date/destination
        if intent == Intent.TRIP_INFORMATION:
            if any(w in text.lower() for w in ("መቼ", "ቀን", "when", "date")):
                f = self.db.get_fact("FACT-003")
                if f:
                    return f["info"]

        # Organizer info
        if intent == Intent.ORGANIZER_INFORMATION:
            f = self.db.get_fact("FACT-012")
            if f:
                return f["info"]

        # Specific matched fact only (never dump unrelated facts!)
        facts = retrieved.get("facts", [])
        if facts and intent not in NON_KNOWLEDGE_INTENTS:
            return f"{facts[0]['info']}"

        return (
            "Sorry, I don't have confirmed information about that yet. Could you rephrase or ask a project admin?"
            if lang == "english"
            else "ይቅርታ፣ ስለዚህ ጉዳይ የተረጋገጠ መረጃ የለኝም። በሌላ መንገድ ትገልጸዋለህ ወይም አስተዳደሩን ትጠይቃለህ?"
        )
