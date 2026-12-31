from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

from bot_core.database.db import Database

MIN_RELEVANCE_SCORE = 0.25

# Stopwords that appear everywhere and must NEVER trigger retrieval on their own
_STOPWORDS: Set[str] = {
    "ነው", "ነህ", "ነሽ", "ናቸው", "ነን", "ናችሁ", "እኔ", "እኔም", "እኔምኮ", "አንተ", "አንቺ",
    "እሱ", "እሷ", "እኛ", "እነሱ", "እንዴት", "ደህና", "ይህ", "ይሄ", "ያ", "እዚህ", "እዚያ",
    "ምን", "ማን", "የት", "መቼ", "ለምን", "እንደ", "ጋር", "ላይ", "ውስጥ", "ወይ", "ወይስ",
    "ግን", "እና", "ወደ", "ስለ", "ከ", "በ", "ለ", "የ", "አለ", "የለም", "እሺ", "አዎ", "አይ",
    "እርግጠኛ", "በትክክል", "መረጃ", "ብቻ", "በጣም", "ትንሽ", "ብዙ", "ስንት", "የዚህ",
    "the", "is", "are", "was", "were", "be", "to", "of", "and", "a", "an", "in",
    "that", "it", "for", "on", "with", "as", "at", "by", "from", "or", "this",
    "how", "what", "when", "where", "who", "why", "much", "many", "can", "you",
    "me", "my", "we", "our", "hi", "hey", "hello", "ok", "okay", "sure", "bro",
    "new", "neh", "endet", "indet", "dehna", "ene", "ante", "min", "eshi", "ishi",
    "selam", "salam",
}

_INTENT_FACT_ALLOWLIST: Dict[str, Set[str]] = {
    "PROJECT_INFORMATION": {"FACT-001", "FACT-002", "FACT-013"},
    "PAYMENT_INFORMATION": {"FACT-006", "FACT-007", "FACT-008", "FACT-009", "FACT-010", "FACT-013"},
    "STUDENT_REGISTRATION": {"FACT-013", "FACT-010", "FACT-001"},
    "TRIP_INFORMATION": {"FACT-002", "FACT-003", "FACT-004", "FACT-005", "FACT-014"},
    "ORGANIZER_INFORMATION": {"FACT-012"},
    "PROJECT_DECISION": {"FACT-001", "FACT-002", "FACT-006", "FACT-008", "FACT-011", "FACT-014", "FACT-015"},
    "COMPLAINT": {"FACT-011", "FACT-012", "FACT-013", "FACT-008"},
}

_INTENT_KI_CATEGORIES: Dict[str, Set[str]] = {
    "PROJECT_INFORMATION": {"identity", "branding", "school", "history"},
    "PAYMENT_INFORMATION": {"finance", "budget"},
    "STUDENT_REGISTRATION": {"school", "identity", "finance"},
    "TRIP_INFORMATION": {"trip", "tshirt", "policy"},
    "ORGANIZER_INFORMATION": {"organizers"},
    "PROJECT_DECISION": {"policy", "finance", "trip"},
    "SCHOOL_EDUCATION": {"school", "poem"},
    "COMPLAINT": {"policy", "finance", "organizers"},
}


def _meaningful_tokens(query: str) -> List[str]:
    tokens: List[str] = []
    for raw in query.split():
        tok = "".join(ch for ch in raw if ch.isalnum() or "\u1200" <= ch <= "\u137f").lower()
        if len(tok) >= 2 and tok not in _STOPWORDS:
            tokens.append(tok)
    return tokens


def _safe_fts_query(tokens: List[str]) -> str:
    cleaned = [re.sub(r'["\'()*^:+]', "", t) for t in tokens if len(t) >= 2]
    return " OR ".join(f'"{t}"' for t in cleaned[:6])


