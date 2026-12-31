"""
JEBERTI AI — Free Amharic Neural Voice Synthesis (edge-tts)

Uses Microsoft Edge's free neural Amharic male voice: `am-ET-AmehaNeural`
(no API key, no paid subscription).
- If `ffmpeg` is available on the host, converts MP3 -> OGG/Opus so Telegram
  displays the native round voice-note bubble with waveform (`send_voice`).
- If `ffmpeg` is unavailable, returns MP3 bytes directly for `send_audio`.
- Always degrades gracefully to `None` on network/library issues so the bot
  falls back cleanly to text replies without crashing.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import shutil
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

MALE_AMHARIC_VOICE = "am-ET-AmehaNeural"
DEFAULT_VOICE = os.getenv("EDGE_TTS_VOICE", MALE_AMHARIC_VOICE).strip() or MALE_AMHARIC_VOICE

_URL_RE = re.compile(r"https?://\S+")
_MARKDOWN_RE = re.compile(r"[*_`~#>]+")
_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u200d\ufe0f\u20e3]+"
)
_HTML_RE = re.compile(r"</?[a-zA-Z][^>]{0,40}>")
_MAX_TTS_CHARS = 600


def prepare_speech_text(text: str) -> str:
    """Clean Telegram formatting/emojis/URLs so Amharic speech sounds natural."""
    out = text or ""
    out = _HTML_RE.sub(" ", out)
    out = _URL_RE.sub(" ", out)
    out = _EMOJI_RE.sub(" ", out)
    out = _MARKDOWN_RE.sub("", out)
    out = re.sub(r"\s+", " ", out).strip()
    if len(out) > _MAX_TTS_CHARS:
        cut = out[:_MAX_TTS_CHARS]
        # Prefer ending cleanly on sentence boundary
        for sep in ("።", "!", "?", "."):
            idx = cut.rfind(sep)
            if idx >= _MAX_TTS_CHARS // 2:
                cut = cut[: idx + 1]
                break
        out = cut.strip()
    return out


async def _mp3_to_ogg_opus(mp3_bytes: bytes) -> Optional[bytes]:
    """Convert MP3 bytes to OGG/Opus via ffmpeg if installed (for native Telegram voice bubble)."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin or not mp3_bytes:
        return None
    try:
        proc = await asyncio.create_subprocess_exec(
            ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-c:a",
            "libopus",
            "-b:a",
            "32k",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-application",
            "voip",
            "-f",
            "ogg",
            "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(input=mp3_bytes), timeout=20.0)
        if proc.returncode == 0 and stdout:
            return stdout
        logger.debug("ffmpeg opus conversion failed (rc=%s): %s", proc.returncode, (stderr or b"")[:200])
        return None
    except Exception as exc:
        logger.debug("ffmpeg opus conversion skipped: %s", exc)
        return None


async def synthesize_amharic_voice(
    text: str,
    voice: str = DEFAULT_VOICE,
    timeout_seconds: float = 25.0,
) -> Optional[Tuple[bytes, str, bool]]:
    """
    Synthesize Amharic speech via free `edge-tts`.

    Returns:
      (audio_bytes, ext, is_ogg_voice) on success, e.g.
        - (ogg_bytes, "ogg", True)  -> send with `msg.reply_voice`
        - (mp3_bytes, "mp3", False) -> send with `msg.reply_audio`
      or `None` if synthesis fails (caller falls back to text reply).
    """
    clean = prepare_speech_text(text)
    if not clean:
        return None

    try:
        import edge_tts  # Lazy import so bot still runs if package isn't installed yet
    except ImportError:
        logger.warning("edge-tts is not installed; falling back to text reply.")
        return None

    async def _run() -> bytes:
        comm = edge_tts.Communicate(clean, voice=voice)
        buf = io.BytesIO()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                buf.write(chunk["data"])
        return buf.getvalue()

    try:
        mp3_bytes = await asyncio.wait_for(_run(), timeout=timeout_seconds)
    except Exception as exc:
        logger.warning("edge-tts synthesis failed (voice=%s): %s", voice, exc)
        return None

    if not mp3_bytes:
        logger.warning("edge-tts returned empty audio (voice=%s).", voice)
        return None

    ogg_bytes = await _mp3_to_ogg_opus(mp3_bytes)
    if ogg_bytes:
        return (ogg_bytes, "ogg", True)
    return (mp3_bytes, "mp3", False)
