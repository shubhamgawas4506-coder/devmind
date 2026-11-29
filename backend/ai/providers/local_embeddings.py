"""Resource-aware local Hugging Face embeddings."""

import json
import os
import subprocess
import sys
from time import perf_counter

from backend.ai.providers.contracts import ProviderError
from backend.ai.providers.embeddings import (
    MAX_TEXT_CHARS,
    MAX_TOTAL_CHARS,
    EmbeddingRequest,
    EmbeddingResult,
    normalize_vector,
)
from backend.ai.providers.local_resources import (
    LOCAL_SLOTS,
    available_ram_mb,
)
from backend.core.config import ROOT_DIR, Settings

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MAX_RESULT_BYTES = 256 * 1024


def local_model_available(config):
    root = config.hf_local_model_dir

    return all((root / name).is_file() for name in ("model.onnx", "tokenizer.json"))


def embed_local(
    request: EmbeddingRequest,
    config: Settings,
) -> EmbeddingResult:

    provider = "huggingface"

    if not config.hf_local_enabled:
        raise ProviderError(provider, "provider_disabled")

    if not local_model_available(config):
        raise ProviderError(provider, "provider_not_configured")

    texts = [text.strip() for text in request.texts]

    if any(not text for text in texts):
        raise ProviderError(provider, "empty_input")

    if (
        any(len(text) > MAX_TEXT_CHARS for text in texts)
        or sum(map(len, texts)) > MAX_TOTAL_CHARS
    ):
        raise ProviderError(provider, "input_limit_exceeded")

    if not LOCAL_SLOTS.acquire(blocking=False):
        raise ProviderError(provider, "local_busy", True)

    start = perf_counter()

    try:
        ram = available_ram_mb()

        if ram is None or ram < config.hf_local_min_ram_mb:
            raise ProviderError(provider, "insufficient_memory", True)

        allowed = {
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "TEMP",
            "TMP",
            "SYSTEMDRIVE",
            "LANG",
            "LC_ALL",
        }

        env = {
            key: value for key, value in os.environ.items() if key.upper() in allowed
        }

        env["TOKENIZERS_PARALLELISM"] = "false"
        env["OMP_NUM_THREADS"] = "1"

        try:
            process = subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "-s",
                    "-m",
                    "backend.ai.providers.embedding_worker",
                    str(config.hf_local_model_dir.resolve()),
                ],
                input=json.dumps(
                    {"texts": texts},
                    ensure_ascii=True,
                ).encode("ascii"),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=config.hf_local_timeout_seconds,
                cwd=ROOT_DIR,
                env=env,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

        except subprocess.TimeoutExpired:
            raise ProviderError(provider, "timeout", True) from None

        except OSError:
            raise ProviderError(provider, "local_runtime_unavailable") from None

        if process.returncode != 0:
            raise ProviderError(provider, "local_inference_failed")

        if len(process.stdout) > MAX_RESULT_BYTES:
            raise ProviderError(provider, "response_limit_exceeded")

        try:
            data = json.loads(process.stdout)
        except (ValueError, UnicodeError):
            raise ProviderError(provider, "invalid_response") from None

        if not isinstance(data, list) or len(data) != len(texts):
            raise ProviderError(provider, "invalid_response")

        vectors = [normalize_vector(vector) for vector in data]

        if any(len(vector) != 384 for vector in vectors):
            raise ProviderError(provider, "dimension_mismatch")

        return EmbeddingResult(
            model=MODEL_NAME,
            dimensions=384,
            vectors=vectors,
            duration_ms=round((perf_counter() - start) * 1000),
        )

    finally:
        LOCAL_SLOTS.release()
