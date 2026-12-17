from fastapi import APIRouter

from app.api.v1.assets import router as assets_router
from app.api.v1.executions import router as executions_router
from app.api.v1.health import HealthResponse, read_health
from app.api.v1.projects import router as projects_router
from app.api.v1.tasks import router as tasks_router

router = APIRouter()
router.include_router(projects_router)
router.include_router(tasks_router)
router.include_router(executions_router)
router.include_router(assets_router)


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return read_health()
