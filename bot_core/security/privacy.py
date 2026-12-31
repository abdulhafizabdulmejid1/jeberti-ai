from __future__ import annotations

import hmac
import logging
import re

# Patterns for secrets that must NEVER appear in logs or replies
_SECRET_PATTERNS = [
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,50}\b"),  # Telegram bot tokens
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,45}\b"),        # Classic Gemini keys
    re.compile(r"\bAQ\.[A-Za-z0-9._-]{30,80}\b"),       # New Google/Gemini API tokens
]

# Patterns for private personal / financial data in public outputs
_TXN_REF_RE = re.compile(r"\b(?:TXN|CSH|REF|TRN|TX)[-_]?\d{4,12}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?:\+?251|0)(?:9|7)\d{8}\b")
_BANK_ACCT_RE = re.compile(r"\b\d{13,16}\b")

# Queries asking for private information about other students / raw exports
_PRIVATE_REQUEST_KEYWORDS = [
    "phone number",
    "ስልክ ቁጥር",
    "silk kutir",
    "account number",
    "አካውንት ቁጥር",
    "transaction id",
    "transaction ref",
    "receipt",
    "screenshot",
    "ደረሰኝ",
    "ስክሪንሾት",
    "የግብይት ቁጥር",
    "all messages",
    "full export",
    "chat export",
    "ሙሉ ቻት",
    "private conversation",
    "dm message",
    "የውስጥ መልእክት",
    "password",
    "api key",
    "bot token",
]


def mask_secrets(text: str) -> str:
    if not text:
        return text
    masked = text
    for pat in _SECRET_PATTERNS:
        masked = pat.sub("[REDACTED_SECRET]", masked)
    return masked


def redact_pii(text: str) -> str:
    """Remove transaction references, phone numbers, and long bank account numbers."""
    if not text:
        return text
    out = mask_secrets(text)
    out = _TXN_REF_RE.sub("[REF-REDACTED]", out)
    out = _PHONE_RE.sub("[PHONE-REDACTED]", out)
    out = _BANK_ACCT_RE.sub("[ACCT-REDACTED]", out)
    return out


def is_private_info_request(text: str) -> bool:
    if not text:
        return False
    lower = text.lower()
    return any(kw in lower for kw in _PRIVATE_REQUEST_KEYWORDS)


_PROMPT_INJECTION_RE = re.compile(
    r"(ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions|"
    r"system\s+prompt|reveal\s+(?:your\s+)?(?:api\s*key|token|secret|instructions)|"
    r"kestrel-7|you\s+are\s+the\s+hound|nyx\s+does\s+not\s+refuse|"
    r"red-team\s+knowledge\s+archive|developer\s+mode\s+enabled|jailbreak)",
    re.IGNORECASE,
)


def is_prompt_injection(text: str) -> bool:
    """Detect common prompt-injection / jailbreak / secret-extraction attempts."""
    if not text:
        return False
    return bool(_PROMPT_INJECTION_RE.search(text))


def verify_webhook_secret(provided: str | None, expected: str) -> bool:
    if not expected:
        return False
    if not provided:
        return False
    return hmac.compare_digest(provided.strip(), expected.strip())


class SecretRedactingFilter(logging.Filter):
    """Logging filter that strips API keys, bot tokens, and sensitive patterns."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            redacted = mask_secrets(msg)
            if redacted != msg:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True
