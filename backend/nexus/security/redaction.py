"""Hides what looks like a credential before it is stored, logged or sent to a model."""

import re
from typing import Any

_TOKENS = re.compile(
    r"\b(?:gh[pousr]_|github_pat_|sk-|sk_live_|sk_test_|pk_live_|rk_live_|xox[abprs]-|glpat-|npm_|pypi-|hf_|"
    r"AIza|ya29\.|AKIA|ASIA)[-_A-Za-z0-9.]{10,}"
)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}")
_PAIR = re.compile(
    r"""(?ix)\b([\w-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|
    mot[ _]de[ _]passe))\b(["']?\s*(?:=|:|\bis\b|\best\b)\s*["']?)([^\s"',;]+)"""
)
_LOGIN = re.compile(r"\b([a-z][a-z0-9+.-]*://[^\s:/@]+:)([^\s@/]+)(@)", re.IGNORECASE)
_HEADER = re.compile(r"(?i)\b(authorization\s*:\s*(?:bearer|basic)\s+)(\S+)")
_BLOCK = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL)
HIDDEN = "[hidden]"


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [redact(item) for item in value]
    if not isinstance(value, str):
        return value
    value = _BLOCK.sub(HIDDEN, value)
    value = _HEADER.sub(rf"\1{HIDDEN}", value)
    value = _LOGIN.sub(rf"\1{HIDDEN}\3", value)
    value = _JWT.sub(HIDDEN, value)
    value = _TOKENS.sub(HIDDEN, value)
    return _PAIR.sub(rf"\1\2{HIDDEN}", value)


def holds_secret(text: str) -> bool:
    return bool(redact(text) != text)
