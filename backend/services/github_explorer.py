"""Bounded, read-only GitHub API access."""

import json
import re

import httpx

from backend.services.github_service import (
    GitHubImportError,
    check_response,
    parse_repository_url,
)

MAX_RESPONSE_BYTES = 2 * 1024 * 1024

RESOURCES = {
    "repository": "",
    "branches": "/branches",
    "commits": "/commits",
    "pulls": "/pulls",
    "issues": "/issues",
}


def github_get(path, token=None, params=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "DevMind-V1",
        "X-GitHub-Api-Version": "2022-11-28",
        "Accept-Encoding": "identity",
    }

    if token:
        if not re.fullmatch(r"[A-Za-z0-9_]{1,512}", token):
            raise GitHubImportError("Invalid credential format")

        headers["Authorization"] = f"Bearer {token}"

    try:
        with httpx.Client(
            timeout=httpx.Timeout(20.0, connect=5.0),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            with client.stream(
                "GET",
                "https://api.github.com" + path,
                headers=headers,
                params=params,
            ) as response:
                check_response(response)

                if response.headers.get("Content-Encoding", "identity").lower() not in {
                    "",
                    "identity",
                }:
                    raise GitHubImportError("Unsupported response encoding")

                data = bytearray()

                for chunk in response.iter_bytes(chunk_size=65536):
                    if len(data) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise GitHubImportError("GitHub response too large")

                    data.extend(chunk)

                result = json.loads(data)

                return result, {
                    "remaining": response.headers.get("X-RateLimit-Remaining"),
                    "reset": response.headers.get("X-RateLimit-Reset"),
                    "has_next": 'rel="next"' in response.headers.get("Link", ""),
                }

    except httpx.HTTPError:
        raise GitHubImportError("GitHub connection unavailable") from None

    except (ValueError, TypeError, RecursionError):
        raise GitHubImportError("Invalid GitHub response") from None


def clean(value, limit=500):
    return value[:limit] if isinstance(value, str) else ""


def account(token):
    if not token:
        raise GitHubImportError("A GitHub token is required")

    data, quota = github_get("/user", token)

    if not isinstance(data, dict) or not data.get("login"):
        raise GitHubImportError("Invalid account response")

    return {
        "login": clean(data.get("login"), 100),
        "name": clean(data.get("name"), 150),
        "quota": quota,
    }


def public_repository_token(owner, repository, token):
    """Use server credentials only for verified public repositories."""
    import os

    if token:
        return token

    public_token = os.getenv("GITHUB_PUBLIC_TOKEN", "").strip()

    if not public_token:
        return None

    metadata, _ = github_get(f"/repos/{owner}/{repository}", public_token)

    if (
        not isinstance(metadata, dict)
        or metadata.get("private") is not False
        or metadata.get("visibility", "public") != "public"
    ):
        raise GitHubImportError("Private repositories require your own access token")

    return public_token


def explore(url, resource, token=None, page=1):
    owner, repository = parse_repository_url(url)

    if resource not in RESOURCES:
        raise GitHubImportError("Unsupported GitHub resource")

    token = public_repository_token(owner, repository, token)

    path = f"/repos/{owner}/{repository}" + RESOURCES[resource]

    params = None

    if resource != "repository":
        params = {"per_page": 30, "page": page}

        if resource in {"pulls", "issues"}:
            params["state"] = "all"

    data, quota = github_get(path, token, params)

    if resource == "repository":
        if not isinstance(data, dict) or not data.get("full_name"):
            raise GitHubImportError("Invalid repository response")

        return {
            "resource": resource,
            "quota": quota,
            "repository": {
                "name": clean(data.get("full_name"), 150),
                "description": clean(data.get("description"), 2000),
                "default_branch": clean(data.get("default_branch"), 255),
                "language": clean(data.get("language"), 100),
                "private": data.get("private") is True,
                "stars": data.get("stargazers_count", 0),
                "forks": data.get("forks_count", 0),
                "open_issues": data.get("open_issues_count", 0),
                "updated_at": clean(data.get("updated_at"), 50),
            },
        }

    if not isinstance(data, list):
        raise GitHubImportError("Invalid resource response")

    items = []

    for row in data[:30]:
        if not isinstance(row, dict):
            continue

        if resource == "branches":
            commit = row.get("commit") or {}

            items.append(
                {
                    "title": clean(row.get("name"), 255),
                    "sha": clean(commit.get("sha"), 64),
                    "protected": row.get("protected") is True,
                }
            )

        elif resource == "commits":
            commit = row.get("commit") or {}
            author = commit.get("author") or {}

            items.append(
                {
                    "title": clean(commit.get("message"), 1000),
                    "sha": clean(row.get("sha"), 64),
                    "author": clean(author.get("name"), 150),
                    "date": clean(author.get("date"), 50),
                }
            )

        else:
            if resource == "issues" and "pull_request" in row:
                continue

            user = row.get("user") or {}

            items.append(
                {
                    "title": clean(row.get("title"), 500),
                    "number": row.get("number"),
                    "state": clean(row.get("state"), 30),
                    "author": clean(user.get("login"), 100),
                    "date": clean(row.get("updated_at"), 50),
                }
            )

    return {
        "resource": resource,
        "items": items,
        "page": page,
        "quota": quota,
    }


def inspect_github(
    url, resource, token=None, page=1, number=None, base=None, head=None
):
    owner, repository = parse_repository_url(url)
    token = public_repository_token(owner, repository, token)
    prefix = f"/repos/{owner}/{repository}"

    if resource in {"pull_detail", "pull_files", "issue_detail"}:
        if type(number) is not int or not 1 <= number <= 2147483647:
            raise GitHubImportError("A valid pull request or issue number is required")

    if resource == "pull_detail":
        data, quota = github_get(f"{prefix}/pulls/{number}", token)

        return {
            "resource": resource,
            "quota": quota,
            "detail": {
                "number": number,
                "title": clean(data.get("title")),
                "body": clean(data.get("body"), 12000),
                "state": clean(data.get("state")),
                "merged": data.get("merged") is True,
                "mergeable": data.get("mergeable"),
                "base": clean((data.get("base") or {}).get("ref")),
                "head": clean((data.get("head") or {}).get("ref")),
                "additions": data.get("additions", 0),
                "deletions": data.get("deletions", 0),
                "changed_files": data.get("changed_files", 0),
            },
        }

    if resource == "issue_detail":
        data, quota = github_get(f"{prefix}/issues/{number}", token)

        if "pull_request" in data:
            raise GitHubImportError("This number belongs to a pull request")

        return {
            "resource": resource,
            "quota": quota,
            "detail": {
                "number": number,
                "title": clean(data.get("title")),
                "body": clean(data.get("body"), 12000),
                "state": clean(data.get("state")),
                "author": clean((data.get("user") or {}).get("login")),
                "comments": data.get("comments", 0),
                "created_at": clean(data.get("created_at")),
                "updated_at": clean(data.get("updated_at")),
            },
        }

    if resource == "pull_files":
        data, quota = github_get(
            f"{prefix}/pulls/{number}/files",
            token,
            {"per_page": 20, "page": page},
        )

        if not isinstance(data, list):
            raise GitHubImportError("Invalid changed-file response")

        return {
            "resource": resource,
            "quota": quota,
            "page": page,
            "files": serialize_changed_files(data),
        }

    if resource == "compare":
        if not all(
            isinstance(value, str) and re.fullmatch(r"[a-fA-F0-9]{40}", value)
            for value in (base, head)
        ):
            raise GitHubImportError("Comparison requires two full commit SHAs")

        data, quota = github_get(
            f"{prefix}/compare/{base}...{head}",
            token,
            {"per_page": 20, "page": page},
        )

        return {
            "resource": resource,
            "quota": quota,
            "page": page,
            "detail": {
                "status": clean(data.get("status")),
                "ahead_by": data.get("ahead_by", 0),
                "behind_by": data.get("behind_by", 0),
                "total_commits": data.get("total_commits", 0),
                "base": base,
                "head": head,
            },
            "files": serialize_changed_files(data.get("files") or []),
            "commits": [
                {
                    "sha": clean(item.get("sha"), 64),
                    "message": clean((item.get("commit") or {}).get("message"), 1000),
                }
                for item in (data.get("commits") or [])[:20]
            ],
            "files_note": "GitHub comparison file lists may be incomplete.",
        }

    raise GitHubImportError("Unsupported inspection resource")


def serialize_changed_files(rows):
    if not isinstance(rows, list):
        raise GitHubImportError("Invalid changed-file response")

    files = []

    for item in rows[:20]:
        if not isinstance(item, dict):
            continue

        patch = item.get("patch")

        files.append(
            {
                "path": clean(item.get("filename"), 1024),
                "previous_path": clean(item.get("previous_filename"), 1024),
                "status": clean(item.get("status"), 30),
                "additions": item.get("additions", 0),
                "deletions": item.get("deletions", 0),
                "patch": clean(patch, 16000),
                "patch_available": isinstance(patch, str) and bool(patch),
                "patch_truncated": isinstance(patch, str) and len(patch) > 16000,
            }
        )

    return files
