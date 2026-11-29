from backend.ai.retrieval.chunking import (
    MAX_CHUNK_CHARS,
    MAX_CHUNKS_PER_FILE,
    MAX_FILE_BYTES,
    chunk_source,
    detect_language,
)


def test_language_detection():
    assert detect_language("main.py") == "python"
    assert detect_language("app.ts") == "typescript"
    assert detect_language("index.html") == "html"
    assert detect_language("README.md") == "markdown"


def test_empty_source():
    result = chunk_source("empty.py", "")
    assert result.strategy == "empty"
    assert result.chunks == ()


def test_python_function():
    result = chunk_source(
        "main.py",
        "def add(a, b):\n    return a + b\n",
    )

    assert result.strategy == "python_ast"

    chunk = result.chunks[0]

    assert chunk.kind == "function"
    assert chunk.symbol == "add"
    assert chunk.start_line == 1
    assert chunk.end_line == 2


def test_python_class_and_method():
    result = chunk_source(
        "service.py",
        "class Service:\n    def execute(self):\n        return True\n",
    )

    symbols = {chunk.symbol: chunk.kind for chunk in result.chunks}

    assert symbols["Service"] == "class"
    assert symbols["Service.execute"] == "method"


def test_async_function():
    result = chunk_source(
        "api.py",
        "async def endpoint():\n    return {'ok': True}\n",
    )

    assert result.chunks[0].kind == "async_function"


def test_async_method():
    result = chunk_source(
        "api.py",
        "class API:\n    async def endpoint(self):\n        return True\n",
    )

    assert any(chunk.kind == "async_method" for chunk in result.chunks)


def test_nested_functions():
    result = chunk_source(
        "nested.py",
        "def outer():\n    def inner():\n        return 1\n    return inner()\n",
    )

    assert any(chunk.symbol == "outer.inner" for chunk in result.chunks)


def test_decorator_included():
    result = chunk_source(
        "api.py",
        "@router.get('/health')\ndef health():\n    return True\n",
    )

    chunk = result.chunks[0]

    assert chunk.start_line == 1
    assert chunk.content.startswith("@router.get")


def test_module_context_preserved():
    result = chunk_source(
        "main.py",
        "import os\nVALUE = 5\n\ndef calculate():\n    return VALUE\n",
    )

    assert any(
        chunk.kind == "module" and "import os" in chunk.content
        for chunk in result.chunks
    )


def test_invalid_python_fallback():
    result = chunk_source(
        "broken.py",
        "def broken(:\n    return 1",
    )

    assert result.strategy == "syntax_fallback"
    assert result.chunks


def test_javascript_fallback():
    result = chunk_source(
        "app.js",
        "function hello() {\n    return 'hello';\n}",
    )

    assert result.strategy == "window"
    assert result.chunks[0].language == "javascript"


def test_stable_chunk_ids():
    source = "def hello():\n    return 1"

    first = chunk_source("main.py", source)
    second = chunk_source("main.py", source)

    assert first == second


def test_content_changes_chunk_id():
    first = chunk_source("main.py", "x = 1")
    second = chunk_source("main.py", "x = 2")

    assert first.chunks[0].chunk_id != second.chunks[0].chunk_id


def test_path_changes_chunk_id():
    first = chunk_source("a.py", "x = 1")
    second = chunk_source("b.py", "x = 1")

    assert first.chunks[0].chunk_id != second.chunks[0].chunk_id


def test_line_references_are_accurate():
    source = "\n".join(f"value_{i} = {i}" for i in range(200))

    lines = source.splitlines()

    result = chunk_source("main.py", source)

    for chunk in result.chunks:
        expected = "\n".join(lines[chunk.start_line - 1 : chunk.end_line])

        assert chunk.content == expected


def test_long_line_is_bounded():
    result = chunk_source(
        "large.txt",
        "x" * (MAX_CHUNK_CHARS * 2),
    )

    assert result.truncated

    assert all(len(chunk.content) <= MAX_CHUNK_CHARS for chunk in result.chunks)


def test_chunk_count_is_bounded():
    source = "\n".join(
        f"def function_{i}():\n    return {i}" for i in range(MAX_CHUNKS_PER_FILE + 20)
    )

    result = chunk_source("large.py", source)

    assert len(result.chunks) <= MAX_CHUNKS_PER_FILE
    assert result.truncated


def test_file_size_is_bounded():
    result = chunk_source(
        "large.txt",
        "a" * (MAX_FILE_BYTES + 100),
    )

    assert result.truncated


def test_unicode_source():
    result = chunk_source(
        "unicode.py",
        "message = 'caf\u00e9'",
    )

    assert "caf\u00e9" in result.chunks[0].content


def test_source_is_not_executed(tmp_path):
    target = tmp_path / "executed.txt"

    source = f"open({str(target)!r}, 'w').write('executed')"

    result = chunk_source("untrusted.py", source)

    assert result.chunks
    assert not target.exists()
