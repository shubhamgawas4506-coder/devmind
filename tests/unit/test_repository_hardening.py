import io
import zipfile

import pytest

from backend.analysis.archive_reader import read_archive
from backend.analysis.secret_detection import contains_secret
from backend.analysis.source_policy import normalize_path


@pytest.mark.parametrize(
    "content",
    [
        "ghp_" + "A" * 36,
        "github_pat_" + "B" * 40,
        "gsk_" + "C" * 48,
        "hf_" + "D" * 34,
        "AIza" + "E" * 35,
        "AKIA" + "F" * 16,
        "sk-proj-" + "G" * 40,
        "-----BEGIN RSA PRIVATE KEY-----",
        'api_key = "' + "H" * 32 + '"',
        "postgresql://demo:fakepassword@localhost/db",
    ],
)
def test_secret_detection(content):
    assert contains_secret(content)


@pytest.mark.parametrize(
    "content",
    [
        "print('hello')",
        "import os",
        'api_key = os.getenv("API_KEY")',
        "password = None",
        "def get_token(): pass",
        "https://github.com/octocat/Hello-World",
    ],
)
def test_normal_source_allowed(content):
    assert not contains_secret(content)


def test_secret_file_skipped():
    stream = io.BytesIO()

    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("main.py", "print(1)")
        archive.writestr(
            "config.py",
            'api_key = "' + "X" * 32 + '"',
        )

    snapshot = read_archive(stream.getvalue())

    assert len(snapshot.files) == 1
    assert snapshot.files[0].path == "main.py"
    assert snapshot.skipped_files == 1


def test_secret_only_archive_rejected():
    stream = io.BytesIO()

    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(
            "config.py",
            'api_key = "' + "X" * 32 + '"',
        )

    with pytest.raises(ValueError):
        read_archive(stream.getvalue())


def test_unicode_path_byte_limit():
    with pytest.raises(ValueError):
        normalize_path("a/" + "\u754c" * 400 + ".py")


def test_unicode_path_allowed():
    path = "source/caf\u00e9.py"
    assert normalize_path(path) == path


def test_null_filename_rejected():
    stream = io.BytesIO()

    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("badX.py", "print(1)")

    data = stream.getvalue().replace(
        b"badX.py",
        b"bad\x00.py",
    )

    with pytest.raises(ValueError):
        read_archive(data)
