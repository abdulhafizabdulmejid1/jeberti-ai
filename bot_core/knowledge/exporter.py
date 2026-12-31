from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from bot_core.database.db import Database


def _flatten_json_text(text_field: Any) -> str:
    if isinstance(text_field, str):
        return text_field.strip()
    if isinstance(text_field, list):
        parts: List[str] = []
        for item in text_field:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text", "")))
        return "".join(parts).strip()
    return ""


def _parse_json_export(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    chat_name = str(data.get("name", "aljeberti8"))
    raw_messages = data.get("messages", [])
    rows: List[Dict[str, Any]] = []
    participants: Set[str] = set()
    missing_content = 0
    unsupported_types = 0
    errors = 0

    for msg in raw_messages:
        try:
            msg_id = int(msg.get("id", 0))
            mtype = msg.get("type", "message")
            is_service = mtype != "message"
            sender_name = str(msg.get("from") or msg.get("actor") or "")
            sender_id = str(msg.get("from_id") or msg.get("actor_id") or "")
            if sender_name:
                participants.add(sender_name)

            text = _flatten_json_text(msg.get("text", ""))
            poll_info = ""
            if isinstance(msg.get("poll"), dict):
                poll = msg["poll"]
                q = poll.get("question", "")
                answers = [
                    f"{a.get('text', '')} ({a.get('voters', 0)} votes)"
                    for a in poll.get("answers", [])
                ]
                poll_info = f"POLL: {q} | " + "; ".join(answers)

            media_info = ""
            if msg.get("file"):
                media_info = f"file:{msg.get('file')}"
            elif msg.get("photo"):
                media_info = f"photo:{msg.get('photo')}"
            elif msg.get("media_type"):
                media_info = str(msg.get("media_type"))

            reactions = ""
            if isinstance(msg.get("reactions"), list):
                reactions = ", ".join(
                    f"{r.get('emoji', '')}x{r.get('count', 1)}" for r in msg["reactions"]
                )

            if not is_service and not text and not poll_info and not media_info:
                missing_content += 1
            if mtype not in {"message", "service"}:
                unsupported_types += 1

            is_bot = any(
                b in sender_name.lower()
                for b in ("al-jeberti 8 farewell", "al-jeberti amirs", "bot")
            )
            rows.append(
                {
                    "msg_id": msg_id,
                    "chat_id": chat_name,
                    "sender_id": sender_id,
                    "sender_name": sender_name,
                    "username": "",
                    "date_iso": str(msg.get("date", "")),
                    "text": text,
                    "reply_to_msg_id": msg.get("reply_to_message_id"),
                    "forwarded_from": str(msg.get("forwarded_from", "")),
                    "media_info": media_info,
                    "poll_info": poll_info,
                    "reactions": reactions,
                    "is_bot": is_bot,
                    "is_service": is_service,
                }
            )
        except Exception:
            errors += 1

    meta = {
        "chat_name": chat_name,
        "format": "json",
        "total_found": len(raw_messages),
        "participants": sorted(participants),
        "missing_content": missing_content,
        "unsupported_types": unsupported_types,
        "errors": errors,
    }
    return rows, meta


def _parse_html_export(path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    from bs4 import BeautifulSoup  # lazy import so JSON/runtime works even without bs4

    html = path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(html, "html.parser")
    header_el = soup.select_one(".page_header .text")
    chat_name = header_el.get_text(" ", strip=True) if header_el else "aljeberti8"

    msg_divs = soup.select("div.history > div.message")
    rows: List[Dict[str, Any]] = []
    participants: Set[str] = set()
    missing_content = 0
    unsupported_types = 0
    errors = 0
    last_sender = ""

    for div in msg_divs:
        try:
            raw_id = div.get("id", "")
            m = re.search(r"(-?\d+)$", raw_id)
            if not m:
                unsupported_types += 1
                continue
            msg_id = int(m.group(1))
            classes = div.get("class", [])
            is_service = "service" in classes

            if is_service:
                body_el = div.select_one(".body.details")
                text = body_el.get_text(" ", strip=True) if body_el else ""
                rows.append(
                    {
                        "msg_id": msg_id,
                        "chat_id": chat_name,
                        "sender_id": "",
                        "sender_name": "",
                        "username": "",
                        "date_iso": "",
                        "text": text,
                        "reply_to_msg_id": None,
                        "forwarded_from": "",
                        "media_info": "",
                        "poll_info": "",
                        "reactions": "",
                        "is_bot": False,
                        "is_service": True,
                    }
                )
                continue

            from_el = div.select_one(".from_name")
            if from_el:
                sender_name = from_el.get_text(" ", strip=True)
                last_sender = sender_name
            else:
                sender_name = last_sender if "joined" in classes else ""

            if sender_name:
                participants.add(sender_name)

            date_el = div.select_one(".date.details")
            date_iso = date_el.get("title", "") if date_el else ""

            reply_to = None
            reply_el = div.select_one(".reply_to a")
            if reply_el and reply_el.get("onclick"):
                rm = re.search(r"GoToMessage\((\d+)\)", reply_el["onclick"])
                if rm:
                    reply_to = int(rm.group(1))

            fwd_el = div.select_one(".forwarded.body .from_name")
            forwarded_from = fwd_el.get_text(" ", strip=True) if fwd_el else ""

            text_el = div.select_one(".body > .text")
            if not text_el:
                text_el = div.select_one(".forwarded.body .text")
            text = text_el.get_text("\n", strip=True) if text_el else ""

            poll_info = ""
            poll_el = div.select_one(".media_poll")
            if poll_el:
                q_el = poll_el.select_one(".question")
                q = q_el.get_text(" ", strip=True) if q_el else ""
                ans = [a.get_text(" ", strip=True) for a in poll_el.select(".answer")]
                poll_info = f"POLL: {q} | " + "; ".join(ans)

            media_info = ""
            media_title = div.select_one(".media .title")
            if media_title and not poll_el:
                media_info = media_title.get_text(" ", strip=True)

            reactions = ", ".join(
                el.get_text(" ", strip=True) for el in div.select(".reactions .reaction .emoji")
            )

            if not text and not poll_info and not media_info:
                missing_content += 1

            is_bot = any(
                b in sender_name.lower()
                for b in ("al-jeberti 8 farewell", "al-jeberti amirs", "bot")
            )
            rows.append(
                {
                    "msg_id": msg_id,
                    "chat_id": chat_name,
                    "sender_id": "",
                    "sender_name": sender_name,
                    "username": "",
                    "date_iso": date_iso,
                    "text": text,
                    "reply_to_msg_id": reply_to,
                    "forwarded_from": forwarded_from,
                    "media_info": media_info,
                    "poll_info": poll_info,
                    "reactions": reactions,
                    "is_bot": is_bot,
                    "is_service": False,
                }
            )
        except Exception:
            errors += 1

    meta = {
        "chat_name": chat_name,
        "format": "html",
        "total_found": len(msg_divs),
        "participants": sorted(participants),
        "missing_content": missing_content,
        "unsupported_types": unsupported_types,
        "errors": errors,
    }
    return rows, meta


def parse_telegram_export(file_path: str | Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Export file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".json":
        return _parse_json_export(path)
    if suffix in {".html", ".htm"}:
        return _parse_html_export(path)
    raise ValueError(f"Unsupported export format: {suffix} (expected .json or .html)")


def ingest_export_file(db: Database, file_path: str | Path) -> Dict[str, Any]:
    path = Path(file_path)
    rows, meta = parse_telegram_export(path)
    bulk_stats = db.insert_messages_bulk(rows)
    fts_stats = db.rebuild_fts()

    dates = [r["date_iso"] for r in rows if r.get("date_iso")]
    report = {
        "source_file": path.name,
        "chat_name": meta["chat_name"],
        "format": meta["format"],
        "total_found": meta["total_found"],
        "imported": bulk_stats["inserted"],
        "duplicates": bulk_stats["duplicates"],
        "missing_content": meta["missing_content"],
        "unsupported_types": meta["unsupported_types"],
        "errors": meta["errors"],
        "participant_count": len(meta["participants"]),
        "participants": meta["participants"],
        "date_range": {
            "first": dates[0] if dates else "",
            "last": dates[-1] if dates else "",
        },
        "fts_indexed": fts_stats,
    }
    db.save_import_report(report)
    return report
