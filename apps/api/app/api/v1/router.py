from fastapi import APIRouter

from app.api.v1.health import HealthResponse, read_health

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return read_health()
