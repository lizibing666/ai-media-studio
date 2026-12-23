"""Create and refresh video production jobs from accepted shots."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import (
    ArtifactVersion,
    Asset,
    ContentIdea,
    Project,
    ScriptShot,
    ShotAssetLink,
    ShotBreakdown,
    ShotMaterialRequirement,
    VideoProductionJob,
)
from app.schemas.video_production import (
    VideoProductionCreate,
    VideoProductionJobResponse,
    VideoProductionReadinessResponse,
    VideoProductionShotResponse,
)
from app.schemas.video_task import VideoTaskCreate
from app.services.assets import present_asset
from app.services.projects import get_project
from app.services.video_tasks import archive_task, create_task
from app.services.workflow_locks import (
    WorkflowIdeaNotFoundError,
    WorkflowProjectNotFoundError,
    lock_content_idea,
    lock_project,
    workflow_write,
)

_ACTIVE = frozenset({"blocked", "ready"})
_LOCK_TIMEOUT = "55P03"


class VideoProductionNotFoundError(Exception):
    code = "video_production_not_found"


class ScriptNotAcceptedError(Exception):
    code = "script_not_accepted"


class ShotBreakdownRequiredError(Exception):
    code = "shot_breakdown_required"


class VideoProductionCancelledError(Exception):
    code = "video_production_cancelled"


class VideoProductionTitleInvalidError(Exception):
    code = "video_production_title_invalid"


class VideoProductionLockTimeoutError(Exception):
    code = "lock_timeout"


def _sqlstate(exc: BaseException) -> str | None:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        origin = getattr(current, "orig", None)
        if isinstance(origin, BaseException):
            state = getattr(origin, "sqlstate", None)
            if isinstance(state, str):
                return state
            current = origin
            continue
        state = getattr(current, "sqlstate", None)
        if isinstance(state, str):
            return state
        current = current.__cause__ or current.__context__
    return None


def _write(session: Session, action):
    try:
        with workflow_write(session):
            return action()
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise VideoProductionLockTimeoutError from exc
        raise


def inspect_readiness(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
) -> VideoProductionReadinessResponse:
    idea, project = _load_idea(session, workspace_id, idea_id)
    snapshot = _snapshot(session, workspace_id, idea)
    blockers = list(snapshot.blockers)
    can_create = snapshot.can_create
    if project.status == "archived":
        blockers.append("project_archived")
        can_create = False
    if idea.status == "archived":
        blockers.append("content_idea_archived")
        can_create = False
    return VideoProductionReadinessResponse(
        content_idea_id=idea.id,
        project_id=idea.project_id,
        script_artifact_id=snapshot.script_id,
        breakdown_id=snapshot.breakdown_id,
        can_create=can_create,
        status="ready" if can_create and snapshot.missing_required == 0 else "blocked",
        blockers=blockers,
        shot_count=snapshot.shot_count,
        required_shot_count=snapshot.required_shot_count,
        accepted_shot_count=snapshot.accepted_shot_count,
        shots=snapshot.shots,
    )


def create_production_job(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
    payload: VideoProductionCreate,
) -> VideoProductionJobResponse:
    def _action() -> VideoProductionJobResponse:
        idea = _lock_writable_idea(session, workspace_id, idea_id)
        existing = _active_job(session, workspace_id, idea.id)
        if existing is not None:
            return present_job(session, existing)
        snapshot = _snapshot(session, workspace_id, idea)
        if snapshot.script_id is None:
            raise ScriptNotAcceptedError
        if snapshot.breakdown_id is None or snapshot.shot_count < 1:
            raise ShotBreakdownRequiredError
        title = _title(payload.title, idea.title)
        task = create_task(
            session,
            workspace_id,
            idea.project_id,
            VideoTaskCreate(title=title, assignee_role="media", status="draft"),
        )
        job = VideoProductionJob(
            workspace_id=workspace_id,
            project_id=idea.project_id,
            content_idea_id=idea.id,
            video_task_id=task.id,
            script_artifact_id=snapshot.script_id,
            breakdown_id=snapshot.breakdown_id,
            title=title,
            status="ready" if snapshot.missing_required == 0 else "blocked",
            shot_count=snapshot.shot_count,
            required_shot_count=snapshot.required_shot_count,
            accepted_shot_count=snapshot.accepted_shot_count,
        )
        session.add(job)
        session.flush()
        return present_job(session, job)

    try:
        return _write(session, _action)
    except IntegrityError:
        replay = _active_job(session, workspace_id, idea_id)
        if replay is None:
            raise
        return present_job(session, replay)


def list_production_jobs(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
    content_idea_id: UUID | None = None,
) -> tuple[list[VideoProductionJobResponse], int]:
    get_project(session, workspace_id, project_id)
    filters = [
        VideoProductionJob.workspace_id == workspace_id,
        VideoProductionJob.project_id == project_id,
    ]
    if content_idea_id is not None:
        filters.append(VideoProductionJob.content_idea_id == content_idea_id)
    if status is None:
        filters.append(VideoProductionJob.status != "cancelled")
    else:
        filters.append(VideoProductionJob.status == status)
    total = session.scalar(select(func.count()).select_from(VideoProductionJob).where(*filters)) or 0
    rows = list(
        session.scalars(
            select(VideoProductionJob)
            .where(*filters)
            .order_by(VideoProductionJob.created_at.desc(), VideoProductionJob.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return [present_job(session, row) for row in rows], total


def get_production_job(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
) -> VideoProductionJobResponse:
    return present_job(session, _require_job(session, workspace_id, job_id))


def refresh_production_job(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
) -> VideoProductionJobResponse:
    def _action() -> VideoProductionJobResponse:
        current = _require_job(session, workspace_id, job_id)
        idea = _lock_writable_idea(session, workspace_id, current.content_idea_id)
        job = _lock_job(session, workspace_id, job_id)
        if job.status == "cancelled":
            raise VideoProductionCancelledError
        snapshot = _snapshot(session, workspace_id, idea, script_id=job.script_artifact_id)
        if snapshot.script_id is None:
            raise ScriptNotAcceptedError
        if snapshot.breakdown_id is None or snapshot.shot_count < 1:
            raise ShotBreakdownRequiredError
        _store_snapshot(job, snapshot)
        session.flush()
        return present_job(session, job)

    return _write(session, _action)


def cancel_production_job(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
) -> VideoProductionJobResponse:
    def _action() -> VideoProductionJobResponse:
        current = _require_job(session, workspace_id, job_id)
        _lock_writable_idea(session, workspace_id, current.content_idea_id)
        job = _lock_job(session, workspace_id, job_id)
        if job.status == "cancelled":
            return present_job(session, job)
        job.status = "cancelled"
        archive_task(session, workspace_id, job.video_task_id)
        session.flush()
        return present_job(session, job)

    return _write(session, _action)


def present_job(session: Session, job: VideoProductionJob) -> VideoProductionJobResponse:
    if job.status == "cancelled":
        shots = _shots_for_breakdown(session, job.workspace_id, job.breakdown_id)
        return _job_response(
            job,
            status="cancelled",
            shot_count=job.shot_count,
            required_shot_count=job.required_shot_count,
            accepted_shot_count=job.accepted_shot_count,
            shots=shots,
            breakdown_id=job.breakdown_id,
        )
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == job.content_idea_id,
            ContentIdea.workspace_id == job.workspace_id,
        )
    )
    if idea is None:
        raise WorkflowIdeaNotFoundError
    snapshot = _snapshot(session, job.workspace_id, idea, script_id=job.script_artifact_id)
    live_status = "ready" if snapshot.can_create and snapshot.missing_required == 0 else "blocked"
    return _job_response(
        job,
        status=live_status,
        shot_count=snapshot.shot_count,
        required_shot_count=snapshot.required_shot_count,
        accepted_shot_count=snapshot.accepted_shot_count,
        shots=snapshot.shots,
        breakdown_id=snapshot.breakdown_id or job.breakdown_id,
    )


def _job_response(
    job: VideoProductionJob,
    *,
    status: str,
    shot_count: int,
    required_shot_count: int,
    accepted_shot_count: int,
    shots: list[VideoProductionShotResponse],
    breakdown_id: UUID,
) -> VideoProductionJobResponse:
    return VideoProductionJobResponse(
        id=job.id,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        content_idea_id=job.content_idea_id,
        video_task_id=job.video_task_id,
        script_artifact_id=job.script_artifact_id,
        breakdown_id=breakdown_id,
        title=job.title,
        status=status,  # type: ignore[arg-type]
        shot_count=shot_count,
        required_shot_count=required_shot_count,
        accepted_shot_count=accepted_shot_count,
        shots=shots,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _store_snapshot(job: VideoProductionJob, snapshot: _Snapshot) -> None:
    if snapshot.breakdown_id is not None:
        job.breakdown_id = snapshot.breakdown_id
    job.shot_count = snapshot.shot_count
    job.required_shot_count = snapshot.required_shot_count
    job.accepted_shot_count = min(snapshot.accepted_shot_count, snapshot.required_shot_count)
    if job.required_shot_count > job.shot_count:
        job.required_shot_count = job.shot_count
    job.status = "ready" if snapshot.can_create and snapshot.missing_required == 0 else "blocked"


def _title(raw: str | None, idea_title: str) -> str:
    title = (raw if raw is not None else f"{idea_title} 生产任务").strip()
    if not title:
        raise VideoProductionTitleInvalidError
    return title


class _Snapshot:
    def __init__(
        self,
        *,
        script_id: UUID | None,
        breakdown_id: UUID | None,
        shots: list[VideoProductionShotResponse],
        blockers: list[str],
    ) -> None:
        self.script_id = script_id
        self.breakdown_id = breakdown_id
        self.shots = shots
        self.blockers = blockers
        self.shot_count = len(shots)
        required = [item for item in shots if item.required]
        self.required_shot_count = len(required)
        self.accepted_shot_count = sum(1 for item in required if item.requirement_status == "accepted")
        self.missing_required = self.required_shot_count - self.accepted_shot_count
        self.can_create = script_id is not None and breakdown_id is not None and self.shot_count > 0


def _snapshot(
    session: Session,
    workspace_id: UUID,
    idea: ContentIdea,
    *,
    script_id: UUID | None = None,
) -> _Snapshot:
    script = _accepted_script(session, workspace_id, idea, script_id=script_id)
    blockers: list[str] = []
    if script is None:
        blockers.append("script_not_accepted")
        return _Snapshot(script_id=None, breakdown_id=None, shots=[], blockers=blockers)
    breakdown = session.scalar(
        select(ShotBreakdown).where(
            ShotBreakdown.workspace_id == workspace_id,
            ShotBreakdown.script_artifact_id == script.id,
            ShotBreakdown.content_idea_id == idea.id,
        )
    )
    if breakdown is None:
        blockers.append("shot_breakdown_required")
        return _Snapshot(script_id=script.id, breakdown_id=None, shots=[], blockers=blockers)
    shots = _shots_for_breakdown(session, workspace_id, breakdown.id)
    if not shots:
        blockers.append("shot_breakdown_required")
        return _Snapshot(script_id=script.id, breakdown_id=breakdown.id, shots=[], blockers=blockers)
    required = [item for item in shots if item.required]
    if any(item.requirement_status != "accepted" for item in required):
        blockers.append("shot_images_incomplete")
    return _Snapshot(
        script_id=script.id,
        breakdown_id=breakdown.id,
        shots=shots,
        blockers=blockers,
    )


def _shots_for_breakdown(
    session: Session,
    workspace_id: UUID,
    breakdown_id: UUID,
) -> list[VideoProductionShotResponse]:
    rows = session.scalars(
        select(ScriptShot)
        .where(
            ScriptShot.breakdown_id == breakdown_id,
            ScriptShot.workspace_id == workspace_id,
        )
        .order_by(ScriptShot.sequence_no.asc(), ScriptShot.id.asc())
    ).all()
    presented: list[VideoProductionShotResponse] = []
    for shot in rows:
        presented.append(_present_production_shot(session, shot))
    return presented


def _present_production_shot(session: Session, shot: ScriptShot) -> VideoProductionShotResponse:
    requirement = session.scalar(
        select(ShotMaterialRequirement).where(
            ShotMaterialRequirement.shot_id == shot.id,
            ShotMaterialRequirement.workspace_id == shot.workspace_id,
        )
    )
    required = True if requirement is None else requirement.required
    links = list(
        session.scalars(
            select(ShotAssetLink).where(
                ShotAssetLink.shot_id == shot.id,
                ShotAssetLink.workspace_id == shot.workspace_id,
            )
        ).all()
    )
    statuses: list[str] = []
    accepted_id = None
    for link in links:
        asset = session.get(Asset, link.asset_id)
        if asset is None or asset.status == "archived" or asset.workspace_id != shot.workspace_id:
            continue
        review_status = present_asset(session, asset).review_status
        statuses.append(review_status or "linked")
        if review_status == "accepted" and accepted_id is None:
            accepted_id = asset.id
    status = "missing"
    if statuses:
        if any(item == "accepted" for item in statuses):
            status = "accepted"
        elif any(item == "submitted" for item in statuses):
            status = "submitted"
        elif any(item == "rejected" for item in statuses):
            status = "rejected"
        else:
            status = "linked"
    return VideoProductionShotResponse(
        id=shot.id,
        sequence_no=shot.sequence_no,
        shot_key=shot.shot_key,
        narration=shot.narration,
        duration_seconds=shot.duration_seconds,
        required=required,
        requirement_status=status,  # type: ignore[arg-type]
        accepted_asset_id=accepted_id,
    )


def _accepted_script(
    session: Session,
    workspace_id: UUID,
    idea: ContentIdea,
    *,
    script_id: UUID | None,
) -> ArtifactVersion | None:
    filters = [
        ArtifactVersion.workspace_id == workspace_id,
        ArtifactVersion.project_id == idea.project_id,
        ArtifactVersion.content_idea_id == idea.id,
        ArtifactVersion.artifact_type == "script",
        ArtifactVersion.status == "accepted",
    ]
    if script_id is not None:
        filters.append(ArtifactVersion.id == script_id)
    return session.scalar(
        select(ArtifactVersion)
        .where(*filters)
        .order_by(ArtifactVersion.version.desc(), ArtifactVersion.created_at.desc())
        .limit(1)
    )


def _load_idea(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
) -> tuple[ContentIdea, Project]:
    idea = session.scalar(
        select(ContentIdea).where(ContentIdea.id == idea_id, ContentIdea.workspace_id == workspace_id)
    )
    if idea is None:
        raise WorkflowIdeaNotFoundError
    project = session.scalar(
        select(Project).where(
            Project.id == idea.project_id,
            Project.workspace_id == workspace_id,
        )
    )
    if project is None:
        raise WorkflowProjectNotFoundError
    return idea, project


def _lock_writable_idea(session: Session, workspace_id: UUID, idea_id: UUID) -> ContentIdea:
    idea, _project = _load_idea(session, workspace_id, idea_id)
    lock_project(session, workspace_id, idea.project_id)
    return lock_content_idea(session, workspace_id, idea.project_id, idea.id)


def _active_job(session: Session, workspace_id: UUID, idea_id: UUID) -> VideoProductionJob | None:
    return session.scalar(
        select(VideoProductionJob).where(
            VideoProductionJob.workspace_id == workspace_id,
            VideoProductionJob.content_idea_id == idea_id,
            VideoProductionJob.status.in_(tuple(_ACTIVE)),
        )
    )


def _require_job(session: Session, workspace_id: UUID, job_id: UUID) -> VideoProductionJob:
    job = session.scalar(
        select(VideoProductionJob).where(
            VideoProductionJob.id == job_id,
            VideoProductionJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise VideoProductionNotFoundError
    return job


def _lock_job(session: Session, workspace_id: UUID, job_id: UUID) -> VideoProductionJob:
    job = session.scalar(
        select(VideoProductionJob)
        .where(
            VideoProductionJob.id == job_id,
            VideoProductionJob.workspace_id == workspace_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None:
        raise VideoProductionNotFoundError
    return job
