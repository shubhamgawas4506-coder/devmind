from backend.ai.retrieval.lite import retrieve


def test_relevant_code():
    result = retrieve(
        "authentication password",
        [
            ("auth.py", "def authentication(password):\n    return password"),
            ("math.py", "def add(a, b):\n    return a + b"),
        ],
    )

    assert result
    assert result[0]["path"] == "auth.py"
    assert result[0]["start_line"] == 1


def test_empty_repository():
    assert retrieve("authentication", []) == []


def test_no_invented_matches():
    assert retrieve("database", [("math.py", "print(1)")]) == []


def test_result_limit():
    sources = [(f"file{i}.py", "authentication password") for i in range(20)]

    assert len(retrieve("authentication", sources)) == 5
