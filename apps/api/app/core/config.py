from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


class Settings(BaseSettings):
    app_name: str = "AI Media Studio"
    service_name: str = "ai-media-studio-api"
    api_prefix: str = "/api/v1"
    database_url: str = ""
    cors_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]

    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")


def get_settings() -> Settings:
    return Settings()
