from pathlib import Path

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


def default_prompt_root() -> Path:
    """Repository ``prompts/`` directory, without resolving ancestor symlinks."""

    return Path(__file__).absolute().parents[4] / "prompts"


class Settings(BaseSettings):
    app_name: str = "AI Media Studio"
    service_name: str = "ai-media-studio-api"
    api_prefix: str = "/api/v1"
    auto_migrate: bool = True
    database_url: str = ""
    cors_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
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
    ai_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("AI_API_KEY", "DEEPSEEK_API_KEY"),
    )
    ai_model: str = ""
    ai_deepseek_thinking: str = "disabled"
    image_provider: str = ""
    image_api_base_url: str = ""
    image_api_key: str = ""
    image_model: str = ""
    tts_provider: str = "volcengine"
    tts_api_base_url: str = "https://openspeech.bytedance.com"
    tts_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("TTS_API_KEY", "TTS_VOLCENGINE_API_KEY"),
    )
    tts_model: str = "seed-tts-2.0"
    tts_speaker: str = "zh_female_vv_uranus_bigtts"
    # Optional Doubao TTS delivery controls.  None keeps the provider
    # default and the exact legacy request shape.
    tts_speech_rate: int | None = 10
    tts_loudness_rate: int | None = None
    tts_emotion: str = "happy"
    tts_emotion_scale: int | None = 4
    asset_upload_max_bytes: int = 8 * 1024 * 1024
    # 默认指向本机 docker-compose 的 dailyhot 服务（127.0.0.1:6688）。
    trend_dailyhot_base_url: str = "http://127.0.0.1:6688"
    # API 单价（人民币，估算，可在 .env 覆盖）：DeepSeek-flash 高峰价
    # 输入 2 元/百万 token、输出 8 元/百万 token；Seedream-5.0-flash
    # 0.12 元/张；seed-tts-2.0 按量 3 元/万字符。
    cost_ai_input_cny_per_1m: float = 2.0
    cost_ai_output_cny_per_1m: float = 8.0
    cost_image_cny_per_image: float = 0.12
    cost_tts_cny_per_10k_chars: float = 3.0

    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")

    @model_validator(mode="after")
    def _dailyhot_default(self) -> "Settings":
        """Blank TREND_DAILYHOT_BASE_URL in .env falls back to local service."""
        if not self.trend_dailyhot_base_url.strip():
            self.trend_dailyhot_base_url = "http://127.0.0.1:6688"
        return self

    @model_validator(mode="after")
    def _deepseek_defaults(self) -> "Settings":
        """A lone DEEPSEEK_API_KEY is enough: fill provider/base/model blanks."""
        if self.ai_api_key.strip() and not self.ai_provider.strip():
            self.ai_provider = "deepseek"
            if not self.ai_api_base_url.strip():
                self.ai_api_base_url = "https://api.deepseek.com"
            if not self.ai_model.strip():
                self.ai_model = "deepseek-chat"
        return self


def get_settings() -> Settings:
    return Settings()
