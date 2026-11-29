from __future__ import annotations

import ast
import hashlib
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath

CHUNKER_VERSION = "1.0.0"

MAX_FILE_BYTES = 512 * 1024
MAX_CHUNK_CHARS = 4000
MAX_CHUNK_LINES = 80
MAX_CHUNKS_PER_FILE = 200
MAX_AST_NODES = 100000

WINDOW_LINES = 40
OVERLAP_LINES = 8


@dataclass(frozen=True, slots=True)
class CodeChunk:
    chunk_id: str
    path: str
    language: str
    kind: str
    symbol: str
    start_line: int
    end_line: int
    content: str
    content_hash: str
    truncated: bool

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ChunkingResult:
    chunks: tuple[CodeChunk, ...]
    strategy: str
    truncated: bool
    source_lines: int
    version: str = CHUNKER_VERSION


LANGUAGES = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".kt": "kotlin",
    ".go": "go",
    ".rs": "rust",
    ".cpp": "cpp",
    ".c": "c",
    ".h": "c",
    ".cs": "csharp",
    ".php": "php",
    ".rb": "ruby",
    ".sql": "sql",
    ".html": "html",
    ".css": "css",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".md": "markdown",
    ".txt": "text",
    ".sh": "shell",
    ".ps1": "powershell",
}


def detect_language(path):
    return LANGUAGES.get(PurePosixPath(path).suffix.lower(), "text")


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def make_chunk(
    path,
    language,
    kind,
    symbol,
    lines,
    start,
    end,
):
    content = "\n".join(lines[start - 1 : end])

    if not content.strip():
        return None

    truncated = len(content) > MAX_CHUNK_CHARS

    if truncated:
        content = content[:MAX_CHUNK_CHARS]

        end = min(
            end,
            start + content.count("\n"),
        )

    content_hash = digest(content)

    chunk_id = digest(
        "\0".join(
            [
                CHUNKER_VERSION,
                path,
                kind,
                symbol,
                str(start),
                str(end),
                content_hash,
            ]
        )
    )

    return CodeChunk(
        chunk_id=chunk_id,
        path=path,
        language=language,
        kind=kind,
        symbol=symbol,
        start_line=start,
        end_line=end,
        content=content,
        content_hash=content_hash,
        truncated=truncated,
    )


def split_range(
    path,
    language,
    kind,
    symbol,
    lines,
    start,
    end,
):
    position = start

    while position <= end:
        last = position
        size = len(lines[position - 1])

        while last < end:
            if last - position + 1 >= WINDOW_LINES:
                break

            next_size = len(lines[last]) + 1

            if size + next_size > MAX_CHUNK_CHARS:
                break

            size += next_size
            last += 1

        chunk = make_chunk(
            path,
            language,
            kind,
            symbol,
            lines,
            position,
            last,
        )

        if chunk is not None:
            yield chunk

        if last >= end:
            break

        position = max(
            position + 1,
            last - OVERLAP_LINES + 1,
        )


def python_ranges(tree):
    ranges = []

    stack = [(node, "", False) for node in reversed(tree.body)]

    while stack:
        node, parent, in_class = stack.pop()

        next_parent = parent
        next_in_class = in_class

        if isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
            ),
        ):
            symbol = f"{parent}.{node.name}" if parent else node.name

            if isinstance(node, ast.ClassDef):
                kind = "class"
                next_in_class = True

            elif isinstance(node, ast.AsyncFunctionDef):
                kind = "async_method" if in_class else "async_function"
                next_in_class = False

            else:
                kind = "method" if in_class else "function"
                next_in_class = False

            start = min(
                [node.lineno] + [decorator.lineno for decorator in node.decorator_list]
            )

            end = node.end_lineno or node.lineno

            ranges.append((start, end, kind, symbol))

            next_parent = symbol

        children = list(ast.iter_child_nodes(node))

        for child in reversed(children):
            stack.append(
                (
                    child,
                    next_parent,
                    next_in_class,
                )
            )

    return sorted(
        ranges,
        key=lambda item: (
            item[0],
            -item[1],
            item[3],
        ),
    )


def chunk_source(path: str, source: str):
    language = detect_language(path)

    raw = source.encode("utf-8")

    source_limited = len(raw) > MAX_FILE_BYTES

    if source_limited:
        source = raw[:MAX_FILE_BYTES].decode("utf-8", errors="ignore")

    lines = source.splitlines()

    if not lines or not source.strip():
        return ChunkingResult(
            chunks=(),
            strategy="empty",
            truncated=source_limited,
            source_lines=len(lines),
        )

    chunks = []
    seen = set()
    limited = source_limited

    def append_range(start, end, kind, symbol):
        nonlocal limited

        for chunk in split_range(
            path,
            language,
            kind,
            symbol,
            lines,
            start,
            end,
        ):
            if chunk.chunk_id in seen:
                continue

            if len(chunks) >= MAX_CHUNKS_PER_FILE:
                limited = True
                return False

            seen.add(chunk.chunk_id)
            chunks.append(chunk)

            if chunk.truncated:
                limited = True

        return True

    strategy = "window"
    ranges = []

    if language == "python" and not source_limited:
        try:
            tree = ast.parse(source)

            node_count = 0

            for _ in ast.walk(tree):
                node_count += 1

                if node_count > MAX_AST_NODES:
                    break

            if node_count <= MAX_AST_NODES:
                ranges = python_ranges(tree)
                strategy = "python_ast"
            else:
                strategy = "ast_limit_fallback"

        except (
            SyntaxError,
            ValueError,
            RecursionError,
        ):
            strategy = "syntax_fallback"

    if ranges:
        # Prioritize individual functions and methods.
        ordered = sorted(
            ranges,
            key=lambda item: (
                item[2] == "class",
                item[0],
                item[1],
            ),
        )

        for start, end, kind, symbol in ordered:
            if not append_range(start, end, kind, symbol):
                break

        # Include imports, constants and other module code
        # that is outside recognized symbol boundaries.
        cursor = 1

        for start, end, _, _ in ranges:
            if start > cursor:
                if not append_range(
                    cursor,
                    start - 1,
                    "module",
                    "",
                ):
                    break

            cursor = max(cursor, end + 1)

        if cursor <= len(lines):
            append_range(
                cursor,
                len(lines),
                "module",
                "",
            )

    else:
        append_range(
            1,
            len(lines),
            "module" if strategy == "python_ast" else "text",
            "",
        )

    chunks.sort(
        key=lambda item: (
            item.start_line,
            item.end_line,
            item.symbol,
            item.kind,
        )
    )

    return ChunkingResult(
        chunks=tuple(chunks),
        strategy=strategy,
        truncated=limited,
        source_lines=len(lines),
    )
