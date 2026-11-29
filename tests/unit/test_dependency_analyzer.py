import pytest

from backend.analysis.dependency_analyzer import (
    analyze_dependencies,
    strongly_connected_components,
)


def test_empty_repository():
    graph = analyze_dependencies({})
    assert graph.nodes == []
    assert graph.edges == []


def test_internal_dependency():
    graph = analyze_dependencies(
        {
            "main.py": "import helper",
            "helper.py": "pass",
        }
    )

    assert len(graph.edges) == 1
    assert graph.edges[0].source == "main.py"
    assert graph.edges[0].target == "helper.py"


def test_standard_library():
    graph = analyze_dependencies(
        {
            "main.py": "import os\nfrom pathlib import Path",
        }
    )

    assert all(item.category == "standard_library" for item in graph.imports)

    assert graph.external_packages == []


def test_external_dependencies():
    graph = analyze_dependencies(
        {
            "main.py": "import pandas\nimport pandas.core",
        }
    )

    assert graph.external_packages == ["pandas"]


def test_relative_import():
    graph = analyze_dependencies(
        {
            "app/main.py": "from . import helper",
            "app/helper.py": "pass",
        }
    )

    assert graph.edges[0].target == "app/helper.py"


def test_parent_relative_import():
    graph = analyze_dependencies(
        {
            "app/api/main.py": "from .. import config",
            "app/config.py": "pass",
        }
    )

    assert graph.edges[0].target == "app/config.py"


def test_package_initializer():
    graph = analyze_dependencies(
        {
            "app/__init__.py": "from . import config",
            "app/config.py": "pass",
        }
    )

    assert graph.edges[0].target == "app/config.py"


def test_package_import():
    graph = analyze_dependencies(
        {
            "main.py": "import app",
            "app/__init__.py": "pass",
        }
    )

    assert graph.edges[0].target == "app/__init__.py"


def test_source_root():
    graph = analyze_dependencies(
        {
            "src/app/main.py": "from app import config",
            "src/app/config.py": "pass",
            "scripts/setup.py": "pass",
        },
        source_root="src",
    )

    assert len(graph.nodes) == 2
    assert graph.edges[0].target == "src/app/config.py"


def test_circular_dependency():
    graph = analyze_dependencies(
        {
            "a.py": "import b",
            "b.py": "import c",
            "c.py": "import a",
        }
    )

    assert graph.cycles == [["a.py", "b.py", "c.py"]]


def test_no_cycle():
    graph = analyze_dependencies(
        {
            "a.py": "import b",
            "b.py": "import c",
            "c.py": "pass",
        }
    )

    assert graph.cycles == []


def test_self_import():
    graph = analyze_dependencies(
        {
            "a.py": "import a",
        }
    )

    assert graph.cycles == [["a.py"]]


def test_fan_in_and_fan_out():
    graph = analyze_dependencies(
        {
            "a.py": "import c",
            "b.py": "import c",
            "c.py": "pass",
        }
    )

    nodes = {node.path: node for node in graph.nodes}

    assert nodes["c.py"].fan_in == 2
    assert nodes["a.py"].fan_out == 1


def test_repeated_imports():
    graph = analyze_dependencies(
        {
            "a.py": "import b\nimport b",
            "b.py": "pass",
        }
    )

    node = next(node for node in graph.nodes if node.path == "a.py")

    assert node.fan_out == 1
    assert len(graph.edges) == 2


def test_ambiguous_module():
    graph = analyze_dependencies(
        {
            "main.py": "import app",
            "app.py": "pass",
            "app/__init__.py": "pass",
        }
    )

    assert graph.ambiguous_modules == ["app"]
    assert graph.edges == []
    assert graph.imports[0].category == "ambiguous"


def test_unresolved_relative_import():
    graph = analyze_dependencies(
        {
            "app/main.py": "from .missing import run",
        }
    )

    assert graph.imports[0].category == "unresolved_relative"


def test_unresolved_internal_import():
    graph = analyze_dependencies(
        {
            "main.py": "import app.missing",
            "app/config.py": "pass",
        }
    )

    assert graph.imports[0].category == "unresolved_internal"


def test_invalid_python():
    graph = analyze_dependencies(
        {
            "broken.py": "def invalid(",
        }
    )

    assert graph.nodes[0].status == "syntax_error"
    assert graph.edges == []


def test_non_python_files_ignored():
    graph = analyze_dependencies(
        {
            "README.md": "# Documentation",
            "index.js": "import x from 'x'",
            "main.py": "pass",
        }
    )

    assert len(graph.nodes) == 1


def test_source_not_executed():
    graph = analyze_dependencies(
        {
            "main.py": "raise RuntimeError('never execute')",
        }
    )

    assert graph.nodes[0].status == "completed"


def test_unsafe_path_rejected():
    with pytest.raises(ValueError):
        analyze_dependencies(
            {
                "../main.py": "pass",
            }
        )


def test_file_limit():
    with pytest.raises(ValueError):
        analyze_dependencies({f"module_{i}.py": "pass" for i in range(1501)})


def test_source_size_limit():
    with pytest.raises(ValueError):
        analyze_dependencies(
            {
                "main.py": "#" * (8 * 1024 * 1024 + 1),
            }
        )


def test_long_graph_without_recursion():
    adjacency = {str(i): {str(i + 1)} for i in range(1499)}

    adjacency["1499"] = set()

    assert strongly_connected_components(adjacency) == []


def test_multiple_independent_cycles():
    graph = analyze_dependencies(
        {
            "a.py": "import b",
            "b.py": "import a",
            "c.py": "import d",
            "d.py": "import c",
        }
    )

    assert graph.cycles == [
        ["a.py", "b.py"],
        ["c.py", "d.py"],
    ]


def test_import_line_reference():
    graph = analyze_dependencies(
        {
            "main.py": "\n\nimport helper",
            "helper.py": "pass",
        }
    )

    assert graph.edges[0].line == 3


def test_local_module_shadows_standard_library():
    graph = analyze_dependencies(
        {
            "main.py": "import json",
            "json.py": "pass",
        }
    )

    assert graph.imports[0].category == "internal"


def test_case_insensitive_duplicate_paths():
    with pytest.raises(ValueError):
        analyze_dependencies(
            {
                "Main.py": "pass",
                "main.py": "pass",
            }
        )
