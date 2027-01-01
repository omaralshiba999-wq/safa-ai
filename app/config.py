from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _csv_env(name: str, default: str = "") -> tuple[str, ...]:
    raw = os.getenv(name, default)
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    """Runtime settings, populated from environment variables.

    Secrets are only ever read from the environment. They are never returned
    by the API and must never be committed to the repository.
    """

    db_path: Path = Path(os.getenv("SAFA_DB_PATH", "data/safa.db"))
    max_upload_bytes: int = int(os.getenv("SAFA_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    request_timeout_seconds: float = float(os.getenv("SAFA_PROVIDER_TIMEOUT", "60"))
    cookie_secure: bool = os.getenv("SAFA_COOKIE_SECURE", "false").lower() == "true"
    session_days: int = int(os.getenv("SAFA_SESSION_DAYS", "30"))
    cors_origins: tuple[str, ...] = field(default_factory=lambda: _csv_env("SAFA_CORS_ORIGINS"))

    # Primary OpenAI-compatible provider. OPENAI_COMPATIBLE_MODELS may list
    # several model ids (comma separated); the first is the default.
    openai_compatible_base_url: str = os.getenv("OPENAI_COMPATIBLE_BASE_URL", "").rstrip("/")
    openai_compatible_api_key: str = os.getenv("OPENAI_COMPATIBLE_API_KEY", "")
    openai_compatible_model: str = os.getenv("OPENAI_COMPATIBLE_MODEL", "")
    openai_compatible_models: tuple[str, ...] = field(
        default_factory=lambda: _csv_env("OPENAI_COMPATIBLE_MODELS")
    )

    # Additional named OpenAI-compatible profiles as JSON, for example:
    # [{"id":"local-gateway","label":"Local gateway",
    #   "base_url":"http://localhost:4000/v1","api_key_env":"GATEWAY_KEY",
    #   "models":["model-a","model-b"]}]
    # Keys are referenced by environment-variable name, never embedded here.
    provider_profiles_json: str = os.getenv("SAFA_PROVIDER_PROFILES_JSON", "")

    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.1")
    ollama_models: tuple[str, ...] = field(default_factory=lambda: _csv_env("OLLAMA_MODELS"))

    # Optional web search: SAFA_WEB_SEARCH_PROVIDER=brave|tavily
    web_search_provider: str = os.getenv("SAFA_WEB_SEARCH_PROVIDER", "").lower()
    web_search_api_key: str = os.getenv("SAFA_WEB_SEARCH_API_KEY", "")

    # Optional image generation through an OpenAI-compatible images endpoint.
    image_base_url: str = os.getenv(
        "SAFA_IMAGE_BASE_URL", os.getenv("OPENAI_COMPATIBLE_BASE_URL", "")
    ).rstrip("/")
    image_api_key: str = os.getenv(
        "SAFA_IMAGE_API_KEY", os.getenv("OPENAI_COMPATIBLE_API_KEY", "")
    )
    image_model: str = os.getenv("SAFA_IMAGE_MODEL", "")

    # OCR uses a locally installed Tesseract binary when present.
    tesseract_cmd: str = os.getenv("SAFA_TESSERACT_CMD", "tesseract")
    ocr_languages: str = os.getenv("SAFA_OCR_LANGUAGES", "ara+eng")

    @property
    def openai_models(self) -> list[str]:
        models = list(self.openai_compatible_models)
        if self.openai_compatible_model and self.openai_compatible_model not in models:
            models.insert(0, self.openai_compatible_model)
        return models

    @property
    def ollama_model_list(self) -> list[str]:
        models = list(self.ollama_models)
        if self.ollama_model and self.ollama_model not in models:
            models.insert(0, self.ollama_model)
        return models

    @property
    def openai_compatible_configured(self) -> bool:
        return bool(self.openai_compatible_base_url and self.openai_models)

    @property
    def web_search_configured(self) -> bool:
        return self.web_search_provider in {"brave", "tavily"} and bool(self.web_search_api_key)

    @property
    def image_configured(self) -> bool:
        return bool(self.image_base_url and self.image_model)