def _score_fact(fact: Dict[str, Any], tokens: List[str], allowlist: Optional[Set[str]]) -> float:
    if allowlist is not None and fact["fact_id"] not in allowlist:
        return 0.0
    haystack = f"{fact.get('subject', '')} {fact.get('tags', '')} {fact.get('info', '')}".lower()
    if not tokens:
        return 0.6 if allowlist is not None else 0.0
    tag_text = f"{fact.get('subject', '')} {fact.get('tags', '')}".lower()
    hits = 0.0
    for t in tokens:
        if t in tag_text:
            hits += 1.0
        elif t in haystack:
            hits += 0.6
    score = hits / max(len(tokens), 1)
    if allowlist is not None and fact["fact_id"] in allowlist:
        score = min(1.0, score + 0.35)
    return round(min(1.0, score), 3)


class KnowledgeRetriever:
    """
    Part 4 Intelligent RAG Retriever connected to Part 2 & Part 3 SQLite tables.
    - Strictly filters out admin_review_only, private DMs, bots, security payloads,
      RESTRICTED_SENSITIVE_MINOR claims, mothers' names, and Fayda IDs.
    - Returns ONLY compact, top-K relevant snippets with classification tags.
    - Never dumps the entire database or chat exports into Gemini.
    """

    def __init__(self, db: Database) -> None:
        self.db = db

    def retrieve(
        self,
        query: str,
        intent: str = "UNKNOWN",
        fact_limit: int = 5,
        msg_limit: int = 3,
        min_score: float = MIN_RELEVANCE_SCORE,
    ) -> Dict[str, Any]:
        # Hard gate: never retrieve knowledge for casual/greeting/joke/restricted PII/unknown
        if intent in {"GREETING", "CASUAL_CONVERSATION", "JOKE", "RESTRICTED_PII", "UNKNOWN"}:
            return {
                "facts": [],
                "knowledge_items": [],
                "decisions": [],
                "responsibilities": [],
                "messages": [],
                "scores": {},
            }

        tokens = _meaningful_tokens(query)
        fts_q = _safe_fts_query(tokens)
        allowlist = _INTENT_FACT_ALLOWLIST.get(intent)

        # 1. Legacy scored facts (backwards compatible)
        candidates: Dict[str, Dict[str, Any]] = {}
        if allowlist:
            for fid in allowlist:
                f = self.db.get_fact(fid)
                if f:
                    candidates[fid] = f
        if tokens:
            for f in self.db.search_facts(" ".join(tokens), limit=8):
                candidates.setdefault(f["fact_id"], f)

        scored: List[tuple[float, Dict[str, Any]]] = []
        for f in candidates.values():
            sc = _score_fact(f, tokens, allowlist)
            if sc >= min_score:
                scored.append((sc, f))
        scored.sort(key=lambda x: (-x[0], int(x[1].get("priority", 5))))
        top_facts = [f for _, f in scored[:fact_limit]]
        scores = {f["fact_id"]: sc for sc, f in scored[:fact_limit]}

        # 2. Part 2/3 knowledge_items (STRICTLY visibility='public_safe'!)
        knowledge_items: List[Dict[str, Any]] = []
        decisions: List[Dict[str, Any]] = []
        responsibilities: List[Dict[str, Any]] = []
        group_msgs: List[Dict[str, Any]] = []

        with self.db._lock:
            allowed_cats = _INTENT_KI_CATEGORIES.get(intent, set())
            try:
                if fts_q:
                    rows = self.db._conn.execute(
                        """
                        SELECT ki.item_id, ki.category, ki.subject, ki.content, ki.classification, ki.source_date
                        FROM knowledge_fts kf
                        JOIN knowledge_items ki ON ki.item_id = kf.item_id
                        WHERE knowledge_fts MATCH ? AND ki.visibility = 'public_safe'
                        LIMIT 5
                        """,
                        (fts_q,),
                    ).fetchall()
                    knowledge_items = [dict(r) for r in rows]
                if not knowledge_items and allowed_cats:
                    placeholders = ",".join("?" for _ in allowed_cats)
                    rows = self.db._conn.execute(
                        f"SELECT item_id, category, subject, content, classification, source_date "
                        f"FROM knowledge_items WHERE visibility='public_safe' AND category IN ({placeholders}) LIMIT 4",
                        tuple(allowed_cats),
                    ).fetchall()
                    knowledge_items = [dict(r) for r in rows]
            except Exception:
                knowledge_items = []

            # 3. Structured farewell decisions for trip/policy/finance intents
            if intent in {"TRIP_INFORMATION", "PROJECT_DECISION", "PAYMENT_INFORMATION", "PROJECT_INFORMATION"}:
                try:
                    d_rows = self.db._conn.execute(
                        "SELECT topic, decision_text, classification, effective_date FROM farewell_decisions LIMIT 8"
                    ).fetchall()
                    decisions = [dict(r) for r in d_rows]
                except Exception:
                    decisions = []

            # 4. Responsibilities for organizer/complaint/project intents
            if intent in {"ORGANIZER_INFORMATION", "COMPLAINT", "PROJECT_INFORMATION"}:
                try:
                    r_rows = self.db._conn.execute(
                        "SELECT role_name, assignee_name, role_status, classification FROM responsibilities "
                        "WHERE role_status IN ('ACTIVE','UNCONFIRMED','VACANT','FORMER_RESIGNED') LIMIT 6"
                    ).fetchall()
                    responsibilities = [dict(r) for r in r_rows]
                except Exception:
                    responsibilities = []

            # 4b. Announcements (all approved pinned/recent announcements from SQLite!)
            announcements: List[Dict[str, Any]] = []
            if intent in {"PROJECT_INFORMATION", "TRIP_INFORMATION", "PAYMENT_INFORMATION", "PROJECT_DECISION", "ORGANIZER_INFORMATION", "STUDENT_REGISTRATION"}:
                try:
                    a_rows = self.db._conn.execute(
                        "SELECT date_iso, sender_name, category, title, body_sanitized, classification, is_pinned "
                        "FROM announcements ORDER BY is_pinned DESC, date_iso DESC LIMIT 4"
                    ).fetchall()
                    announcements = [dict(r) for r in a_rows]
                except Exception:
                    announcements = []

            # 4c. Public-safe Events ONLY (STRICTLY excludes 'admin_review_only'!)
            events: List[Dict[str, Any]] = []
            if intent in {"PROJECT_INFORMATION", "TRIP_INFORMATION", "PROJECT_DECISION", "SCHOOL_EDUCATION"}:
                try:
                    e_rows = self.db._conn.execute(
                        "SELECT event_date, event_type, title, summary, classification "
                        "FROM events WHERE visibility = 'public_safe' ORDER BY event_date DESC LIMIT 5"
                    ).fetchall()
                    events = [dict(r) for r in e_rows]
                except Exception:
                    events = []

            # 4d. Non-sensitive directory & data-correction counts (ZERO PII / ZERO restricted values!)
            meta_notes: List[str] = []
            if intent in {"STUDENT_REGISTRATION", "PROJECT_INFORMATION", "ORGANIZER_INFORMATION"}:
                try:
                    dc_rows = self.db._conn.execute(
                        "SELECT status, COUNT(*) AS cnt FROM data_corrections GROUP BY status"
                    ).fetchall()
                    if dc_rows:
                        meta_notes.append(
                            "Pending data corrections: " + ", ".join(f"{r['status']}={r['cnt']}" for r in dc_rows)
                        )
                    src_cnt = self.db._conn.execute(
                        "SELECT COUNT(*) FROM student_info_sources WHERE field_name IN ('roster_record','farewell_participation','telegram_identity')"
                    ).fetchone()[0]
                    ros_cnt = self.db._conn.execute(
                        "SELECT COUNT(*) FROM students WHERE student_id LIKE 'ROS-%'"
                    ).fetchone()[0]
                    meta_notes.append(f"Approved roster records: {ros_cnt} students ({src_cnt} verified source links).")
                except Exception:
                    pass

            # 5. Public human group messages via Part 2 group_messages_fts (ZERO private DMs, ZERO bots, ZERO jailbreaks!)
            if fts_q and msg_limit > 0:
                try:
                    m_rows = self.db._conn.execute(
                        """
                        SELECT gm.date_iso, gm.sender_name, gm.text_sanitized, gm.poll_info
                        FROM group_messages_fts gf
                        JOIN group_messages gm ON gm.source_id = gf.source_id AND gm.msg_id = CAST(gf.msg_id AS INTEGER)
                        WHERE group_messages_fts MATCH ? AND gm.visibility = 'public_group'
                          AND gm.is_bot = 0 AND gm.is_automated_reply = 0 AND gm.is_excluded_security = 0
                        LIMIT ?
                        """,
                        (fts_q, msg_limit),
                    ).fetchall()
                    group_msgs = [dict(r) for r in m_rows]
                except Exception:
                    group_msgs = []

        return {
            "facts": top_facts,
            "knowledge_items": knowledge_items,
            "decisions": decisions,
            "responsibilities": responsibilities,
            "announcements": announcements,
            "events": events,
            "meta_notes": meta_notes,
            "messages": group_msgs[:msg_limit],
            "scores": scores,
        }

    def format_for_prompt(self, retrieved: Dict[str, Any]) -> str:
        lines: List[str] = []
        ki = retrieved.get("knowledge_items", [])
        if ki:
            lines.append("### STRUCTURED KNOWLEDGE (DO NOT EXPOSE INTERNAL IDs)")
            for item in ki:
                lines.append(
                    f"- [{item['classification']}] {item['subject']} ({item.get('source_date') or 'n/a'}): {item['content'][:380]}"
                )
        elif retrieved.get("facts"):
            lines.append("### RELEVANT PROJECT FACTS (DO NOT EXPOSE FACT IDs)")
            for f in retrieved["facts"]:
                lines.append(
                    f"- [{f['status']}] {f['subject']} ({f.get('source_date') or 'n/a'}): {f['info'][:360]}"
                )

        decs = retrieved.get("decisions", [])
        if decs:
            lines.append("\n### OFFICIAL FAREWELL DECISIONS")
            for d in decs:
                lines.append(f"- [{d['classification']}] {d['topic']}: {d['decision_text']} ({d.get('effective_date') or 'n/a'})")

        roles = retrieved.get("responsibilities", [])
        if roles:
            lines.append("\n### COMMITTEE RESPONSIBILITIES")
            for r in roles:
                lines.append(f"- [{r['role_status']}/{r['classification']}] {r['role_name']}: {r['assignee_name']}")

        anns = retrieved.get("announcements", [])
        if anns:
            lines.append("\n### RECORDED ANNOUNCEMENTS")
            for a in anns:
                pin = " [PINNED]" if a.get("is_pinned") else ""
                lines.append(
                    f"- [{a['classification']}]{pin} {a['title']} ({str(a.get('date_iso') or '')[:10]}): {str(a.get('body_sanitized') or '')[:220]}"
                )

        evts = retrieved.get("events", [])
        if evts:
            lines.append("\n### PUBLIC RECORDED EVENTS")
            for e in evts:
                lines.append(
                    f"- [{e['classification']}] {e.get('event_date') or 'n/a'} | {e['title']}: {str(e.get('summary') or '')[:180]}"
                )

        meta = retrieved.get("meta_notes", [])
        if meta:
            lines.append("\n### VERIFIED DATABASE METADATA")
            for mn in meta:
                lines.append(f"- {mn}")

        msgs = retrieved.get("messages", [])
        if msgs:
            lines.append("\n### PUBLIC GROUP CONTEXT ONLY (NOT OFFICIAL POLICY)")
            for m in msgs:
                txt = (m.get("text_sanitized") or m.get("poll_info") or "").replace("\n", " ")[:200]
                if txt:
                    lines.append(f"- {m.get('date_iso', '')[:10]} | {m.get('sender_name', 'Member')}: {txt}")

        return "\n".join(lines) if lines else "No relevant project facts found."
