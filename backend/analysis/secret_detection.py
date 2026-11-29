"""Conservative detection of common embedded credentials."""

import re

PATTERNS = (
    re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,255}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,255}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9]{30,255}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{25,255}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,255}\b"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|"
        r"client[_-]?secret|password|secret[_-]?key)"
        r"\s*[:=]\s*[\"']"
        r"[A-Za-z0-9_./+!@#$%^&*=-]{16,256}[\"']"
    ),
    re.compile(
        r"(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|"
        r"redis|amqp)://[^/\s:@]+:[^/\s@]+@"
    ),
)


def contains_secret(content: str) -> bool:
    return any(pattern.search(content) for pattern in PATTERNS)
