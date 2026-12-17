"""ORM models registered on the shared metadata."""

from app.db.base import Base
from app.models.asset import Asset
from app.models.project import Project
from app.models.task_execution import TaskExecution
from app.models.video_task import VideoTask
from app.models.workspace import Workspace

__all__ = [
    "Asset",
    "Base",
    "Project",
    "TaskExecution",
    "VideoTask",
    "Workspace",
]
