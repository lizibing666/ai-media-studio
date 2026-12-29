"""AI adapter status. The response never includes the API key or base URL."""

from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.image_generation import ImageStatusResponse
from app.schemas.script_generation import AiStatusResponse
from app.schemas.voice_generation import VoiceStatusResponse
from app.services.ai_adapter import describe_ai
from app.services.image_adapter import describe_image
from app.services.voice_adapter import describe_voice

router = APIRouter(tags=["ai"])


@router.get("/ai/status", response_model=AiStatusResponse)
def read_ai_status() -> AiStatusResponse:
    status = describe_ai(get_settings())
    return AiStatusResponse(
        configured=status.configured,
        provider=status.provider,
        model=status.model,
    )


@router.get("/ai/image-status", response_model=ImageStatusResponse)
def read_image_status() -> ImageStatusResponse:
    status = describe_image(get_settings())
    return ImageStatusResponse(
        configured=status.configured,
        provider=status.provider,
        model=status.model,
    )


@router.get("/ai/voice-status", response_model=VoiceStatusResponse)
def read_voice_status() -> VoiceStatusResponse:
    status = describe_voice(get_settings())
    return VoiceStatusResponse(
        configured=status.configured,
        provider=status.provider,
        model=status.model,
        speaker=status.speaker,
    )
