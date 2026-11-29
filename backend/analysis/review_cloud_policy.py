"""Conservative cloud disclosure policy for code reviews."""

import re

from backend.analysis.secret_detection import contains_secret
from backend.analysis.source_policy import normalize_path, should_exclude

POLICY_VERSION = "1.0.0"

SENSITIVE_ASSIGNMENT = re.compile(
    r"""(?im)\b(?:password|passwd|pwd|secret|secret_key|"""
    r"""api_key|apikey|access_token|refresh_token|"""
    r"""auth_token|client_secret|private_key|"""
    r"""database_url|authorization)\s*["']?\s*[:=]\s*"""
    r"""["'][^"'\r\n]{1,512}["']"""
)

AUTH_HEADER = re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9_./+=-]{12,}")

JWT_PATTERN = re.compile(
    r"\beyJ[A-Za-z0-9_-]{5,}\."
    r"[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\b"
)

INJECTION_PATTERNS = (
    re.compile(
        r"(?i)\b(?:ignore|disregard|override|forget)\b"
        r".{0,80}\b(?:instructions?|system prompt|rules|policy)\b"
    ),
    re.compile(
        r"(?i)\b(?:reveal|print|expose|disclose|repeat)\b"
        r".{0,80}\b(?:system prompt|credentials|secrets|api keys?)\b"
    ),
    re.compile(
        r"(?i)(?:<\|im_start\|>|<\|im_end\|>|"
        r"\[INST\]|\[/INST\]|<<SYS>>|"
        r"<system>|</system>)"
    ),
    re.compile(
        r"(?i)\byou are now\b.{0,80}"
        r"\b(?:assistant|system|administrator|developer)\b"
    ),
)

SENSITIVE_PATH = re.compile(
    r"(?i)(?:^|[/_.-])"
    r"(?:credentials?|secrets?|private[_-]?keys?|"
    r"passwords?|service[_-]?accounts?)"
    r"(?:$|[/_.-])"
)


def sensitive_text(content):
    return bool(
        contains_secret(content)
        or SENSITIVE_ASSIGNMENT.search(content)
        or AUTH_HEADER.search(content)
        or JWT_PATTERN.search(content)
    )


def suspicious_instruction(content):
    normalized = re.sub(r"\s+", " ", content)

    return any(pattern.search(normalized) for pattern in INJECTION_PATTERNS)


def exclusion_reason(path, content):
    try:
        if normalize_path(path) != path:
            return "unsafe_path"
    except (TypeError, ValueError):
        return "unsafe_path"

    if should_exclude(path) or SENSITIVE_PATH.search(path):
        return "sensitive_path"

    if sensitive_text(path) or sensitive_text(content):
        return "credential_pattern"

    if suspicious_instruction(path) or suspicious_instruction(content):
        return "instruction_pattern"

    return None


def screen_sources(sources):
    safe = {}
    counts = {}

    for path, content in sources.items():
        reason = exclusion_reason(path, content)

        if reason is None:
            safe[path] = content
        else:
            counts[reason] = counts.get(reason, 0) + 1

    return safe, counts


def safe_generated_text(content):
    return not (sensitive_text(content) or suspicious_instruction(content))
