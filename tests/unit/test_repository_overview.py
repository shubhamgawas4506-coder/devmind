"""Repository-wide evidence selection tests."""

from backend.ai.retrieval.repository_overview import (
    eligible_path,
    overview_intent,
    select_overview_sources,
)


def test_architecture_intent():
    assert overview_intent("Explain the repository architecture") == "architecture"


def test_specific_question_preserved():
    assert overview_intent("How does Signer.get_signature work?") is None


def test_module_question():
    assert (
        overview_intent("What are the main modules and their responsibilities?")
        == "architecture"
    )


def test_security_intent():
    assert overview_intent("Inspect potential security issues") == "security"


def test_performance_intent():
    assert (
        overview_intent("Suggest performance improvements") == "implementation_guidance"
    )


def test_exclude_nonimplementation_files():
    assert not eligible_path(".github/workflows/tests.yaml")
    assert not eligible_path("tests/test_signer.py")
    assert not eligible_path("docs/concepts.rst")
    assert eligible_path("src/package/signer.py")


def test_overview_sources():
    rows = [
        (".github/ISSUE_TEMPLATE/feature-request.md", "performance"),
        ("src/package/signer.py", "import hmac\nclass Signer:\n    pass"),
        ("src/package/serializer.py", "class Serializer:\n    pass"),
    ]

    result = select_overview_sources(rows, "architecture")

    assert len(result) == 2
    assert all(item["path"].endswith(".py") for item in result)
    assert all(item["start_line"] == 1 for item in result)


def test_source_budget():
    rows = [(f"src/module{i}.py", "import os\n" * 100) for i in range(20)]

    result = select_overview_sources(rows, "architecture")

    assert len(result) == 5
    assert all(len(item["excerpt"]) <= 1200 for item in result)
    assert all(item["end_line"] <= 30 for item in result)


def test_empty_repository():
    assert select_overview_sources([], "architecture") == []
