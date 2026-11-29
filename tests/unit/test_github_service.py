import io
import zipfile

import httpx
import pytest

from backend.services import github_service as github


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/octocat/Hello-World",
        "https://github.com/octocat/Hello-World.git",
        "https://github.com/octocat/Hello-World/",
    ],
)
def test_valid_repository_url(url):
    assert github.parse_repository_url(url) == ("octocat", "Hello-World")


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/user/repo",
        "https://evil.example/user/repo",
        "https://github.com.evil.example/user/repo",
        "https://github.com@evil.example/user/repo",
        "https://github.com:443/user/repo",
        "https://github.com/user/repo?token=secret",
        "https://github.com/user/repo#fragment",
        "https://github.com/user/repo/tree/main",
        "https://github.com/user/..",
        "https://127.0.0.1/user/repo",
    ],
)
def test_unsafe_urls_rejected(url):
    with pytest.raises(github.GitHubImportError):
        github.parse_repository_url(url)


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "develop",
        "feature/repository-import",
        "release/1.0",
    ],
)
def test_valid_branch(branch):
    assert github.validate_branch(branch) == branch


@pytest.mark.parametrize(
    "branch",
    [
        "../main",
        "/main",
        "-main",
        "main?token=secret",
        "main#fragment",
        "feature//test",
        "main.lock",
        "",
    ],
)
def test_invalid_branch(branch):
    with pytest.raises(github.GitHubImportError):
        github.validate_branch(branch)


def archive_bytes():
    stream = io.BytesIO()

    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(
            "example-main/main.py",
            "print(123)",
        )
        archive.writestr(
            "example-main/.env",
            "SECRET=private",
        )

    return stream.getvalue()


def mock_client(monkeypatch, handler):
    original = httpx.Client

    def factory(**kwargs):
        return original(
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    monkeypatch.setattr(github.httpx, "Client", factory)


def test_github_import_and_token_isolation(monkeypatch):
    def handler(request):
        if request.url.host == "codeload.github.com":
            assert "authorization" not in request.headers

            return httpx.Response(200, content=archive_bytes())

        assert request.url.host == "api.github.com"

        assert request.headers["authorization"] == "Bearer test-token"

        if "/zipball/" in request.url.path:
            return httpx.Response(
                302,
                headers={"Location": "https://codeload.github.com/user/repo/zip/main"},
            )

        return httpx.Response(
            200,
            json={
                "default_branch": "main",
                "description": "Example",
            },
        )

    mock_client(monkeypatch, handler)

    result = github.fetch_repository(
        "https://github.com/user/repo",
        token="test-token",
    )

    assert result["branch"] == "main"
    assert result["name"] == "repo"
    assert len(result["snapshot"].files) == 1
    assert result["snapshot"].skipped_files == 1
    assert "token" not in result


def test_unsafe_redirect_rejected(monkeypatch):
    def handler(request):
        if "/zipball/" in request.url.path:
            return httpx.Response(
                302,
                headers={"Location": "https://evil.example/zip"},
            )

        return httpx.Response(
            200,
            json={"default_branch": "main"},
        )

    mock_client(monkeypatch, handler)

    with pytest.raises(github.GitHubImportError):
        github.fetch_repository("https://github.com/user/repo")


def test_rate_limit_handled(monkeypatch):
    def handler(request):
        return httpx.Response(429)

    mock_client(monkeypatch, handler)

    with pytest.raises(github.GitHubImportError):
        github.fetch_repository("https://github.com/user/repo")


def test_oversized_download_rejected(monkeypatch):
    def handler(request):
        if "/zipball/" in request.url.path:
            return httpx.Response(
                200,
                headers={"Content-Length": "999999999"},
                content=b"test",
            )

        return httpx.Response(
            200,
            json={"default_branch": "main"},
        )

    mock_client(monkeypatch, handler)

    with pytest.raises(github.GitHubImportError):
        github.fetch_repository("https://github.com/user/repo")
