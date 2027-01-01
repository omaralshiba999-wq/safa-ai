from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Runtime settings, populated from environment variables."""

    db_path: Path = Path(os.getenv("SAFA_DB_PATH", "data/safa.db"))
    max_upload_bytes: int = int(os.getenv("SAFA_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    openai_compatible_base_url: str = os.getenv("OPENAI_COMPATIBLE_BASE_URL", "").rstrip("/")
    openai_compatible_api_key: str = os.getenv("OPENAI_COMPATIBLE_API_KEY", "")
    openai_compatible_model: str = os.getenv("OPENAI_COMPATIBLE_MODEL", "")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.1")
    request_timeout_seconds: float = float(os.getenv("SAFA_PROVIDER_TIMEOUT", "60"))

    @property
    def openai_compatible_configured(self) -> bool:
        return bool(self.openai_compatible_base_url and self.openai_compatible_model)
