from __future__ import annotations

from typing import Dict, List

from bot_core.database.db import Database

# Initial structured knowledge preloaded from:
# 1. Project specification
# 2. Uploaded Telegram group HTML export (Oct 13 – Dec 19, 2026)
# 3. Uploaded Google Sheets workbook (1ZkHyATVOShWuoLXkwKyAmrib1-Q6AoIn1e2890IUwC0)
#
# Priority scale: 1 = highest (owner/official), 5 = historical/unconfirmed
INITIAL_FACTS: List[Dict] = [
    {
        "fact_id": "FACT-001",
        "subject": "Project Identity & Purpose",
        "info": (
            "የአልጀብርቲ 8ኛ ክፍል የስንብት ፕሮጀክት (Aljeberti Grade 8 Farewell Project) በሃላባ ቁሊቶ፣ "
            "ኢትዮጵያ የሚገኙ የአልጀብርቲ ትምህርት ቤት የ8ኛ ክፍል ተማሪዎች ከ8ኛ ክፍል ከመለያየታቸው በፊት "
            "የማይረሳ የስንብት ፕሮግራምና የሃዋሳ ጉዞ ለማዘጋጀት፣ ተሳትፎንና መዋጮን በግልጽነት ለማስተዳደር፣ "
            "ትዝታዎችን በፎቶና በጋራ እንቅስቃሴዎች ለማስቀመጥ የተቋቋመ ፕሮጀክት ነው። ግሩፕ: @aljeberti8"
        ),
        "source_type": "owner_spec",
        "source_ref": "master_spec + telegram_export",
        "source_date": "2026-10-13",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "project about purpose aljeberti farewell ፕሮጀክት አላማ ስንብት ሃላባ ቁሊቶ",
    },
    {
        "fact_id": "FACT-002",
        "subject": "Trip Destination (Hawassa)",
        "info": (
            "የጉዞው መዳረሻ ሃዋሳ (Hawassa, Ethiopia) ነው። በኦክቶበር 28–29 በተደረገው ውይይት "
            "4 ድምጽ ሃዋሳ፣ 1 ድምጽ አዲስ አበባ አግኝተዋል።"
        ),
        "source_type": "group_decision",
        "source_ref": "telegram_msg#453,#456,#457,#460,#499",
        "source_date": "2026-10-29",
        "provider": "Group Vote",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 2,
        "tags": "destination hawassa trip ሃዋሳ ጉዞ የት መዳረሻ where",
    },
    {
        "fact_id": "FACT-003",
        "subject": "Trip Timing & Exact Date",
        "info": (
            "ጉዞው ከሚኒስትሪ (8ኛ ክፍል ብሔራዊ ፈተና) በኋላ (ከሚኒስትሪ ቡሀላ) እንዲሆን ብዙሃን ድምጽ ሰጥተዋል፣ "
            "ቀኑም ቅዳሜ ቢሆን የሚል ሀሳብ ተደግፏል። ነገር ግን ትክክለኛው የመነሻ ቀን፣ የመመለሻ ቀን እና "
            "የጉዞ መርሃ ግብር እስካሁን በይፋ አልተረጋገጠም።"
        ),
        "source_type": "group_discussion",
        "source_ref": "telegram_msg#469-#475,#500,#512,#517,#519",
        "source_date": "2026-10-29",
        "provider": "Group Discussion",
        "approval_status": "needs_confirmation",
        "status": "UNCONFIRMED",
        "priority": 2,
        "tags": "date schedule ministry saturday ቀን መቼ when ሚኒስትሪ ቅዳሜ",
    },
    {
        "fact_id": "FACT-004",
        "subject": "Transport, Food & Activities",
        "info": (
            "ቀደም ባለው ውይይት መሠረት፡ መጓጓዣ በመደበኛ የሕዝብ ትራንስፖርት በጋራ ወጪ (ግምት 600–700 ብር ለአንድ መንገድ፣ "
            "1,200–1,400 ብር ደርሶ መልስ ተወያይቶበታል)፤ ምግብና መጠጥ ውሃ ተማሪዎች እራሳቸው እንዲያዘጋጁ ተወስኗል/ተወያይቷል። "
            "እንቅስቃሴዎች ግጥም፣ የቡድን ጨዋታና ፎቶግራፍ ሊያካትቱ ይችላሉ። የትራንስፖርት ዋጋና ትክክለኛ መርሃ ግብር እንደ ጊዜው ሊቀየር ይችላል።"
        ),
        "source_type": "group_discussion",
        "source_ref": "master_spec + telegram_msg#484,#626,#630,#632",
        "source_date": "2026-10-29",
        "provider": "Group Discussion",
        "approval_status": "historical",
        "status": "HISTORICAL",
        "priority": 3,
        "tags": "transport bus car food water activities ትራንስፖርት መኪና ምግብ ውሃ ግጥም ፎቶ",
    },
    {
        "fact_id": "FACT-005",
        "subject": "T-shirt Project",
        "info": (
            "ለስንብት ፕሮጀክቱ ቲሸርት ዲዛይንና ህትመት ታቅዷል። ቀደም ብሎ የነበረው ግምታዊ ዋጋ 700 ብር በአንድ ቲሸርት ሲሆን "
            "የታሰቡ ቀለሞች ሰማያዊ፣ ቡናማ እና ጥቁር ናቸው። የመጨረሻው ዋጋ፣ ቀለም፣ ብዛት እና የህትመት ቀን እስካሁን አልተረጋገጡም። "
            "የቲሸርት ዲዛይን ሞካፕ በግሩፑ ውስጥ ተጋርቷል።"
        ),
        "source_type": "group_discussion",
        "source_ref": "master_spec + telegram_msg#56,#57,#512,#584,#607,#610",
        "source_date": "2026-10-29",
        "provider": "Group Discussion",
        "approval_status": "needs_confirmation",
        "status": "UNCONFIRMED",
        "priority": 3,
        "tags": "tshirt shirt color price ቲሸርት ቀለም ዋጋ 700 ዲዛይን",
    },
    {
        "fact_id": "FACT-006",
        "subject": "Target Contribution & Payment Schedule",
        "info": (
            "በፕሮጀክቱ ባለቤት የተረጋገጠው የመዋጮ ደንብ፡ የአንድ ተማሪ ጠቅላላ ግብ 3,500 ETB ነው። "
            "መደበኛው ሳምንታዊ መዋጮ ከሰኞ እስከ እሮብ ሲከፈል 100 ETB ነው። "
            "ሀሙስ እና ከዚያ በኋላ የሚከፈል ክፍያ +30 ETB ቅጣት (ጠቅላላ 130 ETB) አለበት።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-20",
        "source_date": "2026-12-20",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "contribution payment weekly 100 130 30 3500 monday wednesday thursday መዋጮ ክፍያ ሳምንታዊ ብር ቅጣት",
    },
    {
        "fact_id": "FACT-007",
        "subject": "Old Payment Alternatives (Superseded)",
        "info": (
            "ቀደም ብለው የቀረቡ አማራጭ የክፍያ እቅዶች፡ በቀን 15 ብር፣ በሳምንት 100/105 ብር፣ በየ15 ቀኑ 200/220 ብር፣ "
            "በወር 400/440 ብር፣ ወይም በአንድ ጊዜ 3,500 ብር። እነዚህ ታሪካዊ አማራጮች ናቸው፤ "
            "ዋናው የተለመደው አሰራር ሳምንታዊ 100 ብር መዋጮ ነው።"
        ),
        "source_type": "group_history",
        "source_ref": "telegram_msg#645,#755",
        "source_date": "2026-10-30",
        "provider": "Hamza (Admin)",
        "approval_status": "superseded",
        "status": "HISTORICAL",
        "priority": 4,
        "tags": "old payment plan 15 105 220 440 400 200 monthly daily",
    },
    {
        "fact_id": "FACT-008",
        "subject": "Payment Deadline & Late Fee Rule (+30 ETB)",
        "info": (
            "በፕሮጀክቱ ባለቤት የተረጋገጠ ደንብ፡ ሳምንታዊው 100 ETB መዋጮ ከሰኞ እስከ እሮብ መከፈል አለበት። "
            "ሀሙስ እና ከዚያ በኋላ ለሚከፍል ማንኛውም ተማሪ +30 ETB የዘገየ ክፍያ ቅጣት (ጠቅላላ 130 ETB) ይጨመራል።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-20 + telegram_msg#969",
        "source_date": "2026-12-20",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "deadline penalty late fee 30 130 260 monday wednesday thursday ቅጣት ሰኞ እሮብ ሀሙስ ገደብ",
    },
    {
        "fact_id": "FACT-009",
        "subject": "Payment Channels (Telebirr & Cash)",
        "info": (
            "የክፍያ መንገዶች፡ ቴሌብር (Telebirr) እና በተፈቀደላቸው አስተዳዳሪዎች የሚሰበሰብ ጥሬ ገንዘብ (ካሽ) ናቸው። "
            "የግል የአካውንት ቁጥር፣ የግብይት መለያ (TXN ID) እና ደረሰኝ በግሩፕ ውስጥ በግልጽ አይጋራም።"
        ),
        "source_type": "owner_spec",
        "source_ref": "master_spec + google_sheet",
        "source_date": "2026-10-15",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "telebirr cash channel method ቴሌብር ካሽ መንገድ",
    },
    {
        "fact_id": "FACT-010",
        "subject": "Planning Budget (15 Students Estimate)",
        "info": (
            "ቀደም ባለው እቅድ በ15 ተማሪዎች የተሰላ ግምታዊ በጀት (52,500 ETB)፦ "
            "ቲሸርት 10,500 ETB፣ ትራንስፖርት 21,000 ETB፣ ምግብ 10,500 ETB፣ "
            "ሌሎች እንቅስቃሴዎች 4,500 ETB፣ የአደጋ ጊዜ መጠባበቂያ 6,000 ETB። "
            "ይህ ታሪካዊ ግምት ነው፤ 15 ቋሚ የተሳታፊ ገደብ አይደለም።"
        ),
        "source_type": "owner_spec",
        "source_ref": "master_spec + google_sheet:ዋና ማጠቃለያ!E6",
        "source_date": "2026-10-30",
        "provider": "Project Owner",
        "approval_status": "historical",
        "status": "HISTORICAL",
        "priority": 3,
        "tags": "budget 52500 estimate 15 students በጀት ግምት",
    },
    {
        "fact_id": "FACT-011",
        "subject": "Withdrawal & Unexpected Financial Loss Policy",
        "info": (
            "በኖቬምበር 4 2026 (msg#757) በተለጠፈው ማሳሰቢያ መሠረት፡ "
            "1) ከፕሮግራሙ የሚወጣ ተሳታፊ ቀደም ሲል ያዋጣው ገንዘብ ተመላሽ አይደረግለትም። "
            "2) ባልተጠበቀ አጋጣሚ የተሰበሰበው ገንዘብ ቢጠፋ አዘጋጆች ለማዳን ይጥራሉ፤ ሙሉ በሙሉ ካልተመለሰ "
            "25% ብቻ ተመላሽ እንደሚደረግ ተገልጿል (የ25% ስሌት መሠረትና ሕጋዊ ትርጉም ግልጽ አይደለም — በአስተዳዳሪ ማረጋገጫ ያስፈልጋል)። "
            "3) የማይስማማ ተሳታፊ መውጣት ወይም የገንዘብ ያዥነት ሚና ወስዶ መከታተል ይችላል።"
        ),
        "source_type": "admin_announcement",
        "source_ref": "telegram_msg#757",
        "source_date": "2026-11-04",
        "provider": "Hamza (Admin)",
        "approval_status": "needs_clarification",
        "status": "DISPUTED",
        "priority": 2,
        "tags": "withdrawal refund 25% loss policy rules ደንብ ህግ ተመላሽ መውጣት",
    },
    {
        "fact_id": "FACT-012",
        "subject": "Organizers & Responsibilities",
        "info": (
            "የፕሮጀክቱ ኃላፊነቶች፦ "
            "• ገንዘብ ያዥ (Cash/Finance Officer): አብዱልሃፊዝ (አብዱልሀፊዝ አብዱልመጂድ — በፕሮጀክቱ ባለቤት ተረጋግጧል) "
            "• የጉዞ አስተባባሪ: ምንተስኖት (ID: 8648942393 — ታሪካዊ) "
            "• የምዝገባ ኃላፊ: አብዱልመጂድ (ID: 7840421836 — ታሪካዊ፤ በኖቬምበር 4 msg#774 አዲስ መዝጋቢ ተፈልጎ ነበር) "
            "• የመጓጓዣ ኃላፊ: አብዱሰላም ኑረዲን (ID: 8820123744 — ታሪካዊ) "
            "• የቲሸርት አስተባባሪ: አብዱልሃፊዝ እና አብዱሰላም (በውይይት ሃምዛም ተጠቅሷል) "
            "• የፕሮጀክት ባለቤት: የTelegram numeric ID እስካሁን አልተሰጠም (ሲሰጥ በOWNER_USER_ID ይታከላል)።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-20 + telegram_polls",
        "source_date": "2026-12-20",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "organizers admin leader coordinator registration transport cashier treasurer አስተባባሪ ሀላፊ መሪ ገንዘብ ያዥ አብዱልሃፊዝ ምንተስኖት አብዱልመጂድ አብዱሰላም ሃምዛ",
    },
    {
        "fact_id": "FACT-013",
        "subject": "Authoritative Dashboard Summary (15 Students)",
        "info": (
            "በፕሮጀክቱ ባለቤት የተረጋገጠው የ'ዋና ማጠቃለያ' ዳሽቦርድ (ትክክለኛው ዋና ምንጭ)፦ "
            "• የተመዘገቡና የሚከፍሉ ተማሪዎች: 15 ተማሪዎች "
            "• የታቀደ ጠቅላላ በጀት: 52,500.00 ETB (በአንድ ተማሪ 3,500 ETB) "
            "• የተሰበሰበ ጠቅላላ መጠን: 11,800.00 ETB (22.5% | 118 ሳምንታት) "
            "• ቀሪ የሚሰበሰብ ክፍያ: 40,700.00 ETB "
            "• በዘዴ: ቴሌብር 4,800.00 ETB | ካሽ 7,000.00 ETB "
            "• ሙሉ በሙሉ የከፈሉ: አብዱልሀፊዝ አብዱልመጂድ (3,500 ETB / 35 ሳምንት)። "
            "ማሳሰቢያ፡ ወቅታዊ ቁጥሮች ሁልጊዜ ከLive Google Sheets ('ዋና ማጠቃለያ') ይነበባሉ።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-20 + google_sheet:ዋና ማጠቃለያ",
        "source_date": "2026-12-20",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "dashboard summary 15 11800 40700 52500 students total collected remaining sheet ዋና ማጠቃለያ ድምር",
    },
    {
        "fact_id": "FACT-014",
        "subject": "Girls Participation Decision",
        "info": (
            "በፕሮጀክቱ ባለቤት የተረጋገጠ ውሳኔ፡ የሃዋሳ ጉዞ ለወንዶች ብቻ ነው፤ ሴት ተማሪዎች በዚህ ጉዞ አይሳተፉም። "
            "ምክንያቱም በሃይማኖታዊ (ሸሪዓ) መመሪያ እና በጉዞው ወቅት ሊያጋጥሙ ከሚችሉ የስነ-ሥርዓት ስጋቶች የተነሳ ነው።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-20 + telegram_msg#996-#1018",
        "source_date": "2026-12-20",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "girls women participation boys only hawassa trip sharia ሴቶች ተሳትፎ ወንዶች ብቻ",
    },
    {
        "fact_id": "FACT-015",
        "subject": "Group Participation Rule",
        "info": (
            "በኖቬምበር 1 (msg#687, pinned) በተላለፈው የግሩፕ ህግ መሠረት፡ በግሩፑ የሚለቀቁ የፕሮጀክት "
            "ሀሳቦችንና ውሳኔዎችን አይቶ ዝም ማለት አይፈቀድም፤ ተሳታፊዎች አስተያየታቸውን መስጠት አለባቸው።"
        ),
        "source_type": "admin_announcement",
        "source_ref": "telegram_msg#687(pinned)",
        "source_date": "2026-11-01",
        "provider": "Hamza (Admin)",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 2,
        "tags": "group rules participation pinned silence ህግ ደንብ አስተያየት",
    },
]


def seed_initial_knowledge(db: Database) -> int:
    count = 0
    for f in INITIAL_FACTS:
        db.upsert_fact(**f, changed_by="seed", reason="Initial verified preload")
        count += 1
    return count
