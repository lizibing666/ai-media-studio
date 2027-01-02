"""ORM models registered on the shared metadata."""

from app.db.base import Base
from app.models.artifact_version import ArtifactVersion
from app.models.asset import Asset
from app.models.content_idea import ContentIdea
from app.models.image_generation_task import ImageGenerationTask
from app.models.project import Project
from app.models.review_record import ReviewRecord
from app.models.script_shot import ScriptShot
from app.models.shot_asset_link import ShotAssetLink
from app.models.shot_breakdown import ShotBreakdown
from app.models.shot_material_requirement import ShotMaterialRequirement
from app.models.task_execution import TaskExecution
from app.models.video_production_job import VideoProductionJob
from app.models.voice_generation_task import VoiceGenerationTask
from app.models.video_task import VideoTask
from app.models.workflow_definition import WorkflowDefinition
from app.models.workflow_instance import WorkflowInstance
from app.models.workflow_step import WorkflowStep
from app.models.workflow_step_run import WorkflowStepRun
from app.models.workflow_step_run_lease_event import WorkflowStepRunLeaseEvent
from app.models.ops import AutoPipelineRun, PlatformMetric, PublishPackage, TrendCandidate
from app.models.workspace import Workspace

__all__ = [
    "ArtifactVersion",
    "Asset",
    "Base",
    "ContentIdea",
    "ImageGenerationTask",
    "Project",
    "ReviewRecord",
    "ScriptShot",
    "ShotAssetLink",
    "ShotBreakdown",
    "ShotMaterialRequirement",
    "TaskExecution",
    "VideoProductionJob",
    "VideoTask",
    "VoiceGenerationTask",
    "WorkflowDefinition",
    "WorkflowInstance",
    "WorkflowStep",
    "WorkflowStepRun",
    "WorkflowStepRunLeaseEvent",
    "Workspace",
    "AutoPipelineRun",
    "PlatformMetric",
    "PublishPackage",
    "TrendCandidate",
]
