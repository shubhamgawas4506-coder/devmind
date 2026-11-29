from uuid import uuid4

from backend.core.body_limit import (
    GITHUB_BODY_LIMIT,
    IMPORT_SLOTS,
    ZIP_BODY_LIMIT,
)
from backend.security.rate_limit import repository_import_limiter


def import_path(method):
    return f"/api/v1/workspaces/{uuid4()}/repositories/import/{method}"


def test_oversized_zip_rejected_before_parsing(client):
    response = client.post(
        import_path("zip"),
        content=b"small",
        headers={
            "Content-Length": str(ZIP_BODY_LIMIT + 1),
        },
    )

    assert response.status_code == 413
    assert response.headers["Cache-Control"] == "no-store"


def test_oversized_github_body_rejected(client):
    response = client.post(
        import_path("github"),
        content=b"x" * (GITHUB_BODY_LIMIT + 1),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413


def test_streaming_body_limit(client):
    def chunks():
        for _ in range(5):
            yield b"x" * 4096

    response = client.post(
        import_path("github"),
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413


def test_invalid_content_length(client):
    response = client.post(
        import_path("github"),
        content=b"{}",
        headers={"Content-Length": "-1"},
    )

    assert response.status_code == 400


def test_concurrent_import_rejected(client):
    assert IMPORT_SLOTS.acquire(blocking=False)

    try:
        response = client.post(
            import_path("github"),
            json={"url": "https://github.com/octocat/Hello-World"},
        )

        assert response.status_code == 429
        assert "Retry-After" in response.headers
    finally:
        IMPORT_SLOTS.release()


def test_import_slot_released_after_rejection(client):
    response = client.post(
        import_path("github"),
        content=b"{}",
    )

    assert response.status_code in {401, 422}

    assert IMPORT_SLOTS.acquire(blocking=False)
    IMPORT_SLOTS.release()


def test_repository_import_rate_limit(accounts):
    owner, _, _, workspace = accounts

    user = owner.get("/api/v1/auth/me").json()
    key = f"repository-import:{user['id']}"

    try:
        for _ in range(5):
            repository_import_limiter.check(
                key,
                limit=5,
                window=60,
            )

        response = owner.post(
            f"/api/v1/workspaces/{workspace}/repositories/import/github",
            headers={
                "X-CSRF-Token": owner.cookies.get("devmind_csrf"),
            },
            json={"url": "https://github.com/octocat/Hello-World"},
        )

        assert response.status_code == 429
        assert "Retry-After" in response.headers

    finally:
        with repository_import_limiter.lock:
            repository_import_limiter.events.pop(key, None)
