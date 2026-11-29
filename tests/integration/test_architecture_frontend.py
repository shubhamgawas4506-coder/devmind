"""Architecture visualization integration checks."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "frontend/js/modules/dependency-graph.js"
INTELLIGENCE = ROOT / "frontend/js/modules/intelligence.js"
CSS = ROOT / "frontend/css/intelligence.css"


def test_graph_module_exists():
    assert MODULE.is_file()


def test_graph_uses_native_svg():
    source = MODULE.read_text(encoding="utf-8")
    assert "createElementNS" in source
    assert "http://www.w3.org/2000/svg" in source


def test_graph_uses_actual_dependencies():
    source = MODULE.read_text(encoding="utf-8")
    assert "graph.edges.filter" in source
    assert "edge.target === selected" in source
    assert "edge.source === selected" in source


def test_graph_rendering_is_bounded():
    source = MODULE.read_text(encoding="utf-8")
    assert source.count(".slice(0, 12)") == 2


def test_graph_supports_keyboard_navigation():
    source = MODULE.read_text(encoding="utf-8")
    assert "keydown" in source
    assert "tabindex: 0" in source


def test_graph_supports_zoom():
    source = MODULE.read_text(encoding="utf-8")
    assert "Math.min(2" in source
    assert "Math.max(0.5" in source
    assert "Reset view" in source


def test_graph_uses_safe_text_rendering():
    source = MODULE.read_text(encoding="utf-8")
    assert "textContent" in source
    assert "innerHTML" not in source


def test_graph_is_connected_to_intelligence():
    source = INTELLIGENCE.read_text(encoding="utf-8")
    assert 'from "./dependency-graph.js"' in source
    assert "visualization.append(dependencyGraph(" in source


def test_confidence_filter_exists():
    source = INTELLIGENCE.read_text(encoding="utf-8")
    assert 'select("Confidence")' in source
    assert "item.confidence === confidence.value" in source


def test_failed_analysis_has_dedicated_state():
    source = INTELLIGENCE.read_text(encoding="utf-8")
    assert 'report.status === "failed"' in source
    assert "Analysis could not complete" in source


def test_graph_has_responsive_styles():
    source = CSS.read_text(encoding="utf-8")
    assert ".di-graph-viewport" in source
    assert "overflow: auto" in source
    assert "@media (max-width: 600px)" in source


def test_severity_distribution_exists():
    source = INTELLIGENCE.read_text(encoding="utf-8")
    assert "Severity distribution of stored findings" in source
    assert "total / findings.length" in source
