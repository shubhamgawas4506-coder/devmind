from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def source(path):
    return (ROOT / "frontend" / path).read_text(encoding="utf-8")


def test_studio_stylesheet():
    assert "/css/ai-studio.css" in source("app.html")


def test_workspace_integration():
    js = source("js/workspace.js")
    assert "mountAIStudio(content)" in js
    assert "unmountAIStudio();" in js


def test_real_api_routes():
    js = source("js/core/ai-api.js")
    assert '"/api/v1/ai"' in js
    assert '"/generate"' in js
    assert '"/embeddings"' in js
    assert '"/providers"' in js


def test_session_protection():
    js = source("js/core/ai-api.js")
    assert "X-CSRF-Token" in js
    assert "devmind_csrf=" in js
    assert 'credentials: "same-origin"' in js
    assert 'cache: "no-store"' in js


def test_cloud_consent():
    js = source("js/modules/ai-studio.js")
    assert "allow_cloud: allowCloud" in js
    assert "allow_cloud: false" in js
    assert 'id="ai-cloud" type="checkbox"' in js


def test_safe_response_rendering():
    js = source("js/modules/ai-studio.js")
    assert "output.textContent = result.text" in js
    assert "output.innerHTML" not in js


def test_stale_request_protection():
    js = source("js/modules/ai-studio.js")
    assert "active.controller.abort()" in js
    assert "clearInterval(active.timer)" in js
    assert "if (!isCurrent(state)) return;" in js


def test_all_provider_logos():
    js = source("js/modules/ai-studio.js")

    for name in ("groq", "gemini", "openai", "mistral", "ollama", "huggingface"):
        assert name + ".svg" in js


def test_responsive_styles():
    css = source("css/ai-studio.css")
    assert "@media (max-width: 1100px)" in css
    assert "@media (max-width: 600px)" in css


def test_no_prompt_storage():
    js = source("js/modules/ai-studio.js")
    assert "localStorage" not in js
    assert "sessionStorage" not in js
