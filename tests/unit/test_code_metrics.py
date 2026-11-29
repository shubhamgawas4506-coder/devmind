from backend.analysis.code_metrics import analyze_code_metrics


def test_empty_source():
    result = analyze_code_metrics("")
    assert result.status == "completed"
    assert result.total_lines == 0
    assert result.average_complexity is None
    assert result.documentation_coverage is None


def test_line_counts():
    result = analyze_code_metrics("# comment\n\nx = 1\n")
    assert result.total_lines == 3
    assert result.code_lines == 1
    assert result.comment_lines == 1
    assert result.blank_lines == 1


def test_inline_comment():
    result = analyze_code_metrics("x = 1 # comment\n")
    assert result.code_lines == 1
    assert result.comment_lines == 1


def test_comment_inside_string():
    result = analyze_code_metrics('x = "# not a comment"\n')
    assert result.comment_lines == 0
    assert result.code_lines == 1


def test_comment_density():
    result = analyze_code_metrics("# comment\nx = 1\n")
    assert result.comment_density == 50.0


def test_function_metrics():
    result = analyze_code_metrics("def run(a, b):\n    return a + b\n")
    metric = result.function_metrics[0]
    assert metric.name == "run"
    assert metric.parameters == 2
    assert metric.length == 2
    assert metric.complexity == 1


def test_all_parameter_types():
    result = analyze_code_metrics("def run(a, /, b, *args, c, **kwargs):\n    pass\n")
    assert result.function_metrics[0].parameters == 5


def test_async_function():
    result = analyze_code_metrics("async def run():\n    pass\n")
    assert result.functions == 1


def test_qualified_method_name():
    result = analyze_code_metrics("class Service:\n    def run(self):\n        pass\n")
    assert result.classes == 1
    assert result.function_metrics[0].name == "Service.run"


def test_documented_function():
    result = analyze_code_metrics('def run():\n    """Run task."""\n    pass\n')
    assert result.documentation_coverage == 100.0


def test_partial_documentation():
    result = analyze_code_metrics(
        'def first():\n    """Documented."""\n    pass\ndef second():\n    pass\n'
    )
    assert result.documentation_coverage == 50.0


def test_average_complexity():
    result = analyze_code_metrics(
        "def first():\n    pass\ndef second(x):\n    if x:\n        return 1\n"
    )
    assert result.average_complexity == 1.5
    assert result.maximum_complexity == 2


def test_nesting_depth():
    result = analyze_code_metrics(
        "def run(x):\n"
        "    if x:\n"
        "        for item in x:\n"
        "            if item:\n"
        "                pass\n"
    )
    assert result.function_metrics[0].nesting_depth == 3


def test_nested_function_isolation():
    result = analyze_code_metrics(
        "def outer():\n    def inner(x):\n        if x:\n            pass\n"
    )
    assert result.function_metrics[0].nesting_depth == 0
    assert result.function_metrics[1].nesting_depth == 1


def test_high_complexity_indicator():
    source = "def run(x):\n" + ("    if x:\n        pass\n" * 11)
    result = analyze_code_metrics(source)
    assert any(item.code == "HIGH_COMPLEXITY" for item in result.indicators)


def test_long_function_indicator():
    source = "def run():\n" + "    pass\n" * 51
    result = analyze_code_metrics(source)
    assert any(item.code == "LONG_FUNCTION" for item in result.indicators)


def test_parameter_indicator():
    result = analyze_code_metrics("def run(a,b,c,d,e,f):\n    pass\n")
    assert any(item.code == "TOO_MANY_PARAMETERS" for item in result.indicators)


def test_deep_nesting_indicator():
    result = analyze_code_metrics(
        "def run(x):\n"
        "    if x:\n"
        "        if x:\n"
        "            if x:\n"
        "                if x:\n"
        "                    pass\n"
    )
    assert any(item.code == "DEEP_NESTING" for item in result.indicators)


def test_simple_function_has_no_indicators():
    result = analyze_code_metrics("def run():\n    return 1\n")
    assert result.indicators == []


def test_invalid_source():
    result = analyze_code_metrics("def invalid(")
    assert result.status == "syntax_error"
    assert result.function_metrics == []


def test_large_source():
    result = analyze_code_metrics("#" * (512 * 1024 + 1))
    assert result.status == "limit_exceeded"


def test_source_never_executed():
    result = analyze_code_metrics("raise RuntimeError('do not execute')")
    assert result.status == "completed"


def test_indicator_evidence():
    result = analyze_code_metrics("def run(a,b,c,d,e,f):\n    pass\n")
    indicator = result.indicators[0]
    assert indicator.line == 1
    assert indicator.measured == 6
    assert indicator.threshold == 5
