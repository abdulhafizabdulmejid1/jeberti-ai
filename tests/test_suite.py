"""Comprehensive automated test suite for Aljeberti Grade 8 AI Secretary."""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot_core.admin.service import AdminService
from bot_core.ai.engine import ConversationEngine
from bot_core.ai.language import detect_language
from bot_core.ai.personality import classify_tone, needs_human_escalation
from bot_core.ai.provider import LLMProvider
from bot_core.config.settings import Settings
from bot_core.database.db import Database
from bot_core.knowledge.exporter import ingest_export_file
from bot_core.knowledge.retriever import KnowledgeRetriever
from bot_core.knowledge.seed_data import seed_initial_knowledge
from bot_core.security.privacy import is_private_info_request, mask_secrets, redact_pii, verify_webhook_secret
from bot_core.sheets.announcer import PaymentAnnouncer, format_payment_announcement
from bot_core.sheets.client import GoogleSheetsClient
from bot_core.sheets.parser import parse_workbook_tabs


class FakeLLM(LLMProvider):
    def __init__(self, reply: str = "Mocked grounded response", fail: bool = False) -> None:
        self.reply = reply
        self.fail = fail
        self.last_prompt = ""

    def is_configured(self) -> bool:
        return True

    async def generate(self, system_prompt: str, user_prompt: str, history=None) -> str:
        self.last_prompt = user_prompt
        if self.fail:
            raise RuntimeError("Simulated Gemini API failure")
        return self.reply


def _sample_workbook() -> dict:
    return {
        "ዋና ማጠቃለያ": [
            ["", "", "", "", "", "", "", "", "", "", ""],
            ["", "ተ.ቁ", "የተማሪው ሙሉ ስም", "የክፍያ መንገድ", "የክፍያ ሳምንት", "የታቀደ ድምር (ETB)", "የተከፈለ መጠን (ETB)", "የተከፈሉ ሳምንታት", "የክፍያ ምጣኔ (%)", "የክፍያ ሁኔታ", "ማስታወሻ"],
            ["", "1", "አብዱሰላም ሀምዳላ*", "ካሽ", "ሳምንት 6", "2,900.00 ETB*", "600.00 ETB*", "6*", "17.1%*", "በከፊል የተከፈለ*", ""],
            ["", "2", "አብዱልሀፊዝ አብዱልመጂድ", "ቴሌብር", "ሳምንት 35", "0.00 ETB*", "3,500.00 ETB*", "35*", "100.0%*", "ሙሉ በሙሉ የተከፈለ*", ""],
            ["", "ድምር", "2 ተማሪዎች*", "", "", "2,900.00 ETB*", "4,100.00 ETB*", "41*", "58.6%*", "", ""],
        ],
        "የተማሪዎች መዝገብ": [
            ["ተ.ቁ", "የተማሪው ሙሉ ስም", "የተከፈለ መጠን (ETB)", "ቀሪ ሂሳብ (ETB)", "የተከፈሉ ሳምንታት"],
            ["1", "አብዱሰላም ሀምዳላ", "600.00 ETB", "2,900.00 ETB", "6"],
            ["ድምር", "", "600.00 ETB", "2,900.00 ETB", "6"],
        ],
        "የክፍያ መዝገብ": [
            ["የክፍያ መለያ", "የተማሪ መለያ", "የተማሪው ሙሉ ስም", "ቀን", "የክፍያ ሳምንት", "የክፍያ መንገድ", "መጠን (ETB)", "የግብይት ቁጥር / ማጣቀሻ", "የተቀባይ ስም", "የማረጋገጫ ሁኔታ", "የማረጋገጫ ቀን", "ያረጋገጠው አካል", "የገቢ ሂሳብ", "ማስታወሻ"],
            ["PAY-001", "STU-001", "አብዱሰላም ሀምዳላ*", "2026-10-15", "ሳምንት 1", "ቴሌብር", "100.00 ETB", "TXN981273", "ሃምዛ", "ተረጋግጧል", "2026-10-15", "ፋይናንስ ኮሚቴ", "ዋና ቴሌብር", ""],
            ["PAY-002", "STU-001", "አብዱሰላም ሀምዳላ*", "2026-10-22", "ሳምንት 2", "ካሽ", "100.00 ETB", "CSH-0099", "ሃምዛ", "በመጠባበቅ ላይ", "", "", "ካሽ", "Pending"],
        ],
        "ሪፖርቶች": [
            ["ሳምንት", "ብዛት", "ቴሌብር", "ካሽ", "ድምር", "%", "ደረጃ", "ብዛት", "ድምር", "ቀሪ"],
            ["ሳምንት 1", "1", "100", "0", "100", "1%", "ተጠናቋል", "0", "0", "#NAME?"],
        ],
    }


class AljebertiTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.db = Database(self.db_path)
        self.settings = Settings(
            telegram_bot_token="123456789:TEST_TOKEN_NOT_REAL_123456789012345",
            gemini_api_key="test-key",
            admin_user_ids={8648942393},
            owner_user_id=999999,
            webhook_secret="super-secret-123",
            db_path=self.db_path,
        )
        seed_initial_knowledge(self.db)
        self.retriever = KnowledgeRetriever(self.db)
        self.announcer = PaymentAnnouncer(self.db)
        self.sheets = GoogleSheetsClient(self.settings)
        self.admin = AdminService(self.settings, self.db, self.sheets, self.announcer)

    def tearDown(self) -> None:
        self.db.close()
        self.tmp.cleanup()

    def test_01_language_detection(self) -> None:
        self.assertEqual(detect_language("ጉዞው መቼ ነው?"), "amharic")
        self.assertEqual(detect_language("Where are we going for the trip?"), "english")
        self.assertEqual(detect_language("selam guzo meche new?"), "translit")
        self.assertEqual(detect_language("ሃዋሳ trip registration"), "mixed")

    def test_02_humor_and_serious_boundaries(self) -> None:
        self.assertEqual(classify_tone("ጉዞው መቼ ነው?"), "normal")
        self.assertEqual(classify_tone("ሃዋሳ ሳልሄድ ፎቶ አሳየኝ 😂"), "joke")
        self.assertEqual(classify_tone("ገንዘባችን የት ገባ? 😂"), "serious_complaint")
        self.assertEqual(classify_tone("አሁንስ 100 ነው ወይስ 200?"), "serious_financial")
        self.assertEqual(classify_tone("ሰላም"), "greeting")
        esc, reason = needs_human_escalation("ገንዘባችን የት ገባ?")
        self.assertTrue(esc)
        self.assertEqual(reason, "financial_dispute")

    def test_03_privacy_and_secret_redaction(self) -> None:
        self.assertTrue(is_private_info_request("Give me Abduselam's phone number"))
        self.assertTrue(is_private_info_request("የግብይት ቁጥር እና ደረሰኝ አሳየኝ"))
        redacted = redact_pii("Paid via TXN981273 from 0912345678")
        self.assertNotIn("TXN981273", redacted)
        self.assertNotIn("0912345678", redacted)
        fake_tok = "1234567890:" + "FAKE_TEST_TOKEN_DO_NOT_USE_1234567890"
        masked = mask_secrets(f"token={fake_tok}")
        self.assertNotIn("AAELrs0YKdeAP6NsvoiZOsjpyJFXTquX1n4", masked)
        self.assertTrue(verify_webhook_secret("super-secret-123", "super-secret-123"))
        self.assertFalse(verify_webhook_secret("wrong", "super-secret-123"))

    def test_04_knowledge_retrieval_and_conflicts(self) -> None:
        ret = self.retriever.retrieve("መዋጮ 100 130 ሀሙስ ቅጣት", intent="PAYMENT_INFORMATION")
        statuses = {f["fact_id"]: f["status"] for f in ret["facts"]}
        self.assertIn("FACT-006", statuses)
        self.assertEqual(statuses["FACT-006"], "CONFIRMED")
        # Owner-confirmed cashier & girls participation
        self.assertEqual(self.db.get_fact("FACT-012")["status"], "CONFIRMED")
        self.assertIn("አብዱልሃፊዝ", self.db.get_fact("FACT-012")["info"])
        self.assertEqual(self.db.get_fact("FACT-014")["status"], "CONFIRMED")
        # Disputed policy can still be approved with history preserved
        self.assertEqual(self.db.get_fact("FACT-011")["status"], "DISPUTED")
        self.assertTrue(self.admin.approve_fact("FACT-011", admin_id=999999, new_info="Confirmed withdrawal policy."))
        self.assertEqual(self.db.get_fact("FACT-011")["status"], "CONFIRMED")

    def test_05_sheets_parser_and_discrepancy_detection(self) -> None:
        parsed = parse_workbook_tabs(_sample_workbook())
        self.assertEqual(parsed["summary"]["student_count"], 2)
        self.assertEqual(parsed["summary"]["total_collected"], 4100.0)
        self.assertEqual(len(parsed["payments"]), 2)
        # Private TXN ref must NOT be in parsed payments
        self.assertNotIn("TXN981273", json.dumps(parsed["payments"], ensure_ascii=False))
        # Discrepancies must be caught (summary vs register, summary vs payments, formula error)
        self.assertGreaterEqual(len(parsed["discrepancies"]), 3)

    def test_06_payment_verification_dedup_edit_flag_and_restart(self) -> None:
        parsed = parse_workbook_tabs(_sample_workbook())
        students = parsed["summary"]["students"]
        verified_p, pending_p = parsed["payments"][0], parsed["payments"][1]
        sent_messages = []

        async def fake_send(text: str) -> Optional[int]:
            sent_messages.append(text)
            return len(sent_messages)

        # Pending payment MUST NOT be announced
        r_pend = asyncio.run(self.announcer.process_payment(pending_p, students, send_fn=fake_send))
        self.assertEqual(r_pend["action"], "rejected")
        self.assertEqual(len(sent_messages), 0)

        # Verified payment MUST be announced once
        r_ok = asyncio.run(self.announcer.process_payment(verified_p, students, send_fn=fake_send))
        self.assertEqual(r_ok["action"], "announced")
        self.assertEqual(len(sent_messages), 1)
        self.assertIn("አብዱሰላም ሀምዳላ", sent_messages[0])
        self.assertIn("100 ብር", sent_messages[0])

        # Duplicate replay -> skipped
        r_dup = asyncio.run(self.announcer.process_payment(verified_p, students, send_fn=fake_send))
        self.assertEqual(r_dup["action"], "duplicate_skipped")
        self.assertEqual(len(sent_messages), 1)

        # Simulate restart with fresh DB instance pointing to same SQLite file
        db2 = Database(self.db_path)
        ann2 = PaymentAnnouncer(db2)
        r_restart = asyncio.run(ann2.process_payment(verified_p, students, send_fn=fake_send))
        self.assertEqual(r_restart["action"], "duplicate_skipped")
        self.assertEqual(len(sent_messages), 1)

        # Edit after announcement -> flagged instead of re-announced
        edited = dict(verified_p)
        edited["amount"] = 200.0
        edited["record_hash"] = "changed-hash-value"
        r_edit = asyncio.run(ann2.process_payment(edited, students, send_fn=fake_send))
        self.assertEqual(r_edit["action"], "flagged_edit")
        self.assertEqual(len(sent_messages), 1)
        db2.close()

    def test_07_admin_rbac(self) -> None:
        self.assertTrue(self.admin.is_authorized(8648942393))
        self.assertTrue(self.admin.is_authorized(999999))  # owner
        self.assertFalse(self.admin.is_authorized(111111))  # random user
        self.assertFalse(self.admin.is_authorized(None))

    def test_08_engine_live_sheets_and_llm_failure_fallback(self) -> None:
        parsed = parse_workbook_tabs(_sample_workbook())
        self.db.replace_students_snapshot(parsed["summary"]["students"])
        self.db.set_state("sheets_last_sync", "2026-12-20T12:00:00+00:00")

        fake_llm = FakeLLM(reply="4,100 ETB has been collected.")
        engine = ConversationEngine(self.settings, self.db, fake_llm, self.retriever)
        res = asyncio.run(engine.answer("How much money has been collected?", user_id=42))
        self.assertIn("LIVE GOOGLE SHEETS SNAPSHOT", fake_llm.last_prompt)
        self.assertIn("4,100.00 ETB", fake_llm.last_prompt)
        self.assertEqual(res["tone"], "serious_financial")

        # Gemini API failure -> graceful grounded fallback
        failing_engine = ConversationEngine(self.settings, self.db, FakeLLM(fail=True), self.retriever)
        res_fail = asyncio.run(failing_engine.answer("ስንት ብር ተሰብስቧል?", user_id=42))
        self.assertTrue(res_fail["used_fallback"])
        self.assertIn("4,100", res_fail["reply"])

        # Privacy request -> refused without calling LLM
        res_priv = asyncio.run(engine.answer("Give me the phone number of Abduselam", user_id=42))
        self.assertEqual(res_priv["tone"], "serious_privacy")
        self.assertTrue(res_priv["escalated"])

    def test_09_json_and_html_export_importer(self) -> None:
        # JSON export test
        sample_json = Path(self.tmp.name) / "result.json"
        sample_json.write_text(
            json.dumps(
                {
                    "name": "Aljeberti Grade 8",
                    "messages": [
                        {"id": 1, "type": "message", "from": "Hamza", "date": "2026-10-28T20:23:00", "text": "እኔ ሀዋሳ"},
                        {"id": 2, "type": "message", "from": "Mox", "date": "2026-10-28T20:24:00", "text": "እኔም"},
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        rep = ingest_export_file(self.db, sample_json)
        self.assertEqual(rep["imported"], 2)
        self.assertEqual(rep["participant_count"], 2)
        # Re-import detects duplicates
        rep2 = ingest_export_file(self.db, sample_json)
        self.assertEqual(rep2["duplicates"], 2)

    def test_10_announcement_template(self) -> None:
        msg = format_payment_announcement("ቢኒያም አረታ", 500, "ሳምንት 5")
        self.assertIn("ቢኒያም አረታ", msg)
        self.assertIn("500 ብር", msg)
        self.assertIn("ሳምንት 5", msg)
        self.assertIn("ተረጋግጧል", msg)

    def test_11_regression_10_real_messages(self) -> None:
        """Exact 10 regression cases verifying intent, retrieval isolation, and replies."""
        parsed = parse_workbook_tabs(_sample_workbook())
        self.db.replace_students_snapshot(parsed["summary"]["students"])
        self.db.set_state("sheets_last_sync", "2026-12-20T12:00:00+00:00")

        # Use failing LLM to prove even fallback mode NEVER leaks unrelated facts!
        engine = ConversationEngine(self.settings, self.db, FakeLLM(fail=True), self.retriever)

        cases = [
            ("ሰላም", "GREETING", False, None),
            ("እንዴት ነህ?", "CASUAL_CONVERSATION", False, None),
            ("እንዴት ነው 😂", "JOKE", False, None),
            ("😂", "JOKE", False, None),
            ("እኔምኮ ወንድ እንኝ", "CASUAL_CONVERSATION", False, None),
            ("የሃዋሳ ጉዞ መቼ ነው?", "TRIP_INFORMATION", True, "FACT-003"),
            ("የዚህ ሳምንት ክፍያ ስንት ነው?", "PAYMENT_INFORMATION", True, "FACT-006"),
            ("ስንት ተማሪዎች ተመዝግበዋል?", "STUDENT_REGISTRATION", True, None),
            ("ማን ነው አስተባባሪው?", "ORGANIZER_INFORMATION", True, "FACT-012"),
            ("ይህ መረጃ እርግጠኛ ነው?", "PROJECT_DECISION", True, None),
        ]

        for text, expected_intent, allow_facts, must_contain_fact in cases:
            res = asyncio.run(engine.answer(text, user_id=101))
            self.assertEqual(res["intent"], expected_intent, f"Failed intent for: {text}")
            if not allow_facts:
                self.assertEqual(res["retrieved_facts"], [], f"Leaked facts for casual/joke: {text} -> {res['retrieved_facts']}")
                self.assertNotIn("ሴት", res["reply"], f"Leaked girls decision for: {text}")
                self.assertNotIn("3,500", res["reply"], f"Leaked contribution rule for: {text}")
                self.assertNotIn("100 ETB", res["reply"], f"Leaked contribution rule for: {text}")
            else:
                if must_contain_fact:
                    self.assertIn(must_contain_fact, res["retrieved_facts"], f"Missing {must_contain_fact} for: {text}")
            print(f"[REG] '{text}' -> intent={res['intent']} | facts={res['retrieved_facts']} | reply={res['reply'][:70]}")

        # Unknown unrelated messages (Amharic & English) -> transparent fallback when LLM fails, NO random fact leak
        res_unk_am = asyncio.run(engine.answer("ቅብጥርጥር ጨዋታ", user_id=101))
        self.assertEqual(res_unk_am["intent"], "UNKNOWN")
        self.assertEqual(res_unk_am["retrieved_facts"], [])
        self.assertIn("ችግር", res_unk_am["reply"])

        res_unk_en = asyncio.run(engine.answer("xyzzy bloop", user_id=101))
        self.assertEqual(res_unk_en["intent"], "UNKNOWN")
        self.assertEqual(res_unk_en["retrieved_facts"], [])
        self.assertIn("hiccup", res_unk_en["reply"])

    def test_12_school_education_and_daily_greetings(self) -> None:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from bot_core.services.scheduler import DailyGreetingScheduler

        engine = ConversationEngine(self.settings, self.db, FakeLLM(fail=True), self.retriever)
        r_math = asyncio.run(engine.answer("ሂሳብ ጨረሳችሁ?", user_id=202))
        self.assertEqual(r_math["intent"], "SCHOOL_EDUCATION")
        self.assertEqual(r_math["retrieved_facts"], [])
        self.assertIn("ሂሳብ", r_math["reply"])

        r_exam = asyncio.run(engine.answer("ነገ ፈተና አለን።", user_id=202))
        self.assertEqual(r_exam["intent"], "SCHOOL_EDUCATION")
        self.assertIn("መጽሐፍ", r_exam["reply"])

        sent = []

        async def fake_send(text: str) -> int:
            sent.append(text)
            return len(sent)

        sched = DailyGreetingScheduler(self.settings, self.db, fake_send)
        eat = ZoneInfo("Africa/Addis_Ababa")
        night_dt = datetime(2026, 12, 20, 22, 2, tzinfo=eat)  # 4:00 Ethiopian night time
        self.assertEqual(asyncio.run(sched.check_and_send(now=night_dt)), "goodnight")
        # Replay / restart -> must NOT duplicate
        self.assertIsNone(asyncio.run(sched.check_and_send(now=night_dt)))
        self.assertEqual(len(sent), 1)
        self.assertIn("ደህና እደሩ", sent[0])

        # Next night sends a different variation
        next_night = datetime(2026, 12, 21, 22, 2, tzinfo=eat)
        self.assertEqual(asyncio.run(sched.check_and_send(now=next_night)), "goodnight")
        self.assertEqual(len(sent), 2)
        self.assertNotEqual(sent[0], sent[1])

        # Morning greeting
        morning_dt = datetime(2026, 12, 21, 7, 1, tzinfo=eat)
        self.assertEqual(asyncio.run(sched.check_and_send(now=morning_dt)), "goodmorning")
        self.assertIn("ደህና አደራችሁ", sent[2])

        # Disabled greetings send nothing
        sched.pause()
        self.assertIsNone(asyncio.run(sched.check_and_send(now=datetime(2026, 12, 22, 7, 1, tzinfo=eat))))

    def test_13_group_reply_mode_smart_and_mention(self) -> None:
        from types import SimpleNamespace
        from bot_core.bot.handlers import build_router

        # Build router with smart mode
        self.settings.group_reply_mode = "smart"
        self.settings.group_cooldown_seconds = 0.0
        self.settings.user_cooldown_seconds = 0.0
        engine = ConversationEngine(self.settings, self.db, FakeLLM(reply="አሪፍ መልስ!"), self.retriever)

        async def _dummy_sync():
            return {"ok": True}

        router = build_router(
            settings=self.settings,
            db=self.db,
            engine=engine,
            admin=self.admin,
            announcer=self.announcer,
            sync_sheets_fn=_dummy_sync,
            bot_user_id_holder={"id": 9273454666, "username": "aljebertiamirbot"},
        )
        # Find the handle_text handler (last registered message handler)
        handler = router.message.handlers[-1].callback

        def make_msg(msg_id: int, text: str, is_bot: bool = False, reply_to_bot: bool = False):
            replies = []
            async def _reply(t: str):
                replies.append(t)
            reply_to = None
            if reply_to_bot:
                reply_to = SimpleNamespace(from_user=SimpleNamespace(id=9273454666, username="aljebertiamirbot", is_bot=True))
            m = SimpleNamespace(
                chat=SimpleNamespace(id=-1003979971125, type="supergroup"),
                message_id=msg_id,
                message_thread_id=None,
                from_user=SimpleNamespace(id=12345, username="student", is_bot=is_bot),
                text=text,
                reply_to_message=reply_to,
                reply=_reply,
            )
            return m, replies

        # 1. Plain greeting in group (no @mention) -> replies in smart mode
        m1, r1 = make_msg(1, "ሰላም")
        asyncio.run(handler(m1))
        self.assertEqual(len(r1), 1)

        # 2. Plain joke in group (no @mention) -> replies in smart mode
        m2, r2 = make_msg(2, "😂")
        asyncio.run(handler(m2))
        self.assertEqual(len(r2), 1)

        # 3. Plain payment question in group (no @mention) -> replies in smart mode
        m3, r3 = make_msg(3, "የዚህ ሳምንት ክፍያ ስንት ነው?")
        asyncio.run(handler(m3))
        self.assertEqual(len(r3), 1)

        # 4. Calling bot by name in group -> replies even for unknown text
        m4, r4 = make_msg(4, "አሚር ማነው")
        asyncio.run(handler(m4))
        self.assertEqual(len(r4), 1)

        # 5. Message from another bot -> MUST be ignored
        m5, r5 = make_msg(5, "ሰላም", is_bot=True)
        asyncio.run(handler(m5))
        self.assertEqual(len(r5), 0)

        # 6. Plain noise with no question/intent -> skipped in smart mode
        m6, r6 = make_msg(6, "xyzzy bloop")
        asyncio.run(handler(m6))
        self.assertEqual(len(r6), 0)

        # 7. Reply to bot with arbitrary text -> replies
        m7, r7 = make_msg(7, "xyzzy bloop", reply_to_bot=True)
        asyncio.run(handler(m7))
        self.assertEqual(len(r7), 1)

    def test_14_emoji_aware_fallback_and_reply_context(self) -> None:
        # Crying emoji & shrug emoji MUST NOT get "your laugh is so big" replies when LLM fails
        fail_engine = ConversationEngine(self.settings, self.db, FakeLLM(fail=True), self.retriever)
        r_cry = asyncio.run(fail_engine.answer("😭", user_id=303))
        self.assertNotIn("ሳቅህ", r_cry["reply"])
        self.assertNotIn("አስቀለህ", r_cry["reply"])

        r_shrug = asyncio.run(fail_engine.answer("🤷‍♀️", user_id=303))
        self.assertNotIn("ሳቅህ", r_shrug["reply"])
        self.assertNotIn("አስቀለህ", r_shrug["reply"])

        # Live LLM receives replied_to_text & sender_name for JOKE/UNKNOWN/CASUAL
        fake = FakeLLM(reply="ከአብዱሰላም ነው ብሮ 😂")
        live_engine = ConversationEngine(self.settings, self.db, fake, self.retriever)
        r_rep = asyncio.run(
            live_engine.answer(
                "ከማን ነው መልስ የፈለከው 😂",
                user_id=303,
                chat_id="-1003979971125",
                is_group=True,
                sender_name="Hamza",
                replied_to_text="የጀመአ አታወሩም ወይ",
            )
        )
        self.assertFalse(r_rep["used_fallback"])
        self.assertIn("REPLIED_TO_MESSAGE: የጀመአ አታወሩም ወይ", fake.last_prompt)
        self.assertIn("SENDER: Hamza", fake.last_prompt)
        self.assertEqual(r_rep["retrieved_facts"], [])

    def test_15_dashboard_diff_webhook_and_dedup(self) -> None:
        from aiohttp.test_utils import TestClient, TestServer
        from bot_core.web.server import create_web_app

        # 1. Dashboard diff detects +100 ETB increase, announces once, flags decrease
        prev_students = [
            {"student_id": "STU-001", "full_name": "አብዱሰላም ሀምዳላ", "paid_amount": 600.0, "paid_weeks": 6, "paid_week_label": "ሳምንት 6"},
        ]
        cur_students = [
            {"student_id": "STU-001", "full_name": "አብዱሰላም ሀምዳላ", "paid_amount": 700.0, "paid_weeks": 7, "paid_week_label": "ሳምንት 7"},
        ]
        sent = []
        async def fake_send(t: str) -> int:
            sent.append(t)
            return len(sent)

        r1 = asyncio.run(self.announcer.process_summary_diff(prev_students, cur_students, send_fn=fake_send))
        self.assertEqual(r1[0]["action"], "announced")
        self.assertEqual(len(sent), 1)
        self.assertIn("100 ብር", sent[0])
        self.assertIn("700 ብር", sent[0])

        # Replay identical diff -> MUST NOT duplicate
        r2 = asyncio.run(self.announcer.process_summary_diff(prev_students, cur_students, send_fn=fake_send))
        self.assertEqual(r2[0]["action"], "duplicate_skipped")
        self.assertEqual(len(sent), 1)

        # Decrease -> flagged, NOT announced
        dec_students = [
            {"student_id": "STU-001", "full_name": "አብዱሰላም ሀምዳላ", "paid_amount": 500.0, "paid_weeks": 5, "paid_week_label": "ሳምንት 5"},
        ]
        r3 = asyncio.run(self.announcer.process_summary_diff(cur_students, dec_students, send_fn=fake_send))
        self.assertEqual(r3[0]["action"], "flagged_decrease")
        self.assertEqual(len(sent), 1)

        # 2. Persistent update_id dedup
        self.assertTrue(self.db.mark_update_processed(10001, "-1003979971125"))
        self.assertFalse(self.db.mark_update_processed(10001, "-1003979971125"))

        # 3. Real aiohttp /health and /webhook/payment auth test
        async def _dummy_sync():
            return {"ok": True, "students": 15, "announced": 0}

        async def _run_http():
            app = create_web_app(self.settings, self.db, self.announcer, fake_send, _dummy_sync)
            async with TestClient(TestServer(app)) as cli:
                h = await cli.get("/health")
                self.assertEqual(h.status, 200)
                bad = await cli.post("/webhook/payment", json={"event": "summary_updated"}, headers={"X-Webhook-Secret": "wrong"})
                self.assertEqual(bad.status, 401)
                good = await cli.post(
                    "/webhook/payment",
                    json={"event": "summary_updated", "event_id": "evt-test-1", "tab": "ዋና ማጠቃለያ", "verify_delay_seconds": 0},
                    headers={"X-Webhook-Secret": "super-secret-123"},
                )
                self.assertEqual(good.status, 200)
                body = await good.json()
                self.assertTrue(body["ok"])

        asyncio.run(_run_http())
        self.assertGreaterEqual(len(self.db.list_webhook_events(limit=10)), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
