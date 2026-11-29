from backend.analysis.python_analyzer import analyze_python


def test_empty_source():
    result = analyze_python("")
    assert result.status == "completed"
    assert result.functions == 0
    assert result.classes == 0


def test_simple_function():
    result = analyze_python("def hello():\n    return 1\n")
    assert result.functions == 1
    assert result.symbols[0].name == "hello"
    assert result.symbols[0].complexity == 1


def test_class_and_method():
    result = analyze_python("class Service:\n    def run(self):\n        return True\n")
    assert result.classes == 1
    assert result.functions == 1
    assert result.symbols[1].qualified_name == "Service.run"


def test_async_function():
    result = analyze_python("async def fetch():\n    return None\n")
    assert result.functions == 1
    assert result.async_functions == 1
    assert result.symbols[0].kind == "async_function"


def test_nested_function():
    result = analyze_python(
        "def outer():\n"
        "    def inner():\n"
        "        if True:\n"
        "            return 1\n"
        "    return inner()\n"
    )
    assert result.functions == 2
    assert result.symbols[0].complexity == 1
    assert result.symbols[1].complexity == 2
    assert result.symbols[1].qualified_name == "outer.inner"


def test_imports():
    result = analyze_python(
        "import os\nimport pandas as pd\nfrom pathlib import Path\n"
    )
    assert len(result.imports) == 3
    assert result.imports[1].alias == "pd"
    assert result.imports[2].module == "pathlib"
    assert result.imports[2].name == "Path"


def test_relative_import():
    result = analyze_python("from ..services import client\n")
    assert result.imports[0].level == 2
    assert result.imports[0].module == "services"


def test_conditional_complexity():
    result = analyze_python(
        "def check(x):\n"
        "    if x > 0 and x < 10:\n"
        "        return True\n"
        "    return False\n"
    )
    assert result.symbols[0].complexity == 3


def test_loop_complexity():
    result = analyze_python(
        "def run(items):\n"
        "    for item in items:\n"
        "        if item:\n"
        "            print(item)\n"
    )
    assert result.symbols[0].complexity == 3


def test_exception_complexity():
    result = analyze_python(
        "def run():\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception:\n"
        "        return 0\n"
    )
    assert result.symbols[0].complexity == 2


def test_comprehension_complexity():
    result = analyze_python("def run(items):\n    return [x for x in items if x]\n")
    assert result.symbols[0].complexity == 3


def test_syntax_error():
    result = analyze_python("def invalid(")
    assert result.status == "syntax_error"
    assert result.syntax_error["line"] == 1


def test_source_never_executed():
    result = analyze_python("raise RuntimeError('must not execute')")
    assert result.status == "completed"


def test_large_source_rejected():
    result = analyze_python("#" * (512 * 1024 + 1))
    assert result.status == "limit_exceeded"


def test_symbol_line_references():
    result = analyze_python("\n\ndef run():\n    return 1\n")
    assert result.symbols[0].line == 3
    assert result.symbols[0].end_line == 4


def test_match_complexity():
    result = analyze_python(
        "def run(x):\n"
        "    match x:\n"
        "        case 1:\n"
        "            return True\n"
        "        case _:\n"
        "            return False\n"
    )
    assert result.symbols[0].complexity == 2
