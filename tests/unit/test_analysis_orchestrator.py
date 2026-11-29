import pytest

from backend.analysis.orchestrator import analyze_repository


def test_empty_repository():
    result = analyze_repository({})

    assert result["status"] == "unsupported"
    assert result["summary"]["total_files"] == 0


def test_combined_analysis():
    result = analyze_repository(
        {
            "main.py": ("import helper\ndef run(value):\n    return eval(value)\n"),
            "helper.py": "def helper():\n    pass",
        }
    )

    summary = result["summary"]

    assert result["status"] == "completed"
    assert summary["functions"] == 2
    assert summary["analyzed_files"] == 2
    assert summary["security_findings"] == 1
    assert summary["dependency_edges"] == 1
    assert result["findings"][0]["rule_id"] == "SEC001"


def test_mixed_language_repository():
    result = analyze_repository(
        {
            "main.py": "pass",
            "README.md": "# Project",
        }
    )

    assert result["status"] == "partial"
    assert result["summary"]["unsupported_files"] == 1


def test_invalid_source():
    result = analyze_repository(
        {
            "broken.py": "def invalid(",
            "valid.py": "pass",
        }
    )

    assert result["status"] == "partial"
    assert result["summary"]["failed_files"] == 1
    assert result["summary"]["analyzed_files"] == 1


def test_weighted_complexity():
    result = analyze_repository(
        {
            "a.py": "def a():\n    pass",
            "b.py": ("def b(x):\n    if x:\n        pass\ndef c():\n    pass"),
        }
    )

    assert result["summary"]["average_complexity"] == 1.33


def test_documentation_coverage():
    result = analyze_repository(
        {
            "a.py": 'def a():\n    """Documented."""\n    pass',
            "b.py": "def b():\n    pass",
        }
    )

    assert result["summary"]["documentation_coverage"] == 50.0


def test_circular_dependencies():
    result = analyze_repository(
        {
            "a.py": "import b",
            "b.py": "import a",
        }
    )

    assert result["summary"]["circular_dependency_groups"] == 1


def test_quality_findings():
    result = analyze_repository(
        {
            "main.py": "def run(a,b,c,d,e,f):\n    pass",
        }
    )

    assert result["summary"]["quality_findings"] == 1


def test_source_root():
    result = analyze_repository(
        {
            "src/app/main.py": "from app import helper",
            "src/app/helper.py": "pass",
        }
    )

    assert result["source_root"] == "src"
    assert result["summary"]["dependency_edges"] == 1


def test_source_limit():
    with pytest.raises(ValueError):
        analyze_repository(
            {
                "main.py": "#" * (8 * 1024 * 1024 + 1),
            }
        )


def test_file_limit():
    with pytest.raises(ValueError):
        analyze_repository({f"file_{i}.py": "pass" for i in range(1501)})


def test_source_never_executed():
    result = analyze_repository(
        {
            "main.py": "raise RuntimeError('never execute')",
        }
    )

    assert result["status"] == "completed"


def test_findings_bounded():
    result = analyze_repository(
        {
            "a.py": "eval(value)\n" * 1800,
            "b.py": "eval(value)\n" * 1800,
        }
    )

    assert len(result["findings"]) == 3000
    assert result["summary"]["security_findings"] == 3600
    assert result["summary"]["truncated"] is True


def test_no_fabricated_complexity():
    result = analyze_repository(
        {
            "main.py": "x = 1",
        }
    )

    assert result["summary"]["average_complexity"] is None
    assert result["summary"]["documentation_coverage"] is None
