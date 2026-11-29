import hashlib
import io
import stat
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass

from backend.analysis.languages import detect_language
from backend.analysis.secret_detection import contains_secret
from backend.analysis.source_policy import (
    MAX_ARCHIVE_BYTES,
    MAX_ARCHIVE_ENTRIES,
    MAX_COMPRESSION_RATIO,
    MAX_EXPANDED_BYTES,
    MAX_FILE_BYTES,
    MAX_FILES,
    MAX_SOURCE_BYTES,
    normalize_path,
    should_exclude,
)


@dataclass(frozen=True)
class SourceFile:
    path: str
    language: str
    size_bytes: int
    line_count: int
    sha256: str
    content: str


@dataclass(frozen=True)
class RepositorySnapshot:
    files: list[SourceFile]
    total_bytes: int
    total_lines: int
    languages: dict[str, int]
    skipped_files: int


def read_archive(data: bytes) -> RepositorySnapshot:
    if not data or len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError("Archive size exceeds allowed limit")

    files = []
    languages = Counter()
    seen = set()
    total_bytes = 0
    total_lines = 0
    skipped = 0

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()

            if len(entries) > MAX_ARCHIVE_ENTRIES:
                raise ValueError("Too many archive entries")

            expanded = sum(entry.file_size for entry in entries)

            if expanded > MAX_EXPANDED_BYTES:
                raise ValueError("Expanded archive is too large")

            for entry in entries:
                if (
                    "\x00" in entry.orig_filename
                    or entry.orig_filename != entry.filename
                ):
                    raise ValueError("Invalid archive filename")

                path = normalize_path(entry.filename)

                mode = entry.external_attr >> 16
                file_type = stat.S_IFMT(mode)

                if file_type not in {0, stat.S_IFREG, stat.S_IFDIR}:
                    raise ValueError("Archive contains an unsupported file type")

                if entry.is_dir():
                    continue

                key = path.casefold()

                if key in seen:
                    raise ValueError("Duplicate repository path")

                seen.add(key)

                if entry.flag_bits & 1:
                    raise ValueError("Encrypted archives are unsupported")

                if should_exclude(path):
                    skipped += 1
                    continue

                if entry.file_size > MAX_FILE_BYTES:
                    skipped += 1
                    continue

                if (
                    entry.file_size > 65536
                    and entry.file_size / max(entry.compress_size, 1)
                    > MAX_COMPRESSION_RATIO
                ):
                    raise ValueError("Unsafe archive compression ratio")

                with archive.open(entry) as stream:
                    raw = stream.read(MAX_FILE_BYTES + 1)

                if len(raw) > MAX_FILE_BYTES:
                    raise ValueError("File exceeds allowed limit")

                if len(raw) != entry.file_size:
                    raise ValueError("Invalid archive file size")

                if b"\x00" in raw:
                    skipped += 1
                    continue

                try:
                    content = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    skipped += 1
                    continue

                if any(ord(char) < 32 and char not in "\t\n\r\f" for char in content):
                    skipped += 1
                    continue

                if contains_secret(content):
                    skipped += 1
                    continue

                if len(files) >= MAX_FILES:
                    raise ValueError("Too many source files")

                if total_bytes + len(raw) > MAX_SOURCE_BYTES:
                    raise ValueError("Repository source exceeds allowed limit")

                language = detect_language(path)
                line_count = len(content.splitlines())

                files.append(
                    SourceFile(
                        path=path,
                        language=language,
                        size_bytes=len(raw),
                        line_count=line_count,
                        sha256=hashlib.sha256(raw).hexdigest(),
                        content=content,
                    )
                )

                total_bytes += len(raw)
                total_lines += line_count
                languages[language] += 1

    except (
        zipfile.BadZipFile,
        NotImplementedError,
        RuntimeError,
        EOFError,
        zlib.error,
    ) as exc:
        raise ValueError("Invalid or unsupported ZIP archive") from exc

    if not files:
        raise ValueError("No supported source files found")

    return RepositorySnapshot(
        files=sorted(files, key=lambda item: item.path),
        total_bytes=total_bytes,
        total_lines=total_lines,
        languages=dict(languages),
        skipped_files=skipped,
    )
