"""Multi-vendor voice audition routes. No secrets in responses."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.schemas.voice_audition import VoiceAuditionCreateRequest, VoiceAuditionScoreRequest
from app.services.voice_audition import (
    AuditionClipMissingError,
    AuditionNotFoundError,
    catalog,
    clip_path,
    create_session,
    latest_session,
    save_scores,
    status,
)

router = APIRouter(tags=["voice-auditions"])


def _detail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


@router.get("/voice-auditions/status")
def read_audition_status() -> dict:
    return status(get_settings())


@router.get("/voice-auditions/catalog")
def read_audition_catalog(content_kind: str | None = None) -> dict:
    return catalog(get_settings(), kind=content_kind)


@router.post("/voice-auditions")
def create_audition(payload: VoiceAuditionCreateRequest | None = None) -> dict:
    body = payload or VoiceAuditionCreateRequest()
    overrides = None
    if body.overrides:
        overrides = {
            key: value.model_dump(exclude_none=True) for key, value in body.overrides.items()
        }
    try:
        return create_session(get_settings(), content_kind=body.content_kind, overrides=overrides)
    except ValueError:
        raise _detail(422, "voice_audition_invalid", "Audition override is invalid.") from None


@router.get("/voice-auditions/latest")
def read_latest_audition() -> dict:
    try:
        return latest_session()
    except AuditionNotFoundError:
        raise _detail(404, "voice_audition_not_found", "No audition session is available.") from None


@router.get("/voice-auditions/{session_id}/clips/{provider}")
def read_audition_clip(session_id: str, provider: str) -> FileResponse:
    try:
        path = clip_path(session_id, provider)
    except AuditionNotFoundError:
        raise _detail(404, "voice_audition_not_found", "Audition session was not found.") from None
    except AuditionClipMissingError:
        raise _detail(404, "voice_audition_clip_missing", "Audition clip was not generated.") from None
    return FileResponse(path, media_type="audio/mpeg", filename=f"{provider}.mp3")


@router.post("/voice-auditions/{session_id}/scores")
def write_audition_scores(session_id: str, payload: VoiceAuditionScoreRequest) -> dict:
    try:
        scores = {key: value.model_dump() for key, value in payload.scores.items()}
        return save_scores(session_id, scores)
    except AuditionNotFoundError:
        raise _detail(404, "voice_audition_not_found", "Audition session was not found.") from None
    except ValueError:
        raise _detail(422, "voice_audition_score_invalid", "Score must be between 1 and 5.") from None
