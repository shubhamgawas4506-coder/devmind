from backend.analysis.documentation import (
    build_documentation,
    extract_documentation,
)


def test_function_signature():
    result = extract_documentation(
        "main.py", "def add(a: int, b=1) -> int:\n    return a+b"
    )
    item = result["symbols"][0]
    assert item["signature"] == "def add(a: int, b=1) -> int"
    assert item["start_line"] == 1


def test_class_and_method():
    result = extract_documentation(
        "main.py",
        'class Engine:\n    def run(self):\n        """Run engine."""\n        pass',
    )
    assert result["symbols"][1]["name"] == "Engine.run"
    assert result["symbols"][1]["documented"] is True


def test_async_function():
    result = extract_documentation("main.py", "async def run():\n    pass")
    assert result["symbols"][0]["kind"] == "async_function"


def test_unsupported():
    assert extract_documentation("main.js", "")["status"] == "unsupported"


def test_invalid_python():
    assert extract_documentation("main.py", "def (")["status"] == "failed"


def test_coverage():
    result = build_documentation(
        [
            ("a.py", 'def a():\n    """A."""\n    pass'),
            ("b.py", "def b():\n    pass"),
        ]
    )
    assert result["summary"]["coverage_percent"] == 50
    assert result["summary"]["symbols"] == 2
    assert result["ai_calls"] == 0


def test_empty_repository():
    assert build_documentation([])["summary"]["coverage_percent"] is None


def test_no_source_execution():
    result = extract_documentation("main.py", "raise RuntimeError('must not execute')")
    assert result["status"] == "completed"


def test_oversized_file():
    assert (
        extract_documentation("main.py", "#" * (512 * 1024 + 1))["status"] == "limited"
    )
