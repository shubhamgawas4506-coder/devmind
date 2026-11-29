import re
from urllib.parse import quote, urlsplit

import httpx

from backend.analysis.archive_reader import read_archive
from backend.analysis.source_policy import MAX_ARCHIVE_BYTES


class GitHubImportError(Exception):
    pass


def parse_repository_url(value: str) -> tuple[str, str]:
    try:
        url = urlsplit(value.strip())
    except ValueError as exc:
        raise GitHubImportError("Invalid GitHub URL") from exc

    if (
        url.scheme != "https"
        or url.netloc.lower() != "github.com"
        or url.query
        or url.fragment
    ):
        raise GitHubImportError("Only HTTPS GitHub repository URLs are supported")

    parts = url.path.strip("/").split("/")

    if len(parts) != 2:
        raise GitHubImportError("Expected a GitHub repository URL")

    owner, repository = parts

    if repository.endswith(".git"):
        repository = repository[:-4]

    if (
        not re.fullmatch(r"[A-Za-z0-9-]{1,39}", owner)
        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repository)
        or repository in {".", ".."}
    ):
        raise GitHubImportError("Invalid GitHub repository name")

    return owner, repository


def validate_branch(branch: str) -> str:
    if (
        not branch
        or len(branch) > 255
        or not re.fullmatch(r"[A-Za-z0-9_./-]+", branch)
        or ".." in branch
        or "//" in branch
        or branch.startswith(("/", "-", "."))
        or branch.endswith(("/", "."))
        or any(
            part.startswith(".") or part.endswith(".lock") for part in branch.split("/")
        )
    ):
        raise GitHubImportError("Invalid branch name")

    return branch


def check_response(response: httpx.Response):
    if response.status_code == 401:
        raise GitHubImportError("GitHub credentials are invalid")

    if response.status_code in {403, 429}:
        raise GitHubImportError("GitHub access denied or rate limit reached")

    if response.status_code == 404:
        raise GitHubImportError("Repository or branch not found")

    if response.status_code != 200:
        raise GitHubImportError("GitHub request failed")


def download_archive(client, url, headers):
    with client.stream(
        "GET",
        url,
        headers=headers,
        follow_redirects=False,
    ) as response:
        if response.status_code in {301, 302, 303, 307, 308}:
            destination = response.headers.get("Location", "")

            parsed = urlsplit(destination)

            if (
                parsed.scheme != "https"
                or parsed.netloc.lower() != "codeload.github.com"
                or parsed.fragment
            ):
                raise GitHubImportError("Unsafe GitHub download redirect")

            # Never forward the GitHub token.
            return download_codeload(client, destination)

        check_response(response)
        return read_limited_response(response)


def download_codeload(client, url):
    with client.stream(
        "GET",
        url,
        headers={
            "Accept": "application/zip",
            "Accept-Encoding": "identity",
            "User-Agent": "DevMind-V1",
        },
        follow_redirects=False,
    ) as response:
        check_response(response)
        return read_limited_response(response)


def read_limited_response(response):
    length = response.headers.get("Content-Length")

    if length:
        try:
            declared_size = int(length)
        except ValueError as exc:
            raise GitHubImportError("Invalid archive size") from exc

        if declared_size < 0 or declared_size > MAX_ARCHIVE_BYTES:
            raise GitHubImportError("GitHub archive exceeds size limit")

    encoding = response.headers.get("Content-Encoding", "identity").lower()

    if encoding not in {"", "identity"}:
        raise GitHubImportError("Unsupported archive transfer encoding")

    data = bytearray()

    for chunk in response.iter_bytes(chunk_size=65536):
        if len(data) + len(chunk) > MAX_ARCHIVE_BYTES:
            raise GitHubImportError("GitHub archive exceeds size limit")

        data.extend(chunk)

    return bytes(data)


def fetch_repository(
    repository_url: str,
    branch: str | None = None,
    token: str | None = None,
):
    owner, repository = parse_repository_url(repository_url)

    if branch is not None:
        validate_branch(branch)

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "DevMind-V1",
        "X-GitHub-Api-Version": "2022-11-28",
        "Accept-Encoding": "identity",
    }

    import os

    public_token = os.getenv("GITHUB_PUBLIC_TOKEN", "").strip()
    using_public_token = not token and bool(public_token)
    effective_token = token or public_token

    if effective_token:
        headers["Authorization"] = f"Bearer {effective_token}"

    api_url = f"https://api.github.com/repos/{owner}/{repository}"

    try:
        with httpx.Client(
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = client.get(api_url, headers=headers)

            check_response(response)

            metadata = response.json()

            if using_public_token and (
                metadata.get("private") is not False
                or metadata.get("visibility", "public") != "public"
            ):
                raise GitHubImportError(
                    "Private repositories require your own access token"
                )

            selected_branch = validate_branch(
                branch or metadata.get("default_branch", "")
            )

            archive_url = api_url + "/zipball/" + quote(selected_branch, safe="")

            archive = download_archive(client, archive_url, headers)

        snapshot = read_archive(archive)

    except httpx.HTTPError:
        raise GitHubImportError("Unable to communicate with GitHub") from None

    except (ValueError, TypeError, AttributeError):
        raise GitHubImportError("Invalid GitHub repository response") from None

    return {
        "name": repository,
        "description": str(metadata.get("description") or "")[:2000],
        "source_url": (f"https://github.com/{owner}/{repository}"),
        "branch": selected_branch,
        "snapshot": snapshot,
    }
