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
        "http://127.0.0.1:5174",
        "http://localhost:5174",
    ]
    prompt_root: Path = Field(default_factory=default_prompt_root)
    workflow_lease_mode_enabled: bool = False
    workflow_reaper_enabled: bool = False
    workflow_lease_ttl_seconds: int = 120
    workflow_heartbeat_interval_seconds: int = 30
    workflow_reaper_interval_seconds: int = 15
    workflow_lease_margin_seconds: int = 10
    workflow_execution_limit_seconds: int = 3600
    ai_provider: str = ""
    ai_api_base_url: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ai_deepseek_thinking: str = "disabled"
    image_provider: str = ""
    image_api_base_url: str = ""
    image_api_key: str = ""
    image_model: str = ""
    tts_provider: str = ""
    tts_api_base_url: str = ""
    tts_api_key: str = ""
    tts_model: str = ""
    tts_speaker: str = ""
    tts_aliyun_api_key: str = ""
    tts_aliyun_workspace_id: str = ""
    tts_aliyun_voice: str = ""
    tts_volcengine_api_key: str = ""
    tts_volcengine_access_key: str = ""
    tts_volcengine_secret_key: str = ""
    tts_volcengine_voice: str = ""
    tts_elevenlabs_api_key: str = ""
    tts_elevenlabs_voice: str = ""
    tts_elevenlabs_model: str = "eleven_v4"
    asset_upload_max_bytes: int = 8 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")


def get_settings() -> Settings:
    return Settings()
