"""Regression tests for repository source layouts."""

from backend.analysis.orchestrator import (
    analyze_repository,
    infer_source_root,
)


def test_github_wrapper_root():
    paths = [
        "owner-project-a123456/main.py",
        "owner-project-a123456/helper.py",
    ]

    assert infer_source_root(paths) == "owner-project-a123456"


def test_github_wrapper_with_src():
    paths = [
        "owner-project-a123456/src/example/main.py",
        "owner-project-a123456/tests/test_main.py",
        "owner-project-a123456/docs/conf.py",
    ]

    assert infer_source_root(paths) == "owner-project-a123456/src"


def test_mixed_src_layout():
    paths = [
        "src/example/main.py",
        "tests/test_main.py",
        "docs/conf.py",
    ]

    assert infer_source_root(paths) == "src"


def test_flat_repository_unchanged():
    assert infer_source_root(["main.py", "helper.py"]) == ""


def test_valid_package_not_removed():
    paths = ["example/main.py", "example/helper.py"]

    assert infer_source_root(paths) == ""


def test_wrapped_flat_import():
    prefix = "owner-project-a123456/"

    result = analyze_repository(
        {
            prefix + "main.py": "import helper",
            prefix + "helper.py": "value = 1",
        }
    )

    assert result["summary"]["dependency_nodes"] == 2
    assert result["summary"]["dependency_edges"] >= 1

    edges = result["architecture"]["edges"]

    assert any(
        edge["source"] == prefix + "main.py" and edge["target"] == prefix + "helper.py"
        for edge in edges
    )


def test_wrapped_src_relative_import():
    prefix = "owner-project-a123456/"

    result = analyze_repository(
        {
            prefix + "src/example/__init__.py": "",
            prefix + "src/example/main.py": "from .helper import value",
            prefix + "src/example/helper.py": "value = 1",
            prefix + "tests/test_main.py": "import example.main",
            prefix + "docs/conf.py": "project = 'example'",
        }
    )

    assert result["summary"]["dependency_nodes"] == 5

    edges = result["architecture"]["edges"]

    assert any(
        edge["source"] == prefix + "src/example/main.py"
        and edge["target"] == prefix + "src/example/helper.py"
        for edge in edges
    )

    assert any(
        edge["source"] == prefix + "tests/test_main.py"
        and edge["target"] == prefix + "src/example/main.py"
        for edge in edges
    )


def test_unwrapped_mixed_src_import():
    result = analyze_repository(
        {
            "src/example/main.py": "from .helper import value",
            "src/example/helper.py": "value = 1",
            "tests/test_main.py": "import example.main",
        }
    )

    assert result["summary"]["dependency_nodes"] == 3
    assert result["summary"]["dependency_edges"] >= 2


def test_wrapped_external_import():
    result = analyze_repository(
        {
            "owner-project-a123456/src/example/main.py": "import requests",
            "owner-project-a123456/tests/test_main.py": "import example.main",
        }
    )

    assert "requests" in result["architecture"]["external_packages"]


def test_wrapped_circular_dependencies():
    prefix = "owner-project-a123456/src/example/"

    result = analyze_repository(
        {
            prefix + "first.py": "from . import second",
            prefix + "second.py": "from . import first",
        }
    )

    assert result["summary"]["circular_dependency_groups"] >= 1


def test_original_paths_preserved():
    path = "owner-project-a123456/src/example/main.py"

    result = analyze_repository({path: "value = 1"})

    assert result["files"][0]["path"] == path
    assert result["architecture"]["nodes"][0]["path"] == path


def test_explicit_source_root_remains_strict():
    from backend.analysis.dependency_analyzer import analyze_dependencies

    sources = {
        "src/example/main.py": "from .helper import value",
        "src/example/helper.py": "value = 1",
        "tests/test_main.py": "import example.main",
    }

    graph = analyze_dependencies(sources, source_root="src")

    assert len(graph.nodes) == 2
    assert len(graph.edges) == 1
    assert all(node.path.startswith("src/") for node in graph.nodes)


def test_mixed_layout_requires_explicit_opt_in():
    from backend.analysis.dependency_analyzer import analyze_dependencies

    sources = {
        "src/example/main.py": "from .helper import value",
        "src/example/helper.py": "value = 1",
        "tests/test_main.py": "import example.main",
    }

    graph = analyze_dependencies(
        sources,
        source_root="src",
        mixed_layout=True,
    )

    assert len(graph.nodes) == 3
    assert len(graph.edges) == 2
