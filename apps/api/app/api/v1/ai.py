"""AI adapter status. The response never includes the API key or base URL."""

from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.script_generation import AiStatusResponse
from app.services.ai_adapter import describe_ai

router = APIRouter(tags=["ai"])


@router.get("/ai/status", response_model=AiStatusResponse)
def read_ai_status() -> AiStatusResponse:
    status = describe_ai(get_settings())
    return AiStatusResponse(
        configured=status.configured,
        provider=status.provider,
        model=status.model,
    )

