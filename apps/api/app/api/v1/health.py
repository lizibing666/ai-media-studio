from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import get_settings


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str = Field(description="Stable service identifier.")


def read_health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", service=settings.service_name)
