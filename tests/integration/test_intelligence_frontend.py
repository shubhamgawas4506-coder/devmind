from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "url",
    [
        "/css/intelligence.css",
        "/js/core/analysis-api.js",
        "/js/modules/intelligence.js",
    ],
)
def test_intelligence_assets(client, url):
    assert client.get(url).status_code == 200


def test_intelligence_stylesheet():
    assert "/css/intelligence.css" in read("frontend/app.html")


def test_intelligence_navigation():
    source = read("frontend/js/workspace.js")
    assert "mountIntelligence(content);" in source
    assert "unmountIntelligence();" in source


def test_intelligence_sidebar():
    assert '"intelligence", "Intelligence"' in read("frontend/js/modules/pages.js")


def test_analysis_api_security():
    source = read("frontend/js/core/analysis-api.js")
    assert "X-CSRF-Token" in source
    assert 'credentials: "same-origin"' in source
    assert 'redirect: "error"' in source
    assert "AbortSignal.timeout" in source


def test_report_uses_backend_results():
    source = read("frontend/js/modules/intelligence.js")
    assert "report.result" in source
    assert "report.summary" in source
    assert "analysisAPI.run" in source
    assert "analysisAPI.history" in source
    assert "analysisAPI.details" in source


def test_workspace_isolation():
    source = read("frontend/js/modules/intelligence.js")
    assert "devmind:workspace-changed" in source
    assert "requestVersion" in source
    assert "generation++" in source


def test_report_text_rendering():
    source = read("frontend/js/modules/intelligence.js")
    assert "element.textContent = text" in source
    assert "innerHTML = report" not in source


def test_report_download():
    source = read("frontend/js/modules/intelligence.js")
    assert "JSON.stringify(report, null, 2)" in source
    assert "URL.revokeObjectURL" in source


def test_analysis_limitations_disclosed():
    source = read("frontend/js/modules/intelligence.js")
    assert "summary.truncated" in source
    assert "summary.unsupported_files" in source
    assert "summary.failed_files" in source
    assert "not confirmed vulnerabilities" in source
