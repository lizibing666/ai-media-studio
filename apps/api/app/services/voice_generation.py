"""Queue, run, and persist one voice generation task per shot narration."""

from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Asset,
    Project,
    ScriptShot,
    VideoProductionJob,
    VoiceGenerationTask,
)
from app.schemas.voice_generation import (
    ProductionVoiceShotResponse,
    ProductionVoiceoverResponse,
    VoiceGenerateRequest,
    VoiceGenerationTaskResponse,
    VoiceRetryRequest,
)
from app.services.asset_files import (
    AssetFileInvalidError,
    AssetFileTooLargeError,
    delete_image_file,
    relative_audio_path,
    validate_audio_bytes,
    write_image_file,
)
from app.services.assets import (
    AssetPathInvalidError,
    create_generated_audio_asset,
    ensure_storage_path,
    get_storage_root,
)
from app.services.shot_breakdown import ShotNotFoundError
from app.services.video_production import (
    VideoProductionCancelledError,
    VideoProductionNotFoundError,
)
from app.services.voice_adapter import (
    VoiceNotConfiguredError,
    VoiceProviderError,
    VoiceProviderTimeoutError,
    VoiceResponseInvalidError,
    describe_voice,
    synthesize_speech,
)
from app.services.workflow_locks import (
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

_STALE_RUNNING = timedelta(seconds=180)
_MAX_RETRY = 3
_UNKNOWN = "voice_provider_result_unknown"
_INVALID = "voice_file_invalid"
_SAVE = "voice_save_failed"
_MAX_NARRATION = 1024


class VoiceGenerationNotFoundError(Exception):
    code = "voice_generation_not_found"


class VoiceGenerationRetryBlockedError(Exception):
    code = "voice_generation_retry_blocked"


class VoiceGenerationRetryLimitError(Exception):
    code = "voice_generation_retry_limit"


class VoiceGenerationConfirmRequiredError(Exception):
    code = "voice_generation_confirm_required"


class VoiceNarrationInvalidError(Exception):
    code = "voice_narration_invalid"


def start_shot_voice(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
    payload: VoiceGenerateRequest,
    *,
    settings: Settings,
    production_job_id: UUID | None = None,
) -> VoiceGenerationTaskResponse:
    shot = _lock_shot(session, workspace_id, shot_id)
    _require_editable_project(session, workspace_id, shot.project_id)
    job = None
    if production_job_id is not None:
        job = _require_job(session, workspace_id, production_job_id)
        if job.breakdown_id != shot.breakdown_id:
            raise ShotNotFoundError
    _recover_stale(session, shot.id)
    active = _active_task(session, shot.id)
    if active is not None:
        return present_task(active)
    if payload.idempotency_key:
        existing = session.scalar(
            select(VoiceGenerationTask).where(
                VoiceGenerationTask.workspace_id == workspace_id,
                VoiceGenerationTask.idempotency_key == payload.idempotency_key,
            )
        )
        if existing is not None:
            return present_task(existing)
    latest = _latest_task(session, shot.id)
    if latest is not None and latest.status == "failed":
        return present_task(latest)
    if latest is not None and latest.status == "succeeded" and not payload.confirm_regenerate:
        if _asset_ready(session, latest.asset_id):
            return present_task(latest)
        raise VoiceGenerationConfirmRequiredError
    if not describe_voice(settings).configured:
        raise VoiceNotConfiguredError
    narration = shot.narration.strip()
    if not narration or len(narration) > _MAX_NARRATION:
        raise VoiceNarrationInvalidError
    runtime = describe_voice(settings)
    task = VoiceGenerationTask(
        workspace_id=workspace_id,
        project_id=shot.project_id,
        content_idea_id=shot.content_idea_id,
        shot_id=shot.id,
        production_job_id=None if job is None else job.id,
        status="queued",
        narration=narration,
        speaker=runtime.speaker,
        provider=runtime.provider,
        model=runtime.model,
        idempotency_key=payload.idempotency_key,
        retry_count=0,
        provider_call_count=0,
    )
    session.add(task)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        replay = _active_task(session, shot.id) or (
            session.scalar(
                select(VoiceGenerationTask).where(
                    VoiceGenerationTask.workspace_id == workspace_id,
                    VoiceGenerationTask.idempotency_key == payload.idempotency_key,
                )
            )
            if payload.idempotency_key
            else None
        )
        if replay is None:
            raise
        return present_task(replay)
    return _run_task(session, workspace_id, task.id, settings=settings, allow_provider=True)


def get_shot_voice(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
) -> VoiceGenerationTaskResponse:
    shot = session.scalar(
        select(ScriptShot).where(ScriptShot.id == shot_id, ScriptShot.workspace_id == workspace_id)
    )
    if shot is None:
        raise ShotNotFoundError
    _recover_stale(session, shot.id)
    latest = _latest_task(session, shot.id)
    if latest is None:
        raise VoiceGenerationNotFoundError
    session.commit()
    return present_task(latest)


def get_voice_task(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
) -> VoiceGenerationTaskResponse:
    task = session.scalar(
        select(VoiceGenerationTask).where(
            VoiceGenerationTask.id == task_id,
            VoiceGenerationTask.workspace_id == workspace_id,
        )
    )
    if task is None:
        raise VoiceGenerationNotFoundError
    _recover_stale(session, task.shot_id)
    session.refresh(task)
    session.commit()
    return present_task(task)


def retry_voice(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    payload: VoiceRetryRequest,
    *,
    settings: Settings,
) -> VoiceGenerationTaskResponse:
    task = session.scalar(
        select(VoiceGenerationTask)
        .where(
            VoiceGenerationTask.id == task_id,
            VoiceGenerationTask.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if task is None:
        raise VoiceGenerationNotFoundError
    _recover_stale(session, task.shot_id)
    session.refresh(task)
    if task.status in {"queued", "running"}:
        return present_task(task)
    if task.status == "succeeded":
        return present_task(task)
    if task.retry_count >= _MAX_RETRY:
        raise VoiceGenerationRetryLimitError
    save_only = _has_recoverable_result(task) and task.error_code in {_SAVE, _INVALID}
    unknown = task.error_code == _UNKNOWN
    if unknown and not payload.confirm_unknown_result:
        raise VoiceGenerationRetryBlockedError
    if not save_only and not describe_voice(settings).configured:
        raise VoiceNotConfiguredError
    task.retry_count += 1
    task.status = "queued"
    task.error_code = None
    task.error_message = None
    task.finished_at = None
    session.commit()
    return _run_task(
        session,
        workspace_id,
        task.id,
        settings=settings,
        allow_provider=not save_only,
    )


def list_job_voiceovers(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
    *,
    settings: Settings,
) -> ProductionVoiceoverResponse:
    job = _require_job(session, workspace_id, job_id, writable=False)
    shots = _job_shots(session, job)
    items = [_present_shot_voice(session, shot) for shot in shots]
    ready = sum(1 for item in items if item.status == "succeeded" and item.asset_id is not None)
    return ProductionVoiceoverResponse(
        job_id=job.id,
        configured=describe_voice(settings).configured,
        shot_count=len(items),
        ready_count=ready,
        shots=items,
    )


def generate_job_voiceovers(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
    payload: VoiceGenerateRequest,
    *,
    settings: Settings,
) -> ProductionVoiceoverResponse:
    job = _require_job(session, workspace_id, job_id)
    if not describe_voice(settings).configured:
        raise VoiceNotConfiguredError
    shots = _job_shots(session, job)
    for shot in shots:
        latest = _latest_task(session, shot.id)
        if latest is not None and latest.status == "succeeded" and _asset_ready(session, latest.asset_id):
            continue
        if latest is not None and latest.status == "failed":
            if latest.retry_count < _MAX_RETRY and latest.error_code != _UNKNOWN:
                retry_voice(
                    session,
                    workspace_id,
                    latest.id,
                    VoiceRetryRequest(),
                    settings=settings,
                )
            continue
        start_shot_voice(
            session,
            workspace_id,
            shot.id,
            VoiceGenerateRequest(confirm_regenerate=payload.confirm_regenerate),
            settings=settings,
            production_job_id=job.id,
        )
    return list_job_voiceovers(session, workspace_id, job.id, settings=settings)


def present_task(task: VoiceGenerationTask) -> VoiceGenerationTaskResponse:
    unknown = task.status == "failed" and task.error_code == _UNKNOWN
    can_retry = task.status == "failed" and task.retry_count < _MAX_RETRY
    return VoiceGenerationTaskResponse(
        id=task.id,
        shot_id=task.shot_id,
        project_id=task.project_id,
        content_idea_id=task.content_idea_id,
        production_job_id=task.production_job_id,
        status=task.status,
        narration=task.narration,
        speaker=task.speaker,
        provider=task.provider,
        model=task.model,
        asset_id=task.asset_id,
        error_code=task.error_code,
        error_message=task.error_message,
        retry_count=task.retry_count,
        provider_call_count=task.provider_call_count,
        can_retry=can_retry,
        retry_requires_confirmation=unknown,
        started_at=task.started_at,
        finished_at=task.finished_at,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _run_task(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    *,
    settings: Settings,
    allow_provider: bool,
) -> VoiceGenerationTaskResponse:
    task = session.scalar(
        select(VoiceGenerationTask)
        .where(
            VoiceGenerationTask.id == task_id,
            VoiceGenerationTask.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if task is None:
        raise VoiceGenerationNotFoundError
    if task.status in {"succeeded", "failed"}:
        return present_task(task)
    if task.status == "running" and task.started_at is not None:
        age = datetime.now(timezone.utc) - task.started_at
        if age < _STALE_RUNNING:
            session.commit()
            return present_task(task)
    now = datetime.now(timezone.utc)
    task.status = "running"
    task.started_at = now
    session.commit()

    payload: bytes | None = None
    stored = None
    try:
        held = _read_hold(task)
        if held is not None:
            payload = held
        elif allow_provider:
            task.provider_call_count += 1
            session.commit()
            payload = synthesize_speech(settings, text=task.narration)
            _write_hold(task, payload)
        else:
            raise VoiceResponseInvalidError("provider result is missing")
        mime, extension, digest = validate_audio_bytes(payload or b"")
        shot = _lock_shot(session, workspace_id, task.shot_id)
        job = None
        if task.production_job_id is not None:
            job = session.get(VideoProductionJob, task.production_job_id)
        asset_id = uuid4()
        relative = relative_audio_path(workspace_id, task.project_id, asset_id, extension)
        stored = write_image_file(
            get_storage_root(),
            relative,
            workspace_id,
            task.project_id,
            payload or b"",
        )
        asset = create_generated_audio_asset(
            session,
            workspace_id,
            task.project_id,
            asset_id=asset_id,
            logical_name=f"{shot.shot_key}-voice",
            storage_path=relative,
            byte_size=len(payload or b""),
            audio_format=extension,
            mime_type=mime,
            checksum_sha256=digest,
            duration_ms=_probe_duration_ms(stored),
            content_idea_id=task.content_idea_id,
            shot_key=shot.shot_key,
            video_task_id=None if job is None else job.video_task_id,
        )
        task.asset_id = asset.id
        task.status = "succeeded"
        task.error_code = None
        task.error_message = None
        task.finished_at = datetime.now(timezone.utc)
        session.commit()
        _delete_hold(task)
        return present_task(task)
    except VoiceProviderTimeoutError:
        return _fail(session, task, _UNKNOWN, "供应商结果不明确，未确认前不会再次调用。")
    except VoiceProviderError:
        return _fail(session, task, "voice_provider_error", "语音合成供应商请求失败。")
    except VoiceResponseInvalidError:
        return _fail(session, task, "voice_response_invalid", "语音合成响应无法使用。")
    except (AssetFileInvalidError, AssetFileTooLargeError):
        if stored is not None:
            delete_image_file(stored)
        return _fail(session, task, _INVALID, "生成结果不是可保存的音频。")
    except Exception:
        if stored is not None:
            delete_image_file(stored)
        session.rollback()
        task = session.get(VoiceGenerationTask, task_id)
        if task is None:
            raise
        if _has_recoverable_result(task) and task.asset_id is None:
            return _fail(session, task, _SAVE, "音频已生成，但保存失败。可安全重试保存。")
        if task.provider_call_count > 0 and not _has_recoverable_result(task) and task.asset_id is None:
            return _fail(session, task, _UNKNOWN, "供应商结果不明确，未确认前不会再次调用。")
        return _fail(session, task, "voice_generation_failed", "配音任务失败。")


def _fail(
    session: Session,
    task: VoiceGenerationTask,
    code: str,
    message: str,
) -> VoiceGenerationTaskResponse:
    session.rollback()
    locked = session.scalar(
        select(VoiceGenerationTask).where(VoiceGenerationTask.id == task.id).with_for_update()
    )
    if locked is None:
        raise VoiceGenerationNotFoundError
    locked.status = "failed"
    locked.error_code = code
    locked.error_message = message
    locked.finished_at = datetime.now(timezone.utc)
    session.commit()
    return present_task(locked)


def _lock_shot(session: Session, workspace_id: UUID, shot_id: UUID) -> ScriptShot:
    shot = session.scalar(
        select(ScriptShot)
        .where(ScriptShot.id == shot_id, ScriptShot.workspace_id == workspace_id)
        .with_for_update()
    )
    if shot is None:
        raise ShotNotFoundError
    return shot


def _require_editable_project(session: Session, workspace_id: UUID, project_id: UUID) -> None:
    project = session.scalar(
        select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
    )
    if project is None:
        raise WorkflowProjectNotFoundError
    if project.status == "archived":
        raise WorkflowProjectArchivedError


def _require_job(
    session: Session,
    workspace_id: UUID,
    job_id: UUID,
    *,
    writable: bool = True,
) -> VideoProductionJob:
    job = session.scalar(
        select(VideoProductionJob).where(
            VideoProductionJob.id == job_id,
            VideoProductionJob.workspace_id == workspace_id,
        )
    )
    if job is None:
        raise VideoProductionNotFoundError
    if writable and job.status == "cancelled":
        raise VideoProductionCancelledError
    return job


def _job_shots(session: Session, job: VideoProductionJob) -> list[ScriptShot]:
    return list(
        session.scalars(
            select(ScriptShot)
            .where(ScriptShot.breakdown_id == job.breakdown_id)
            .order_by(ScriptShot.sequence_no.asc())
        ).all()
    )


def _present_shot_voice(session: Session, shot: ScriptShot) -> ProductionVoiceShotResponse:
    _recover_stale(session, shot.id)
    latest = _latest_task(session, shot.id)
    if latest is None:
        return ProductionVoiceShotResponse(
            shot_id=shot.id,
            sequence_no=shot.sequence_no,
            shot_key=shot.shot_key,
            narration=shot.narration,
            status="missing",
            asset_id=None,
            task_id=None,
            error_code=None,
            error_message=None,
            can_retry=False,
            retry_requires_confirmation=False,
        )
    presented = present_task(latest)
    status = presented.status
    if status == "succeeded" and not _asset_ready(session, presented.asset_id):
        status = "missing"
    return ProductionVoiceShotResponse(
        shot_id=shot.id,
        sequence_no=shot.sequence_no,
        shot_key=shot.shot_key,
        narration=shot.narration,
        status=status,
        asset_id=presented.asset_id if status == "succeeded" else None,
        task_id=presented.id,
        error_code=presented.error_code,
        error_message=presented.error_message,
        can_retry=presented.can_retry,
        retry_requires_confirmation=presented.retry_requires_confirmation,
    )


def _active_task(session: Session, shot_id: UUID) -> VoiceGenerationTask | None:
    return session.scalar(
        select(VoiceGenerationTask).where(
            VoiceGenerationTask.shot_id == shot_id,
            VoiceGenerationTask.status.in_(("queued", "running")),
        )
    )


def _latest_task(session: Session, shot_id: UUID) -> VoiceGenerationTask | None:
    return session.scalar(
        select(VoiceGenerationTask)
        .where(VoiceGenerationTask.shot_id == shot_id)
        .order_by(VoiceGenerationTask.created_at.desc(), VoiceGenerationTask.id.desc())
        .limit(1)
    )


def _asset_ready(session: Session, asset_id: UUID | None) -> bool:
    if asset_id is None:
        return False
    asset = session.get(Asset, asset_id)
    return asset is not None and asset.status == "active" and asset.kind == "audio"


def _hold_relative(task: VoiceGenerationTask) -> str:
    return f"audio/{task.workspace_id}/{task.project_id}/{task.id}.hold"


def _hold_path(task: VoiceGenerationTask) -> Path:
    relative = _hold_relative(task)
    root = get_storage_root()
    ensure_storage_path(root, relative, task.workspace_id, task.project_id)
    return root.joinpath(*relative.split("/"))


def _has_recoverable_result(task: VoiceGenerationTask) -> bool:
    try:
        path = _hold_path(task)
    except AssetPathInvalidError:
        return False
    return path.is_file() and not path.is_symlink()


def _write_hold(task: VoiceGenerationTask, payload: bytes) -> None:
    path = _hold_path(task)
    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as handle:
            handle.write(payload)
            handle.flush()
    except FileExistsError:
        return
    except OSError:
        raise VoiceResponseInvalidError("provider result could not be stored") from None


def _read_hold(task: VoiceGenerationTask) -> bytes | None:
    try:
        path = _hold_path(task)
    except AssetPathInvalidError:
        return None
    if not path.is_file() or path.is_symlink():
        return None
    payload = path.read_bytes()
    return payload or None


def _delete_hold(task: VoiceGenerationTask) -> None:
    try:
        path = _hold_path(task)
        path.unlink(missing_ok=True)
    except (AssetPathInvalidError, OSError):
        return


def _recover_stale(session: Session, shot_id: UUID) -> None:
    task = _active_task(session, shot_id)
    if task is None or task.status != "running" or task.started_at is None:
        return
    started = task.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - started < _STALE_RUNNING:
        return
    if _has_recoverable_result(task):
        task.status = "failed"
        task.error_code = _SAVE
        task.error_message = "音频已生成，但保存未完成。可安全重试保存。"
    else:
        task.status = "failed"
        task.error_code = _UNKNOWN
        task.error_message = "供应商结果不明确，未确认前不会再次调用。"
    task.finished_at = datetime.now(timezone.utc)
    session.commit()


def _probe_duration_ms(path: Path) -> int | None:
    try:
        output = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(path),
            ],
            timeout=10,
            text=True,
        )
        seconds = float(output.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if seconds < 0:
        return None
    return int(round(seconds * 1000))
