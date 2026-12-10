"""Settings, read from the environment so nothing secret lives in the repo."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = f"sqlite:///{ROOT / 'propops.db'}"

    # "auto" uses the LLM when a key is present, otherwise the offline rules engine.
    # "rules" forces offline. "llm" forces the model and fails loudly without a key.
    llm_provider: str = "auto"
    llm_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 20.0

    prompt_version: str = "triage_v1"

    # Below this, a triage goes to a human even if nothing else is wrong.
    confidence_threshold: float = 0.70

    # Where the MCP server and the UI reach the API.
    api_url: str = "http://127.0.0.1:8000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
