from __future__ import annotations

from typing import Any, Dict, List


def format_start() -> str:
    return (
        "😄 ሰላም! እኔ ጀበርቲ AI ነኝ፣ የሀምዛ ልጅ!\n\n"
        "ስለፈለግከው ነገር በአማርኛ፣ በእንግሊዝኛ ወይም በላቲን ፊደል አውራኝ — ስለ ትምህርት ቤታችን፣ ስለ ተማሪዎች፣ ስለ መምህራን፣ ስለ ሀዋሳ ጉዞም ሆነ ዝም ብሎ ወሬ!\n\n"
        "ትእዛዞችን ለማየት /help ንካ።"
    )


def format_help(is_admin: bool = False) -> str:
    text = (
        "📌 JEBERTI AI — የሚገኙ ትእዛዞች:\n"
        "• /about — ስለ ፕሮጀክቱ\n"
        "• /rules — የፕሮጀክቱና የግሩፑ ደንቦች\n"
        "• /trip — የሃዋሳ ጉዞ መረጃ\n"
        "• /payment — የመዋጮ ደንብና ወቅታዊ የክፍያ ማጠቃለያ (ወይም /payment <ስም>)\n"
        "• /student <ስም> — የተማሪ መረጃ መፈለግ\n"
        "• /teacher <ስም/ትምህርት> — የመምህራን መረጃ መፈለግ\n"
        "• /organizers — የፕሮጀክቱ አስተባባሪዎች\n"
        "• /report — ችግር ወይም ቅሬታ እንዴት ማቅረብ እንደሚቻል\n"
        "• /ask <ጥያቄ> — AI ረዳቱን በቀጥታ መጠየቅ\n\n"
        "🎮 ጨዋታዎችና ተግዳሮቶች:\n"
        "• /riddle — እንቆቅልሽ (ከፍንጭ ጋር)\n"
        "• /bizmath — ፈጣን የቢዝነስ ትርፍ ሂሳብ\n"
        "• /emoji — Emoji & Word Scramble ጨዋታ\n"
        "• /english_battle — የ60 ሰከንድ English Speaking Battle\n"
        "• /wyr — የቱን ትመርጣለህ? (Would You Rather)\n"
        "• /pitch — Mock Millionaire / Business Pitch\n"
        "• /joke — አዲስ የኢትዮጵያ ት/ቤት ቀልድ\n"
        "• /story | /bluff | /chain | /pop_emoji | /debate | /roast | /fortune | /spin\n"
        "• /leaderboard — የዚህ ሳምንት የጨዋታ መሪ ሰሌዳ\n"
        "• /cancel_game — ጨዋታ ማቆም\n\n"
        "በግሩፑ ውስጥ እኔን በመጥቀስ (@aljebertiamirbot)፣ ለመልእክቴ መልስ (Reply) በመስጠት፣ ወይም በቀጥታ በመጠየቅ መጠቀም ትችላላችሁ።"
    )
    if is_admin:
        text += (
            "\n\n🔐 የአስተዳዳሪ ትእዛዞች:\n"
            "• /admin — ሙሉ የአስተዳዳሪ ዳሽቦርድ (Inline UI)\n"
            "• /status — የቦቱና የGoogle Sheets ሁኔታ\n"
            "• /refresh — Google Sheets መረጃን አሁን ማመሳሰል\n"
            "• /users — ቦቱን /start ያደረጉ ተጠቃሚዎች (Paginated)\n"
            "• /user_stats — የተጠቃሚዎች ዝርዝር ስታቲስቲክስ\n"
            "• /search_user <ስም|username|ID> — ተጠቃሚ መፈለግ\n"
            "• /new_broadcast <መልእክት> — ሙሉ AI Broadcast Wizard (Approve → Dest → 🚀 Send)\n"
            "• /broadcast_history | /failed_deliveries [job_id] | /resume_broadcast <job_id>\n"
            "• /groups | /register_group <chat_id> <title>\n"
            "• /verify_student <ROS-xxx> <ስም> — የተማሪ ስም ማረጋገጥ\n"
            "• /link_student <tg_id> <ROS|STU> | /unlink_student <tg_id>\n"
            "• /pay_lookup <ስም> — የተማሪ ክፍያ (DM ብቻ)\n"
            "• /mode admin|user — Admin Mode ↔ User Mode መቀየር\n"
            "• /send_group <መልእክት> — ማስታወቂያ (Confirm/Edit/Regenerate/Cancel)\n"
            "• /broadcast_users <መልእክት> — ለሁሉም /start ላሉ ተጠቃሚዎች (Resumable)\n"
            "• /pending — ያልተመለሱ ጥያቄዎችና ግጭቶች\n"
            "• /reindex — የፍለጋ መረጃ ጠቋሚን እንደገና መገንባት\n"
            "• /pause_announce | /resume_announce — ራስ-ሰር የክፍያ ማስታወቂያ ማቆም/ማስቀጠል\n"
            "• /retry_failed — ያልተላኩ ማስታወቂያዎችን እንደገና መሞከር\n"
            "• /approve <FACT-ID> — ግጭት/ሀሳብን ማጽደቅ\n"
            "• /quiet on|off — Smart Quiet Mode (በግሩፕ ሳይጠራ ዝም እንዲል)\n"
            "• /toggle_bot on|off — የቦቱን ምላሽ ማብራት/ማጥፋት"
        )
    return text


