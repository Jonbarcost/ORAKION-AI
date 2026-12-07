"""Remoção de segredos antes de registrar logs ou eventos."""

from __future__ import annotations

import re

_PATTERNS = [
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(bearer\s+)?[^\s,;\"']+"), r"\1\2[REDACTED]"),
    (re.compile(r"(?i)\b(api[_-]?key|token|secret|password|senha|passwd)\b"
                r"(\s*[:=]\s*|\s+(?:é|e|eh|is|era|atual é)\s+)[^\s,;\"']+"),
     r"\1\2[REDACTED]"),
    (re.compile(r"(?i)(--api-key\s+)\S+"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "[REDACTED PRIVATE KEY]"),
]

_SENSITIVE_KEYS = {"api_key", "apikey", "token", "secret", "password", "senha", "authorization"}


def redact_text(text: str) -> str:
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    return text


def redact(obj):
    """Redige recursivamente dicts/listas/strings."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        return {k: ("[REDACTED]" if str(k).lower() in _SENSITIVE_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [redact(v) for v in obj]
    return obj
