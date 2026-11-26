"""Application settings (environment-driven)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
DATA_DIR = PROJECT_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"), extra="ignore")

    app_name: str = "Volterra AI"
    # LLM_MODE=mock -> deterministic, no API key; LLM_MODE=live -> OpenAI-compatible endpoint
    llm_mode: str = "mock"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_input_cost_per_1k: float = 0.00015
    llm_output_cost_per_1k: float = 0.0006
    llm_timeout_s: float = 90.0
    # Optional, for reasoning models that support it (e.g. gpt-oss on Groq): low | medium | high
    llm_reasoning_effort: str | None = None

    database_url: str = f"sqlite:///{BACKEND_DIR / 'storage' / 'volterra.db'}"
    checkpoint_db_path: str = str(BACKEND_DIR / "storage" / "checkpoints.db")
    storage_dir: str = str(BACKEND_DIR / "storage")
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    max_auto_revisions: int = 2

    @property
    def effective_llm_mode(self) -> str:
        if self.llm_mode == "live" and self.llm_api_key:
            return "live"
        return "mock"


@lru_cache
def get_settings() -> Settings:
    return Settings()
