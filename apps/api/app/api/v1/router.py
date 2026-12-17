from fastapi import APIRouter

from app.api.v1.health import HealthResponse, read_health
from app.api.v1.projects import router as projects_router

router = APIRouter()
router.include_router(projects_router)


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return read_health()
