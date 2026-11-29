import hashlib
import io
import stat
import zipfile

import pytest

from backend.analysis.archive_reader import read_archive
from backend.analysis.languages import detect_language
from backend.analysis.source_policy import normalize_path


def make_zip(entries):
    stream = io.BytesIO()

    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            archive.writestr(name, content)

    return stream.getvalue()


def test_repository_snapshot():
    snapshot = read_archive(
        make_zip(
            [
                ("main.py", "print('hello')\n"),
                ("index.html", "<h1>Hello</h1>"),
            ]
        )
    )

    assert len(snapshot.files) == 2
    assert snapshot.total_lines == 2
    assert snapshot.languages == {
        "Python": 1,
        "HTML": 1,
    }


def test_source_hash():
    content = b"print('hello')"

    snapshot = read_archive(make_zip([("main.py", content)]))

    assert snapshot.files[0].sha256 == (hashlib.sha256(content).hexdigest())


def test_sensitive_files_excluded():
    snapshot = read_archive(
        make_zip(
            [
                ("main.py", "print(1)"),
                (".env", "SECRET=private"),
                ("config/.env.production", "SECRET=private"),
                ("private.pem", "private key"),
                ("credentials.json", "{}"),
            ]
        )
    )

    assert len(snapshot.files) == 1
    assert snapshot.skipped_files == 4


def test_dependency_directories_excluded():
    snapshot = read_archive(
        make_zip(
            [
                ("app.py", "print(1)"),
                ("node_modules/test.js", "hello"),
                (".git/config", "secret"),
                (".venv/lib/test.py", "hello"),
            ]
        )
    )

    assert len(snapshot.files) == 1
    assert snapshot.skipped_files == 3


def test_binary_files_excluded():
    snapshot = read_archive(
        make_zip(
            [
                ("app.py", "print(1)"),
                ("image.png", b"image"),
                ("binary.dat", b"\x00\x01\x02"),
            ]
        )
    )

    assert len(snapshot.files) == 1
    assert snapshot.skipped_files == 2


@pytest.mark.parametrize(
    "path",
    [
        "../outside.py",
        "/absolute.py",
        "C:/Windows/test.py",
        "folder/../../outside.py",
        "folder\\test.py",
        "folder/CON.py",
        "folder/file.py:stream",
        "folder/test.py.",
    ],
)
def test_unsafe_paths_rejected(path):
    with pytest.raises(ValueError):
        normalize_path(path)


def test_archive_path_traversal_rejected():
    with pytest.raises(ValueError):
        read_archive(make_zip([("../outside.py", "print(1)")]))


def test_duplicate_paths_rejected():
    with pytest.raises(ValueError):
        read_archive(
            make_zip(
                [
                    ("main.py", "print(1)"),
                    ("MAIN.py", "print(2)"),
                ]
            )
        )


def test_invalid_archive_rejected():
    with pytest.raises(ValueError):
        read_archive(b"not a zip archive")


def test_empty_source_rejected():
    with pytest.raises(ValueError):
        read_archive(make_zip([(".env", "SECRET=private")]))


def test_symbolic_link_rejected():
    stream = io.BytesIO()

    with zipfile.ZipFile(stream, "w") as archive:
        entry = zipfile.ZipInfo("link.py")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16

        archive.writestr(entry, "../outside.py")

    with pytest.raises(ValueError):
        read_archive(stream.getvalue())


def test_compression_bomb_rejected():
    data = make_zip([("large.txt", "A" * 400000)])

    with pytest.raises(ValueError):
        read_archive(data)


def test_large_file_skipped():
    snapshot = read_archive(
        make_zip(
            [
                ("app.py", "print(1)"),
                ("large.txt", "A" * 600000),
            ]
        )
    )

    assert len(snapshot.files) == 1
    assert snapshot.skipped_files == 1


@pytest.mark.parametrize(
    ("path", "language"),
    [
        ("main.py", "Python"),
        ("app.tsx", "TypeScript"),
        ("main.java", "Java"),
        ("Dockerfile", "Dockerfile"),
        ("README.md", "Markdown"),
        ("main.rs", "Rust"),
        ("unknown.xyz", "Unknown"),
    ],
)
def test_language_detection(path, language):
    assert detect_language(path) == language