def format_status(report: Dict[str, Any]) -> str:
    disc = report.get("sheets_discrepancies") or "የለም"
    err = report.get("sheets_last_error") or "የለም"
    return (
        "📊 የቦት እና የሲስተም ሁኔታ\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"• ቦት ምላሽ: {'✅ በርቷል' if report.get('bot_enabled') else '⏸ ቆሟል'}\n"
        f"• ራስ-ሰር የክፍያ ማስታወቂያ: {'⏸ ቆሟል' if report.get('announcements_paused') else '✅ ንቁ'}\n"
        f"• ዕለታዊ ሰላምታ: {'✅ ንቁ' if report.get('greetings_enabled', True) else '⏸ ቆሟል'}\n"
        f"• AI ሞዴል: {report.get('gemini_model')} (ሁኔታ: {report.get('gemini_status', 'untested')})\n"
        f"• Sheets ግንኙነት: {report.get('sheets_auth_mode')}\n"
        f"• መጨረሻ Sync: {report.get('sheets_last_sync')}\n"
        f"• Sheets ስህተት: {err}\n"
        f"• የተመሳሰሉ ተማሪዎች: {report.get('students_synced')}\n"
        f"• የተመሳሰሉ ክፍያዎች: {report.get('payments_synced')}\n"
        f"• የተላኩ ማስታወቂያዎች: {report.get('notifications_sent')} | ያልተሳኩ: {report.get('notifications_failed')} | የተስተካከሉ(FLAG): {report.get('notifications_flagged')}\n"
        f"• Webhook Events: {report.get('webhook_events_total', 0)} (ያልተሳኩ: {report.get('webhook_events_failed', 0)})\n"
        f"• እውቀት (Facts): {report.get('facts_total')} (የተረጋገጡ: {report.get('facts_confirmed')}, ግጭት: {report.get('facts_disputed')})\n"
        f"• የገቡ መልእክቶች: {report.get('messages_total')}\n"
        f"• ክፍት ጥያቄዎች: {report.get('pending_questions')}\n"
        f"• የሂሳብ ማስጠንቀቂያ: {disc}"
    )


def format_payment_summary(students: List[Dict[str, Any]], last_sync: str, discrepancies: str) -> str:
    base = (
        "💰 የመዋጮ እና የክፍያ ደንብ\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "• የአንድ ተማሪ ግብ: 3,500 ETB\n"
        "• መደበኛ ሳምንታዊ መዋጮ: 100 ETB (ከሰኞ እስከ እሮብ)\n"
        "• የዘገየ ክፍያ ቅጣት: ሀሙስ እና ከዚያ በኋላ +30 ETB (ጠቅላላ 130 ETB)\n"
        "• ገንዘብ ያዥ: አብዱልሃፊዝ\n"
        "• የክፍያ መንገዶች: ቴሌብር እና ካሽ\n"
    )
    if not students:
        return base + "\n⚠️ ወቅታዊ የGoogle Sheets ሂሳብ ለጊዜው አልተገኘም።"

    total_paid = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students)
    total_rem = sum(float(s.get("remaining_amount", 0.0) or 0.0) for s in students)
    telebirr = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students if "ቴሌብር" in str(s.get("payment_method", "")))
    cash = sum(float(s.get("paid_amount", 0.0) or 0.0) for s in students if "ካሽ" in str(s.get("payment_method", "")))
    full_count = sum(1 for s in students if float(s.get("remaining_amount", 1)) <= 0)

    summary = (
        f"\n📊 ወቅታዊ የሰንጠረዥ ማጠቃለያ (Sync: {last_sync or 'n/a'}):\n"
        f"• ተማሪዎች: {len(students)} (ሙሉ የከፈሉ: {full_count})\n"
        f"• የተሰበሰበ: {total_paid:,.0f} ETB (ቴሌብር: {telebirr:,.0f} | ካሽ: {cash:,.0f})\n"
        f"• ቀሪ የሚሰበሰብ: {total_rem:,.0f} ETB"
    )
    if discrepancies:
        summary += "\n\n⚠️ ማሳሰቢያ: በሰንጠረዡ ታቦች መካከል የሂሳብ ልዩነት ስላለ ለሙሉ ማረጋገጫ አስተዳደሩን ያነጋግሩ።"
    return base + summary
