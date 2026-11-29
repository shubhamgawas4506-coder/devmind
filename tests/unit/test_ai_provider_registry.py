import json

import pytest
from pydantic import ValidationError

from backend.ai.providers.contracts import GenerationRequest
from backend.ai.providers.registry import (
    generation_candidates,
    public_provider_statuses,
)
from backend.core.config import Settings


def configuration(**overrides):
    defaults = {
        "secret_key": "x" * 40,
        "ai_provider": "auto",
        "gemini_api_key": "",
        "gemini_model": "",
        "mistral_api_key": "",
        "mistral_model": "",
        "groq_api_key": "",
        "groq_model": "",
        "groq_enabled": False,
        "openai_enabled": False,
        "hf_enabled": False,
        "hf_token": "",
        "ollama_enabled": False,
    }

    defaults.update(overrides)

    return Settings(_env_file=None, **defaults)


def test_six_provider_registry():
    providers = public_provider_statuses(configuration())

    assert len(providers) == 6
    assert len({item["id"] for item in providers}) == 6


def test_unconfigured_providers():
    assert generation_candidates(configuration()) == []


def test_groq_configuration():
    config = configuration(
        groq_enabled=True,
        groq_api_key="test-credential",
        groq_model="test-model",
    )

    assert generation_candidates(config) == ["groq"]


def test_openai_uses_groq_credentials():
    config = configuration(
        openai_enabled=True,
        groq_api_key="test-credential",
    )

    assert generation_candidates(config) == ["openai"]


def test_no_credentials_in_public_status():
    config = configuration(
        groq_api_key="private-groq-value",
        gemini_api_key="private-gemini-value",
        mistral_api_key="private-mistral-value",
        hf_token="private-hf-value",
    )

    payload = json.dumps(public_provider_statuses(config))

    assert "private-" not in payload


def test_configuration_is_not_connectivity():
    config = configuration(
        groq_enabled=True,
        groq_api_key="test-key",
        groq_model="test-model",
    )

    provider = next(
        item for item in public_provider_statuses(config) if item["id"] == "groq"
    )

    assert provider["status"] == "not_verified"


def test_huggingface_not_generation_candidate():
    config = configuration(
        hf_enabled=True,
        hf_token="test-key",
    )

    assert generation_candidates(config) == []


def test_ollama_disabled_by_default():
    assert "ollama" not in generation_candidates(configuration())


def test_explicit_provider_selection():
    config = configuration(
        ai_provider="gemini",
        gemini_api_key="test-key",
        gemini_model="test-model",
        groq_enabled=True,
        groq_api_key="test-key",
        groq_model="test-model",
    )

    assert generation_candidates(config) == ["gemini"]


def test_static_mode_disables_generation():
    config = configuration(
        ai_provider="static",
        ollama_enabled=True,
    )

    assert generation_candidates(config) == []


def test_auto_priority():
    config = configuration(
        groq_enabled=True,
        groq_api_key="test-key",
        groq_model="test-model",
        gemini_api_key="test-key",
        gemini_model="test-model",
        ollama_enabled=True,
    )

    assert generation_candidates(config) == ["groq", "gemini", "ollama"]


def test_generation_request_validation():
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="")


def test_generation_output_limit():
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="test", max_tokens=100000)


def test_generation_temperature_limit():
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="test", temperature=5)


def test_generation_unknown_fields_rejected():
    with pytest.raises(ValidationError):
        GenerationRequest(prompt="test", api_key="secret")
