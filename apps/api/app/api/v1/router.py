from fastapi import APIRouter

from app.api.v1.ai import router as ai_router
from app.api.v1.artifact_versions import router as artifact_versions_router
from app.api.v1.assets import router as assets_router
from app.api.v1.content_ideas import router as content_ideas_router
from app.api.v1.executions import router as executions_router
from app.api.v1.health import HealthResponse, read_health
from app.api.v1.image_generations import router as image_generations_router
from app.api.v1.projects import router as projects_router
from app.api.v1.prompt_files import router as prompt_files_router
from app.api.v1.shots import router as shots_router
from app.api.v1.tasks import router as tasks_router
from app.api.v1.film_productions import router as film_productions_router
from app.api.v1.video_productions import router as video_productions_router
from app.api.v1.voice_auditions import router as voice_auditions_router
from app.api.v1.voice_generations import router as voice_generations_router
from app.api.v1.workflow_definitions import router as workflow_definitions_router
from app.api.v1.workflow_instances import router as workflow_instances_router
from app.api.v1.workflow_reaper import router as workflow_reaper_router
from app.api.v1.workflow_step_runs import router as workflow_step_runs_router

router = APIRouter()
router.include_router(ai_router)
router.include_router(projects_router)
router.include_router(prompt_files_router)
router.include_router(tasks_router)
router.include_router(executions_router)
router.include_router(assets_router)
router.include_router(content_ideas_router)
router.include_router(workflow_definitions_router)
router.include_router(workflow_instances_router)
router.include_router(workflow_step_runs_router)
router.include_router(workflow_reaper_router)
router.include_router(artifact_versions_router)
router.include_router(shots_router)
router.include_router(image_generations_router)
router.include_router(video_productions_router)
router.include_router(voice_generations_router)
router.include_router(voice_auditions_router)
router.include_router(film_productions_router)


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return read_health()
