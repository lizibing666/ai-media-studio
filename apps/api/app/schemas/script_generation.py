"""Script generation payloads. The client cannot choose the model or prompt root."""

from pydantic import BaseModel, ConfigDict, Field


class ScriptGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str | None = Field(default=None, max_length=2000)


class AiStatusResponse(BaseModel):
    configured: bool
    provider: str
    model: str
