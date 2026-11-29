from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "url",
    [
        "/css/repositories.css",
        "/js/core/repository-api.js",
        "/js/modules/repositories.js",
    ],
)
def test_repository_assets_served(client, url):
    assert client.get(url).status_code == 200


def test_repository_stylesheet_registered():
    assert "/css/repositories.css" in read("frontend/app.html")


def test_repository_navigation_connected():
    source = read("frontend/js/workspace.js")

    assert "mountRepositories(content);" in source
    assert "unmountRepositories();" in source


def test_repository_workspace_event():
    source = read("frontend/js/modules/repositories.js")

    assert "devmind:workspace-changed" in source
    assert "generation++" in source
    assert "fileGeneration++" in source


def test_repository_api_security():
    source = read("frontend/js/core/repository-api.js")

    assert "X-CSRF-Token" in source
    assert 'credentials: "same-origin"' in source
    assert 'redirect: "error"' in source
    assert "AbortSignal.timeout" in source
    assert "payload instanceof FormData" in source


def test_source_content_rendered_as_text():
    source = read("frontend/js/modules/repositories.js")

    assert "node.textContent = text" in source
    assert "source.content.split" in source
    assert "innerHTML = source.content" not in source


def test_private_token_not_persisted():
    source = read("frontend/js/modules/repositories.js")

    assert 'name="token" type="password"' in source
    assert "delete payload.token" in source
    assert "localStorage" not in source
    assert "sessionStorage" not in source


def test_repository_permissions():
    source = read("frontend/js/modules/repositories.js")

    assert '["owner", "admin", "member"]' in source
    assert '["owner", "admin"]' in source
    assert "canWrite()" in source
    assert "canDelete()" in source


def test_repository_file_pagination():
    source = read("frontend/js/modules/repositories.js")

    assert "offset += 500" in source
    assert "offset < 1500" in source
    assert "page.length < 500" in source


def test_repository_source_rendering_limit():
    source = read("frontend/js/modules/repositories.js")

    assert "const maximum = 5000" in source
    assert "lines.slice(0, maximum)" in source
