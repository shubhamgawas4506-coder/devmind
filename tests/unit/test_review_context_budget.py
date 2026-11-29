"""Regression tests for balanced review context allocation."""

from backend.analysis.ai_review import (
    MAX_CONTEXT_BYTES,
    MAX_WINDOWS,
    build_windows,
    encode_prompt,
)


def test_graph_context_survives_static_window_pressure():
    sources = {
        f"module_{i}.py": ("value = '" + "x" * 100 + "'\n") * 30 for i in range(8)
    }

    sources["related.py"] = (
        "value = 1\n" * 100 + "def related_function():\n" + "    return 42\n"
    )

    static = {
        "summary": {},
        "findings": [
            {
                "path": f"module_{i}.py",
                "start_line": 10,
            }
            for i in range(8)
        ],
    }

    retrieved = [
        {
            "path": "related.py",
            "start_line": 101,
            "end_line": 102,
            "context_kind": "graph",
        }
    ]

    windows = build_windows(
        sources,
        static,
        "repository",
        retrieved=retrieved,
    )

    assert any(
        item["path"] == "related.py"
        and item["start_line"] == 101
        and item["end_line"] == 102
        for item in windows
    )

    assert any(item["path"].startswith("module_") for item in windows)

    assert len(windows) <= MAX_WINDOWS
    assert len(encode_prompt(windows).encode("utf-8")) <= MAX_CONTEXT_BYTES


def test_graph_priority_cannot_bypass_source_screening():
    sources = {
        "main.py": "value = 1\n",
        "unsafe.py": 'password = "synthetic-test-secret"\n',
    }

    retrieved = [
        {
            "path": "unsafe.py",
            "start_line": 1,
            "end_line": 1,
            "context_kind": "graph",
        }
    ]

    windows = build_windows(
        sources,
        {"summary": {}, "findings": []},
        "repository",
        retrieved=retrieved,
    )

    assert {item["path"] for item in windows} == {"main.py"}


def test_graph_priority_cannot_bypass_diff_scope():
    sources = {
        "main.py": "a = 1\nb = 2\n",
        "related.py": "value = 42\n",
    }

    retrieved = [
        {
            "path": "related.py",
            "start_line": 1,
            "end_line": 1,
            "context_kind": "graph",
        }
    ]

    windows = build_windows(
        sources,
        {
            "summary": {
                "diff_ranges": {"main.py": [[2, 2]]},
            },
            "findings": [],
        },
        "diff",
        retrieved=retrieved,
    )

    assert len(windows) == 1
    assert windows[0]["path"] == "main.py"
    assert windows[0]["start_line"] == 2
    assert windows[0]["end_line"] == 2
