from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "DevMind"
    app_version: str = "1.0.0"

    app_env: Literal["development", "testing", "production"] = "development"

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    debug: bool = False
    monitoring_operator_id: str = ""

    secret_key: SecretStr = Field(min_length=32)

    ai_provider: Literal[
        "auto", "gemini", "mistral", "groq", "openai", "ollama", "static"
    ] = "auto"

    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""

    mistral_enabled: bool = True
    mistral_api_key: SecretStr = SecretStr("")
    mistral_model: str = ""

    groq_enabled: bool = False
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = ""

    openai_enabled: bool = False
    openai_model: str = "openai/gpt-oss-120b"

    hf_local_enabled: bool = False
    hf_local_model_dir: Path = Path("D:/DevMindV1_Models/all-MiniLM-L6-v2")
    hf_local_min_ram_mb: int = Field(default=450, ge=256, le=16384)
    hf_local_timeout_seconds: int = Field(default=120, ge=10, le=300)

    hf_enabled: bool = False
    hf_token: SecretStr = SecretStr("")
    hf_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    ai_max_input_chars: int = Field(default=24000, ge=1000, le=100000)
    ai_max_output_tokens: int = Field(default=2048, ge=128, le=8192)

    ollama_enabled: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:1.5b"

    database_url: SecretStr = SecretStr("")
    test_database_url: SecretStr = SecretStr("")
    production_database_name: str = ""
    production_database_user: str = ""

    ai_timeout_seconds: int = Field(default=60, ge=5, le=300)
    ai_max_retries: int = Field(default=2, ge=0, le=3)

    @property
    def frontend_dir(self) -> Path:
        return ROOT_DIR / "frontend"

    @property
    def storage_dir(self) -> Path:
        return ROOT_DIR / "storage"

    @property
    def logs_dir(self) -> Path:
        return ROOT_DIR / "logs"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
