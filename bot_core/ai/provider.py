from __future__ import annotations

import asyncio
import base64
import logging
import time
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

import httpx

from bot_core.config.settings import Settings

logger = logging.getLogger(__name__)


class LLMProvider(ABC):
    """Provider abstraction so the AI model can be swapped without rewriting the bot."""

    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        raise NotImplementedError

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError


class GeminiProvider(LLMProvider):
    """Lightweight Gemini REST API provider with configurable fallback models."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, settings: Settings) -> None:
        self.api_key = settings.gemini_api_key
        self.primary_model = settings.gemini_model
        self.fallback_models = settings.gemini_fallback_models
        self.timeout = float(settings.gemini_timeout_seconds)
        self.last_model_used: str = ""
        self.last_error: str = ""
        self.last_latency_ms: int = 0
        self.last_status: str = "untested"

    def is_configured(self) -> bool:
        return bool(self.api_key and "YOUR_GEMINI" not in self.api_key)

    def _model_candidates(self) -> List[str]:
        seen = set()
        ordered: List[str] = []
        # Always include gemini-3.5-flash-lite as last-resort fallback so a stale .env
        # referencing retired 2.5/2.0/1.5 models never breaks the bot.
        for m in [self.primary_model, *self.fallback_models, "gemini-3.5-flash-lite"]:
            m = m.strip()
            if m and m not in seen:
                seen.add(m)
                ordered.append(m)
        return ordered

    def _build_contents(
        self,
        user_prompt: str,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> List[Dict]:
        contents: List[Dict] = []
        if history:
            for item in history[-8:]:
                role = "model" if item.get("role") == "assistant" else "user"
                txt = str(item.get("content", "")).strip()
                if not txt:
                    continue
                # Gemini requires alternating user/model turns; merge consecutive same-role entries.
                if contents and contents[-1]["role"] == role:
                    contents[-1]["parts"][0]["text"] += "\n" + txt
                else:
                    contents.append({"role": role, "parts": [{"text": txt}]})
        if contents and contents[-1]["role"] == "user":
            contents[-1]["parts"][0]["text"] += "\n\n" + user_prompt
        else:
            contents.append({"role": "user", "parts": [{"text": user_prompt}]})
        return contents

    async def _post_generate(self, payload: Dict) -> str:
        last_exc: Exception | None = None
        retryable_statuses = {429, 500, 502, 503, 504}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for model in self._model_candidates():
                url = f"{self.BASE_URL}/{model}:generateContent"
                for attempt in range(3):
                    t0 = time.monotonic()
                    try:
                        resp = await client.post(
                            url,
                            params={"key": self.api_key},
                            json=payload,
                        )
                        latency_ms = int((time.monotonic() - t0) * 1000)
                        if resp.status_code == 404:
                            logger.warning("Gemini model=%s status=404 latency_ms=%d err=model_not_found", model, latency_ms)
                            last_exc = RuntimeError(f"Model {model} returned 404")
                            break  # Try next fallback model
                        if resp.status_code in retryable_statuses and attempt < 2:
                            delay = 0.8 * (2 ** attempt)
                            logger.warning(
                                "Gemini model=%s status=%d latency_ms=%d err=transient_retry attempt=%d delay=%.1fs",
                                model, resp.status_code, latency_ms, attempt + 1, delay,
                            )
                            await asyncio.sleep(delay)
                            continue
                        if resp.status_code >= 400:
                            err_cat = "auth_error" if resp.status_code in {401, 403} else f"http_{resp.status_code}"
                            logger.warning("Gemini model=%s status=%d latency_ms=%d err=%s", model, resp.status_code, latency_ms, err_cat)
                            last_exc = RuntimeError(f"Gemini API error {resp.status_code} ({err_cat})")
                            break

                        data = resp.json()
                        candidates = data.get("candidates") or []
                        if not candidates:
                            block_reason = (data.get("promptFeedback") or {}).get("blockReason", "")
                            logger.warning("Gemini model=%s status=empty_candidates latency_ms=%d block=%s", model, latency_ms, block_reason)
                            last_exc = RuntimeError(f"Gemini empty candidates ({block_reason or 'none'})")
                            break
                        parts = (candidates[0].get("content") or {}).get("parts") or []
                        text = "".join(str(p.get("text", "")) for p in parts).strip()
                        if not text:
                            finish_reason = candidates[0].get("finishReason", "")
                            logger.warning("Gemini model=%s status=empty_text latency_ms=%d finish=%s", model, latency_ms, finish_reason)
                            last_exc = RuntimeError(f"Gemini empty text ({finish_reason or 'none'})")
                            break
                        self.last_model_used = model
                        self.last_error = ""
                        self.last_latency_ms = latency_ms
                        self.last_status = "ok"
                        logger.info("Gemini model=%s status=ok latency_ms=%d", model, latency_ms)
                        return text
                    except httpx.TimeoutException as exc:
                        latency_ms = int((time.monotonic() - t0) * 1000)
                        logger.warning("Gemini model=%s status=timeout latency_ms=%d attempt=%d", model, latency_ms, attempt + 1)
                        last_exc = exc
                        if attempt < 2:
                            await asyncio.sleep(0.8 * (2 ** attempt))
                            continue
                    except httpx.HTTPError as exc:
                        latency_ms = int((time.monotonic() - t0) * 1000)
                        logger.warning("Gemini model=%s status=network_error latency_ms=%d attempt=%d", model, latency_ms, attempt + 1)
                        last_exc = exc
                        if attempt < 2:
                            await asyncio.sleep(0.8 * (2 ** attempt))
                            continue

        self.last_error = str(last_exc) if last_exc else "All Gemini models failed"
        self.last_status = "error"
        raise RuntimeError(self.last_error)

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        history: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.55,
    ) -> str:
        if not self.is_configured():
            self.last_error = "GEMINI_API_KEY not configured"
            raise RuntimeError(self.last_error)

        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": self._build_contents(user_prompt, history),
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": 800,
            },
        }
        return await self._post_generate(payload)

    async def generate_multimodal(
        self,
        system_prompt: str,
        user_prompt: str,
        media_bytes: bytes,
        mime_type: str,
        history: Optional[List[Dict[str, str]]] = None,
        temperature: float = 0.65,
    ) -> str:
        """Send an image/sticker (`image/webp`, `image/jpeg`, `image/png`) or voice note (`audio/ogg`, `audio/mpeg`) to Gemini."""
        if not self.is_configured():
            self.last_error = "GEMINI_API_KEY not configured"
            raise RuntimeError(self.last_error)

        contents = self._build_contents(user_prompt, history)
        b64_data = base64.b64encode(media_bytes).decode("ascii")
        contents[-1]["parts"].append(
            {
                "inline_data": {
                    "mime_type": mime_type,
                    "data": b64_data,
                }
            }
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": 800,
            },
        }
        return await self._post_generate(payload)
