from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


def default_prompt_root() -> Path:
    """Repository ``prompts/`` directory, without resolving ancestor symlinks."""

    return Path(__file__).absolute().parents[4] / "prompts"


class Settings(BaseSettings):
    app_name: str = "AI Media Studio"
    service_name: str = "ai-media-studio-api"
    api_prefix: str = "/api/v1"
    database_url: str = ""
    cors_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]
    prompt_root: Path = Field(default_factory=default_prompt_root)

    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")


def get_settings() -> Settings:
    return Settings()
