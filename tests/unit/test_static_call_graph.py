from backend.analysis.call_graph import (
    analyze_calls,
    callees,
    callers,
)


def code(*lines):
    return chr(10).join(lines)


def test_direct_call():
    graph = analyze_calls(
        code(
            "def helper():",
            "    return 1",
            "def main():",
            "    return helper()",
        )
    )

    assert graph.status == "completed"
    assert len(graph.edges) == 1
    assert graph.edges[0].source == "main"
    assert graph.edges[0].target == "helper"
    assert graph.edges[0].line == 4


def test_multiple_calls():
    graph = analyze_calls(
        code(
            "def a(): pass",
            "def b(): pass",
            "def main():",
            "    a()",
            "    b()",
        )
    )

    assert len(graph.edges) == 2


def test_callers():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "def a(): helper()",
            "def b(): helper()",
        )
    )

    assert len(callers(graph, "helper")) == 2


def test_callees():
    graph = analyze_calls(
        code(
            "def a(): pass",
            "def b(): pass",
            "def main():",
            "    a()",
            "    b()",
        )
    )

    assert len(callees(graph, "main")) == 2


def test_recursive_call():
    graph = analyze_calls("def recursive(): recursive()")

    assert graph.edges[0].source == "recursive"
    assert graph.edges[0].target == "recursive"


def test_mutual_recursion():
    graph = analyze_calls(
        code(
            "def a(): b()",
            "def b(): a()",
        )
    )

    assert len(graph.edges) == 2


def test_async_call():
    graph = analyze_calls(
        code(
            "async def helper(): pass",
            "async def main():",
            "    await helper()",
        )
    )

    assert len(graph.edges) == 1


def test_external_call():
    graph = analyze_calls("def main(): print(1)")

    assert not graph.edges
    assert graph.unresolved_calls == 1


def test_attribute_call_unresolved():
    graph = analyze_calls("def main(): service.run()")

    assert not graph.edges
    assert graph.unresolved_calls == 1


def test_parameter_shadowing():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "def main(helper): helper()",
        )
    )

    assert not graph.edges


def test_local_shadowing():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "def main():",
            "    helper = lambda: 1",
            "    helper()",
        )
    )

    assert not graph.edges


def test_global_shadowing():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "helper = other",
            "def main(): helper()",
        )
    )

    assert not graph.edges


def test_import_shadowing():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "from external import helper",
            "def main(): helper()",
        )
    )

    assert not graph.edges


def test_duplicate_definition():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "def helper(): pass",
            "def main(): helper()",
        )
    )

    assert not graph.edges


def test_nested_function_not_attributed():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "def main():",
            "    def nested():",
            "        helper()",
        )
    )

    assert not graph.edges


def test_lambda_not_attributed():
    graph = analyze_calls(
        code(
            "def helper(): pass",
            "def main():",
            "    callback = lambda: helper()",
        )
    )

    assert not graph.edges


def test_invalid_source():
    assert analyze_calls("def invalid(").status == "unsupported_source"


def test_empty_source():
    graph = analyze_calls("")

    assert graph.status == "completed"
    assert not graph.edges


def test_source_limit():
    graph = analyze_calls("x" * (512 * 1024 + 1))

    assert graph.status == "source_limit"
    assert graph.truncated


def test_deterministic_results():
    source = code(
        "def a(): pass",
        "def main(): a()",
    )

    assert analyze_calls(source) == analyze_calls(source)


def test_relationship_label():
    graph = analyze_calls(
        code(
            "def a(): pass",
            "def b(): a()",
        )
    )

    assert graph.edges[0].relationship == ("static_call_candidate")


def test_same_line_duplicate():
    graph = analyze_calls(
        code(
            "def a(): pass",
            "def main(): a(); a()",
        )
    )

    assert len(graph.edges) == 1
