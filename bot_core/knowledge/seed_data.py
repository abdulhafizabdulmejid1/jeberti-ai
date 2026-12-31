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
            "ጉዞው ከሚኒስትሪ (8ኛ ክፍል ብሔራዊ ፈተና) ቀን ከ1–2 ቀን በኋላ እንዲሆን ተወስኗል "
            "(~5–6 ወር አካባቢ፤ ትክክለኛው የመነሻ ቀን የፈተናው መርሃ ግብር ሲወጣ ይረጋገጣል)።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-31 + telegram_msg#469-#475",
        "source_date": "2026-12-31",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "date schedule ministry saturday ቀን መቼ when ሚኒስትሪ ቅዳሜ 1-2",
    },
    {
        "fact_id": "FACT-004",
        "subject": "Transport, Food & Activities",
        "info": (
            "የተረጋገጠ የሀዋሳ ጉዞ እቅድ (በፕሮጀክቱ ባለቤት 2026-12-31)፦ ባስ/ሚኒባስ + ሀዋሳ ሐይቅ + ምሳ + ፎቶ + መዋኘት "
            "(ሹፌሩና መኪናው ገና አልተያዙም፤ የመጓጓዣ ኃላፊ: አብዱሰላም ኑረዲን)።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-31",
        "source_date": "2026-12-31",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "transport bus minibus car food lunch lake swimming photo activities ትራንስፖርት ባስ ሚኒባስ መኪና ሹፌር ምሳ ሐይቅ መዋኘት ፎቶ",
    },
    {
        "fact_id": "FACT-005",
        "subject": "T-shirt Project",
        "info": (
            "በፕሮጀክቱ ባለቤት የተረጋገጠ (2026-12-31)፦ የቲሸርት ዋጋ 700 ETB ነው፤ ቀለሙ በግሩፑ በተላከው "
            "የዲዛይን ምስል መሠረት ነው። የቲሸርት አስተባባሪ: አብዱልሀፊዝ አብዱልመጂድ።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-31",
        "source_date": "2026-12-31",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "tshirt shirt color price ቲሸርት ቀለም ዋጋ 700 ዲዛይን",
    },
    {
        "fact_id": "FACT-006",
        "subject": "Target Contribution & Payment Schedule",
        "info": (
            "በፕሮጀክቱ ባለቤት የተረጋገጠው የመዋጮ ደንብ፡ የአንድ ተማሪ ጠቅላላ ግብ 3,500 ETB ነው። "
            "መደበኛው ሳምንታዊ መዋጮ 100 ETB ብቻ ነው (በሳምንቱ ውስጥ በማንኛውም ቀን መክፈል ይቻላል)። "
            "ቀደም ብሎ የነበረው የ+30 ETB የዘገየ ክፍያ ቅጣት ተነስቷል (ምንም ቅጣት የለም)።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-31",
        "source_date": "2026-12-31",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "contribution payment weekly 100 3500 no penalty removed መዋጮ ክፍያ ሳምንታዊ ብር ቅጣት ተነስቷል",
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
        "subject": "Payment Deadline & Late Fee Rule (30 ETB Penalty Removed)",
        "info": (
            "በፕሮጀክቱ ባለቤት የተረጋገጠ አዲስ ደንብ (2026-12-31)፡ ቀደም ብሎ የነበረው የ30 ETB ሳምንታዊ የዘገየ ክፍያ ቅጣት "
            "ሙሉ በሙሉ ተነስቷል። መደበኛው ሳምንታዊ መዋጮ 100 ETB ብቻ ነው (ምንም ተጨማሪ ቅጣት የለም)።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-31",
        "source_date": "2026-12-31",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 1,
        "tags": "deadline penalty removed no late fee 100 monday wednesday thursday ቅጣት ተነስቷል የለም ገደብ",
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
            "በፕሮጀክቱ ባለቤት የተረጋገጠ (2026-12-31)፡ "
            "1) ከፕሮግራሙ የሚወጣ ተሳታፊ ቀደም ሲል ያዋጣው ገንዘብ ተመላሽ አይደረግለትም። "
            "2) ባልተጠበቀ አጋጣሚ የተሰበሰበው ገንዘብ ቢጠፋ አዘጋጆች ለማዳን ይጥራሉ፤ ሙሉ በሙሉ ካልተመለሰ "
            "25% ብቻ ተመላሽ ይደረጋል።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-31 + telegram_msg#757",
        "source_date": "2026-12-31",
        "provider": "Project Owner",
        "approval_status": "approved",
        "status": "CONFIRMED",
        "priority": 2,
        "tags": "withdrawal refund 25% loss policy rules ደንብ ህግ ተመላሽ መውጣት",
    },
    {
        "fact_id": "FACT-012",
        "subject": "Organizers & Responsibilities",
        "info": (
            "የፕሮጀክቱ ኃላፊነቶች (በፕሮጀክቱ ባለቤት የተረጋገጠ 2026-12-31)፦ "
            "• ገንዘብ ያዥ (Treasurer)፣ የምዝገባ ኃላፊ (Registration) እና የቲሸርት አስተባባሪ (T-shirt): አብዱልሀፊዝ አብዱልመጂድ "
            "• የመጓጓዣ ኃላፊ (Transport): አብዱሰላም ኑረዲን "
            "• የጉዞ አስተባባሪ (Trip Coordinator): ምንተስኖት።"
        ),
        "source_type": "owner_instruction",
        "source_ref": "project_owner_confirmation_2026-12-31",
        "source_date": "2026-12-31",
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
