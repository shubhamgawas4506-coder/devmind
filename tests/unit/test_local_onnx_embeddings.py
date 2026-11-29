import json
import math
from types import SimpleNamespace

import pytest

from backend.ai.providers import local_embeddings as local
from backend.ai.providers.contracts import ProviderError
from backend.ai.providers.embeddings import (
    EmbeddingRequest,
    embed_configured,
)
from backend.ai.providers.registry import provider_statuses
from backend.core.config import Settings


@pytest.fixture
def config(tmp_path):
    (tmp_path / "model.onnx").write_bytes(b"test")
    (tmp_path / "tokenizer.json").write_text("{}")

    return Settings(
        _env_file=None,
        secret_key="x" * 40,
        hf_local_enabled=True,
        hf_local_model_dir=tmp_path,
    )


def test_local_registry(config):
    entry = next(p for p in provider_statuses(config) if p.id == "huggingface")

    assert entry.type == "local"
    assert entry.configured
    assert entry.enabled
    assert entry.status == "not_verified"


def test_local_disabled(config):
    config.hf_local_enabled = False

    with pytest.raises(ProviderError, match="provider_disabled"):
        local.embed_local(
            EmbeddingRequest(texts=["test"]),
            config,
        )


def test_missing_model(config):
    (config.hf_local_model_dir / "model.onnx").unlink()

    with pytest.raises(ProviderError, match="provider_not_configured"):
        local.embed_local(
            EmbeddingRequest(texts=["test"]),
            config,
        )


def test_low_memory(config, monkeypatch):
    monkeypatch.setattr(local, "available_ram_mb", lambda: 100)

    with pytest.raises(ProviderError, match="insufficient_memory"):
        local.embed_local(
            EmbeddingRequest(texts=["test"]),
            config,
        )


def test_empty_input(config):
    with pytest.raises(ProviderError, match="empty_input"):
        local.embed_local(
            EmbeddingRequest(texts=["   "]),
            config,
        )


def test_input_limit(config):
    with pytest.raises(ProviderError, match="input_limit_exceeded"):
        local.embed_local(
            EmbeddingRequest(texts=["a" * 2001]),
            config,
        )


def test_no_implicit_cloud(config):
    config.hf_local_enabled = False

    with pytest.raises(ProviderError, match="cloud_consent_required"):
        embed_configured(
            EmbeddingRequest(texts=["test"]),
            config,
        )


def test_success(config, monkeypatch):
    monkeypatch.setattr(local, "available_ram_mb", lambda: 2000)

    def worker(*args, **kwargs):
        assert kwargs["shell"] is False
        assert kwargs["timeout"] == 120

        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps([[2.0] * 384]).encode(),
        )

    monkeypatch.setattr(local.subprocess, "run", worker)

    result = embed_configured(
        EmbeddingRequest(texts=["test"]),
        config,
    )

    assert result.dimensions == 384
    assert len(result.vectors) == 1
    assert math.isclose(
        sum(v * v for v in result.vectors[0]),
        1.0,
    )


def test_invalid_dimensions(config, monkeypatch):
    monkeypatch.setattr(local, "available_ram_mb", lambda: 2000)

    monkeypatch.setattr(
        local.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=0,
            stdout=b"[[1,2]]",
        ),
    )

    with pytest.raises(ProviderError, match="dimension_mismatch"):
        local.embed_local(
            EmbeddingRequest(texts=["test"]),
            config,
        )


def test_worker_failure(config, monkeypatch):
    monkeypatch.setattr(local, "available_ram_mb", lambda: 2000)

    monkeypatch.setattr(
        local.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=1,
            stdout=b"",
        ),
    )

    with pytest.raises(ProviderError, match="local_inference_failed"):
        local.embed_local(
            EmbeddingRequest(texts=["test"]),
            config,
        )
