"""Bounded source selection for broad engineering questions."""

import re
from pathlib import PurePosixPath

CODE_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".cpp",
    ".c",
    ".cs",
    ".php",
    ".rb",
}

EXCLUDED_PARTS = {
    ".github",
    ".git",
    "tests",
    "test",
    "docs",
    "examples",
    "node_modules",
    "vendor",
    "dist",
    "build",
    "__pycache__",
    ".venv",
    "venv",
    "migrations",
}

BROAD_QUESTIONS = {
    "explain the repository architecture": "architecture",
    (
        "explain the repository architecture and the responsibilities "
        "of its main modules"
    ): "architecture",
    "what are the main modules and their responsibilities": "architecture",
    "explain the codebase architecture": "architecture",
    "give me an overview of the repository": "architecture",
    "describe the repository structure": "architecture",
    "inspect potential security issues": "security",
    "suggest performance improvements": "implementation_guidance",
    "help me debug potential issues": "debugging",
}


def overview_intent(question):
    normalized = " ".join(question.lower().strip().split())
    normalized = normalized.rstrip("?.!")
    return BROAD_QUESTIONS.get(normalized)


def eligible_path(path):
    parts = PurePosixPath(path.lower()).parts
    name = PurePosixPath(path.lower()).name

    return (
        PurePosixPath(path.lower()).suffix in CODE_EXTENSIONS
        and not EXCLUDED_PARTS.intersection(parts)
        and not name.startswith("test_")
        and not name.endswith(("_test.py", ".test.js", ".test.ts"))
    )


def source_score(path, content, intent):
    parts = PurePosixPath(path.lower()).parts
    name = parts[-1]
    score = 0

    if "src" in parts:
        score += 5

    if name in {"__init__.py", "main.py", "app.py", "index.ts", "index.js"}:
        score += 4

    patterns = {
        "architecture": r"\b(class|import|from|export|interface|package)\b",
        "security": (
            r"\b(auth|password|token|secret|hmac|verify|"
            r"signature|permission|encrypt)\b"
        ),
        "implementation_guidance": (
            r"\b(for|while|cache|query|execute|"
            r"sort|join|async|await)\b"
        ),
        "debugging": r"\b(raise|except|catch|throw|error|assert)\b",
    }

    score += min(
        20,
        len(
            re.findall(
                patterns.get(intent, patterns["architecture"]),
                content,
                re.I,
            )
        ),
    )

    return score


def select_overview_sources(rows, intent, limit=5):
    ranked = []

    for path, content in rows:
        if not eligible_path(path) or not content.strip():
            continue

        ranked.append(
            (
                source_score(path, content, intent),
                path,
                content,
            )
        )

    ranked.sort(key=lambda item: (-item[0], item[1]))

    selected = []
    seen = set()

    for _, path, content in ranked:
        if path in seen:
            continue

        lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")

        excerpt = "\n".join(lines[:30])[:1200].rstrip()

        if not excerpt:
            continue

        selected.append(
            {
                "path": path,
                "start_line": 1,
                "end_line": excerpt.count("\n") + 1,
                "excerpt": excerpt,
                "symbol": None,
            }
        )

        seen.add(path)

        if len(selected) >= limit:
            break

    return selected
