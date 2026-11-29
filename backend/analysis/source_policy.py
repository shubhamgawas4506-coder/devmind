import re
from pathlib import PurePosixPath

MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_EXPANDED_BYTES = 40 * 1024 * 1024
MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024
MAX_FILES = 1500
MAX_ARCHIVE_ENTRIES = 5000
MAX_COMPRESSION_RATIO = 200


EXCLUDED_DIRECTORIES = {
    ".git",
    ".svn",
    ".hg",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    "dist",
    "build",
    "target",
    "vendor",
    "coverage",
    ".next",
    ".nuxt",
    ".aws",
    ".ssh",
    ".gnupg",
    ".kube",
    ".terraform",
}


SENSITIVE_NAMES = {
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    "secrets.toml",
    "service-account.json",
    "service_account.json",
    "id_rsa",
    "id_ed25519",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    ".htpasswd",
}


SENSITIVE_SUFFIXES = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".kdbx",
    ".tfstate",
    ".tfvars",
}


BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".7z",
    ".rar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".class",
    ".jar",
    ".pyc",
    ".mp3",
    ".mp4",
    ".wav",
    ".avi",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".pkl",
    ".pickle",
    ".joblib",
    ".onnx",
    ".safetensors",
    ".pt",
    ".pth",
}


WINDOWS_RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


def normalize_path(raw: str) -> str:
    if not raw or len(raw.encode("utf-8")) > 1024:
        raise ValueError("Invalid repository path")

    if "\\" in raw or raw.startswith("/"):
        raise ValueError("Unsafe repository path")

    if any(ord(char) < 32 for char in raw):
        raise ValueError("Invalid path characters")

    parts = raw.rstrip("/").split("/")

    for part in parts:
        if (
            not part
            or part in {".", ".."}
            or re.search(r'[<>:"|?*]', part)
            or part.endswith((" ", "."))
            or part.split(".")[0].lower() in WINDOWS_RESERVED
        ):
            raise ValueError("Unsafe repository path")

    return "/".join(parts)


def should_exclude(path: str) -> bool:
    file = PurePosixPath(path)
    name = file.name.lower()

    if any(part.lower() in EXCLUDED_DIRECTORIES for part in file.parts):
        return True

    if name == ".env" or name.startswith(".env."):
        return True

    if name in SENSITIVE_NAMES:
        return True

    if file.suffix.lower() in SENSITIVE_SUFFIXES:
        return True

    if file.suffix.lower() in BINARY_SUFFIXES:
        return True

    if name.endswith((".min.js", ".min.css", ".map")):
        return True

    return False
