import pytest

from backend.api.v1.patch_tools import validate_change


def test_valid_python_patch():
    result = validate_change("app.py", "x = 1\n", "x = 2\n")
    assert result["validation"] == "passed"
    assert result["changed"]
    assert result["added"] == 1
    assert result["removed"] == 1
    assert result["executed"] is False
    assert result["applied"] is False


def test_invalid_python():
    result = validate_change("app.py", "", "def invalid(")
    assert result["validation"] == "failed"


def test_non_python():
    result = validate_change("app.js", "let x = 1;", "let x = 2;")
    assert result["validation"] == "not_supported"


def test_no_change():
    result = validate_change("app.py", "x = 1\n", "x = 1\n")
    assert not result["changed"]


def test_no_execution():
    result = validate_change("app.py", "", "raise RuntimeError('never run')")
    assert result["validation"] == "passed"
    assert not result["executed"]


def test_size_limit():
    with pytest.raises(ValueError):
        validate_change("app.py", "", "x" * 60001)


def test_invalid_path():
    with pytest.raises(ValueError):
        validate_change("bad\npath.py", "", "x = 1")


def test_null_byte():
    with pytest.raises(ValueError):
        validate_change("app.py", "", "\x00")


def test_missing_final_newline():
    result = validate_change("app.py", "x = 1", "x = 2")
    assert "\\ No newline at end of file" in result["diff"]


def test_selective_change_blocks():
    result = validate_change(
        "app.py",
        "a = 1\nb = 2\nc = 3\n",
        "a = 4\nb = 2\nc = 5\n",
    )

    assert len(result["blocks"]) == 2
    assert result["blocks"][0]["before"] == "a = 1\n"
    assert result["blocks"][0]["after"] == "a = 4\n"
