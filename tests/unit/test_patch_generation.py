import json

import pytest
from fastapi import HTTPException

from backend.services.patch_generation import (
    PatchGenerationInput,
    build_prompt,
    generate_patch,
    parse_generated_patch,
)


def test_cloud_consent_required():
    payload = PatchGenerationInput(instruction="Improve validation")

    with pytest.raises(HTTPException) as exc:
        generate_patch("app.py", "x = 1", payload, lambda: None)

    assert exc.value.status_code == 403


def test_prompt_contains_exact_source():
    result = json.loads(build_prompt("app.py", "x = 1\n", "Change x to 2"))

    assert result["original"] == "x = 1\n"


def test_context_limit():
    with pytest.raises(HTTPException):
        build_prompt("app.py", "x" * 10000, "Improve code")


def test_sensitive_source_blocked():
    with pytest.raises(HTTPException):
        build_prompt(
            "app.py",
            'password = "example-secret"',
            "Improve code",
        )


def test_valid_response():
    result = parse_generated_patch('{"modified":"x = 2","explanation":"Updated value"}')

    assert result.modified == "x = 2"


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"modified":"x = 2"}',
        '{"modified":"x = 2","explanation":"ok","extra":true}',
        '{"modified":123,"explanation":"ok"}',
    ],
)
def test_invalid_response(text):
    with pytest.raises(HTTPException):
        parse_generated_patch(text)
