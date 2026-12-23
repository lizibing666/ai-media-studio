"""Queue, run, and persist one voice generation task per shot narration."""

from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    Asset,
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
    WorkflowIdeaArchivedError,
    WorkflowProjectArchivedError,
    lock_content_idea,
    lock_content_idea_for_cleanup,
    lock_project,
    lock_project_for_cleanup,
    workflow_write,
)

_STALE_RUNNING = timedelta(seconds=180)
_MAX_RETRY = 3
_UNKNOWN = "voice_provider_result_unknown"
_INVALID = "voice_file_invalid"
_SAVE = "voice_save_failed"
_MAX_NARRATION = 1024
_LOCK_TIMEOUT = "55P03"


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


class VoiceGenerationLockTimeoutError(Exception):
    code = "lock_timeout"


class VoiceHoldStoreError(Exception):
    code = "voice_provider_result_unknown"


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
            raise VoiceGenerationLockTimeoutError from exc
        raise


def _lock_writable_scope(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    idea_id: UUID,
) -> None:
    lock_project(session, workspace_id, project_id)
    lock_content_idea(session, workspace_id, project_id, idea_id)


def _lock_readable_scope(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    idea_id: UUID,
) -> None:
    lock_project_for_cleanup(session, workspace_id, project_id)
    lock_content_idea_for_cleanup(session, workspace_id, project_id, idea_id)


def start_shot_voice(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
    payload: VoiceGenerateRequest,
    *,
    settings: Settings,
    production_job_id: UUID | None = None,
    _integrity_retry: bool = False,
) -> VoiceGenerationTaskResponse:
    shot = _load_shot(session, workspace_id, shot_id)
    request_job_id = production_job_id

    def _prepare() -> tuple[str, VoiceGenerationTaskResponse | UUID]:
        _lock_writable_scope(session, workspace_id, shot.project_id, shot.content_idea_id)
        locked = _lock_shot(session, workspace_id, shot_id)
        job = None
        if request_job_id is not None:
            job = _require_job(session, workspace_id, request_job_id)
            if job.breakdown_id != locked.breakdown_id:
                raise ShotNotFoundError
        _reject_cancelled_production(
            session,
            workspace_id,
            content_idea_id=locked.content_idea_id,
            breakdown_id=locked.breakdown_id,
            production_job_id=None if job is None else job.id,
        )
        _recover_stale(session, locked.id)
        live_job = _has_live_production_job(
            session,
            workspace_id,
            locked.content_idea_id,
            locked.breakdown_id,
        )
        _release_cancelled_queued_task(session, workspace_id, locked.id)
        active = _active_task(session, locked.id)
        if active is not None:
            if _bound_to_cancelled_job(session, workspace_id, active):
                raise VoiceGenerationLockTimeoutError
            if active.status == "queued":
                return "resume", active.id
            return "reuse", present_task(active)
        insert_key = payload.idempotency_key
        if payload.idempotency_key:
            existing = session.scalar(
                select(VoiceGenerationTask).where(
                    VoiceGenerationTask.workspace_id == workspace_id,
                    VoiceGenerationTask.idempotency_key == payload.idempotency_key,
                )
            )
            if existing is not None and _idempotency_reusable(
                session,
                workspace_id,
                existing,
                locked.id,
                request_job_id,
                live_job,
            ):
                if existing.status == "queued" and existing.shot_id == locked.id:
                    return "resume", existing.id
                if existing.shot_id == locked.id and _queue_invalid_recovery(existing, settings):
                    session.flush()
                    return "run", existing.id
                return "reuse", present_task(existing)
            if existing is not None:
                insert_key = None
        latest = _latest_owned_task(
            session,
            workspace_id,
            locked.id,
            request_job_id,
            live_job,
        )
        if latest is not None and latest.status == "failed":
            if _queue_invalid_recovery(latest, settings):
                session.flush()
                return "run", latest.id
            return "reuse", present_task(latest)
        current_narration = locked.narration.strip()
        ready = _latest_ready_audio_task(session, locked.id, current_narration)
        if not payload.confirm_regenerate and ready is not None:
            return "reuse", present_task(ready)
        if latest is not None and latest.status == "succeeded" and not payload.confirm_regenerate:
            raise VoiceGenerationConfirmRequiredError
        if (
            not payload.confirm_regenerate
            and ready is None
            and _latest_succeeded_task(session, locked.id) is not None
        ):
            raise VoiceGenerationConfirmRequiredError
        if not describe_voice(settings).configured:
            raise VoiceNotConfiguredError
        narration = locked.narration.strip()
        if not narration or len(narration) > _MAX_NARRATION:
            raise VoiceNarrationInvalidError
        runtime = describe_voice(settings)
        task = VoiceGenerationTask(
            workspace_id=workspace_id,
            project_id=locked.project_id,
            content_idea_id=locked.content_idea_id,
            shot_id=locked.id,
            production_job_id=None if job is None else job.id,
            status="queued",
            narration=narration,
            speaker=runtime.speaker,
            provider=runtime.provider,
            model=runtime.model,
            idempotency_key=insert_key,
            retry_count=0,
            provider_call_count=0,
        )
        session.add(task)
        session.flush()
        return "run", task.id

    try:
        kind, value = _write(session, _prepare)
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
        if _bound_to_cancelled_job(session, workspace_id, replay):
            if _integrity_retry:
                raise VoiceGenerationLockTimeoutError
            return start_shot_voice(
                session,
                workspace_id,
                shot_id,
                payload,
                settings=settings,
                production_job_id=request_job_id,
                _integrity_retry=True,
            )
        if replay.status == "queued":
            return _run_task(
                session,
                workspace_id,
                replay.id,
                settings=settings,
                allow_provider=True,
            )
        return present_task(replay)
    session.commit()
    if kind == "reuse":
        return value  # type: ignore[return-value]
    return _run_task(session, workspace_id, value, settings=settings, allow_provider=True)  # type: ignore[arg-type]


def get_shot_voice(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
) -> VoiceGenerationTaskResponse:
    shot = _load_shot(session, workspace_id, shot_id)

    def _action() -> VoiceGenerationTaskResponse:
        _lock_readable_scope(session, workspace_id, shot.project_id, shot.content_idea_id)
        _recover_stale(session, shot.id)
        latest = _latest_task(session, shot.id)
        if latest is None:
            raise VoiceGenerationNotFoundError
        session.flush()
        return present_task(latest)

    result = _write(session, _action)
    session.commit()
    return result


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

    def _action() -> VoiceGenerationTaskResponse:
        _lock_readable_scope(session, workspace_id, task.project_id, task.content_idea_id)
        _recover_stale(session, task.shot_id)
        session.refresh(task)
        session.flush()
        return present_task(task)

    result = _write(session, _action)
    session.commit()
    return result


def retry_voice(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    payload: VoiceRetryRequest,
    *,
    settings: Settings,
) -> VoiceGenerationTaskResponse:
    task = session.scalar(
        select(VoiceGenerationTask).where(
            VoiceGenerationTask.id == task_id,
            VoiceGenerationTask.workspace_id == workspace_id,
        )
    )
    if task is None:
        raise VoiceGenerationNotFoundError

    def _prepare() -> tuple[str, VoiceGenerationTaskResponse | bool]:
        _lock_writable_scope(session, workspace_id, task.project_id, task.content_idea_id)
        locked = session.scalar(
            select(VoiceGenerationTask)
            .where(
                VoiceGenerationTask.id == task_id,
                VoiceGenerationTask.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        if locked is None:
            raise VoiceGenerationNotFoundError
        shot = _lock_shot(session, workspace_id, locked.shot_id)
        _reject_cancelled_production(
            session,
            workspace_id,
            content_idea_id=locked.content_idea_id,
            breakdown_id=shot.breakdown_id,
            production_job_id=locked.production_job_id,
        )
        _recover_stale(session, locked.shot_id)
        session.refresh(locked)
        if locked.status == "queued":
            return "resume", True
        if locked.status == "running":
            return "reuse", present_task(locked)
        if locked.status == "succeeded":
            return "reuse", present_task(locked)
        if locked.retry_count >= _MAX_RETRY:
            raise VoiceGenerationRetryLimitError
        hold_state = _hold_audio_state(locked)
        if hold_state == "invalid" or locked.error_code == _INVALID:
            _delete_hold(locked)
            hold_state = "missing"
        save_only = hold_state == "valid" and locked.error_code == _SAVE
        unknown = locked.error_code == _UNKNOWN
        if unknown and not payload.confirm_unknown_result:
            raise VoiceGenerationRetryBlockedError
        if not save_only and not describe_voice(settings).configured:
            raise VoiceNotConfiguredError
        locked.retry_count += 1
        locked.status = "queued"
        locked.error_code = None
        locked.error_message = None
        locked.finished_at = None
        session.flush()
        return "run", save_only

    kind, value = _write(session, _prepare)
    session.commit()
    if kind == "reuse":
        return value  # type: ignore[return-value]
    if kind == "resume":
        return _run_task(
            session,
            workspace_id,
            task.id,
            settings=settings,
            allow_provider=True,
        )
    return _run_task(
        session,
        workspace_id,
        task.id,
        settings=settings,
        allow_provider=not bool(value),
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

    def _action() -> list[ProductionVoiceShotResponse]:
        _lock_readable_scope(session, workspace_id, job.project_id, job.content_idea_id)
        items = [_present_shot_voice(session, shot, job) for shot in shots]
        session.flush()
        return items

    items = _write(session, _action)
    session.commit()
    if job.status == "cancelled":
        items = [item.model_copy(update={"can_retry": False}) for item in items]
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

    def _guard() -> None:
        _lock_writable_scope(session, workspace_id, job.project_id, job.content_idea_id)
        current = _require_job(session, workspace_id, job_id)
        if current.status == "cancelled":
            raise VideoProductionCancelledError

    _write(session, _guard)
    session.commit()
    if not describe_voice(settings).configured:
        raise VoiceNotConfiguredError
    shots = _job_shots(session, job)
    for shot in shots:
        current_narration = shot.narration.strip()
        ready = _latest_ready_audio_task(session, shot.id, current_narration)
        latest = _latest_task_for_job(session, shot.id, job.id)
        current_success = (
            latest is not None
            and latest.status == "succeeded"
            and _asset_ready(session, latest.asset_id)
            and _task_matches_narration(latest, current_narration)
        )
        if current_success:
            continue
        if not payload.confirm_regenerate and ready is not None:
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
        if not payload.confirm_regenerate and (
            (latest is not None and latest.status == "succeeded")
            or (ready is None and _latest_succeeded_task(session, shot.id) is not None)
        ):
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
    current = session.scalar(
        select(VoiceGenerationTask).where(
            VoiceGenerationTask.id == task_id,
            VoiceGenerationTask.workspace_id == workspace_id,
        )
    )
    if current is None:
        raise VoiceGenerationNotFoundError

    def _mark_running() -> tuple[str, VoiceGenerationTask]:
        _lock_writable_scope(session, workspace_id, current.project_id, current.content_idea_id)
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
            return "done", task
        shot = _lock_shot(session, workspace_id, task.shot_id)
        _reject_cancelled_production(
            session,
            workspace_id,
            content_idea_id=task.content_idea_id,
            breakdown_id=shot.breakdown_id,
            production_job_id=task.production_job_id,
        )
        if task.status == "running" and task.started_at is not None:
            started = task.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - started < _STALE_RUNNING:
                return "done", task
        now = datetime.now(timezone.utc)
        task.status = "running"
        task.started_at = now
        hold_state = _hold_audio_state(task)
        if hold_state == "invalid":
            _delete_hold(task)
            hold_state = "missing"
        if hold_state != "valid" and allow_provider:
            task.provider_call_count += 1
        session.flush()
        return "run", task

    try:
        phase, task = _write(session, _mark_running)
    except (WorkflowProjectArchivedError, WorkflowIdeaArchivedError):
        session.rollback()
        failed = session.get(VoiceGenerationTask, task_id)
        if failed is None:
            raise
        return _fail(session, failed, "voice_generation_failed", "项目或选题已归档，未调用供应商。")
    except VideoProductionCancelledError:
        session.rollback()
        failed = session.get(VoiceGenerationTask, task_id)
        if failed is not None and failed.status in {"queued", "running"}:
            _fail(session, failed, "voice_generation_failed", "生产任务已取消，未调用供应商。")
        raise
    session.commit()
    if phase == "done":
        return present_task(task)

    payload: bytes | None = None
    stored = None
    try:
        hold_state = _hold_audio_state(task)
        if hold_state == "valid":
            payload = _read_hold(task)
        elif hold_state == "invalid":
            _delete_hold(task)
            raise AssetFileInvalidError
        elif allow_provider:
            payload = synthesize_speech(settings, text=task.narration)
            _write_hold(task, payload)
        else:
            raise VoiceResponseInvalidError("provider result is missing")
        mime, extension, digest = validate_audio_bytes(payload or b"")

        def _persist() -> VoiceGenerationTask:
            _lock_writable_scope(session, workspace_id, task.project_id, task.content_idea_id)
            locked = session.scalar(
                select(VoiceGenerationTask)
                .where(
                    VoiceGenerationTask.id == task_id,
                    VoiceGenerationTask.workspace_id == workspace_id,
                )
                .with_for_update()
            )
            if locked is None:
                raise VoiceGenerationNotFoundError
            shot = _lock_shot(session, workspace_id, locked.shot_id)
            job = None
            if locked.production_job_id is not None:
                job = session.get(VideoProductionJob, locked.production_job_id)
            asset_id = uuid4()
            relative = relative_audio_path(workspace_id, locked.project_id, asset_id, extension)
            nonlocal stored
            stored = write_image_file(
                get_storage_root(),
                relative,
                workspace_id,
                locked.project_id,
                payload or b"",
            )
            asset = create_generated_audio_asset(
                session,
                workspace_id,
                locked.project_id,
                asset_id=asset_id,
                logical_name=f"{shot.shot_key}-voice",
                storage_path=relative,
                byte_size=len(payload or b""),
                audio_format=extension,
                mime_type=mime,
                checksum_sha256=digest,
                duration_ms=_probe_duration_ms(stored),
                content_idea_id=locked.content_idea_id,
                shot_key=shot.shot_key,
                video_task_id=None if job is None else job.video_task_id,
            )
            locked.asset_id = asset.id
            locked.status = "succeeded"
            locked.error_code = None
            locked.error_message = None
            locked.finished_at = datetime.now(timezone.utc)
            session.flush()
            return locked

        saved = _write(session, _persist)
        session.commit()
        _delete_hold(saved)
        return present_task(saved)
    except VoiceProviderTimeoutError:
        return _fail(session, task, _UNKNOWN, "供应商结果不明确，未确认前不会再次调用。")
    except VoiceProviderError:
        return _fail(session, task, "voice_provider_error", "语音合成供应商请求失败。")
    except VoiceHoldStoreError:
        return _fail(session, task, _UNKNOWN, "供应商结果不明确，未确认前不会再次调用。")
    except VoiceResponseInvalidError:
        return _fail(session, task, "voice_response_invalid", "语音合成响应无法使用。")
    except (AssetFileInvalidError, AssetFileTooLargeError):
        if stored is not None:
            delete_image_file(stored)
        _delete_hold(task)
        return _fail(session, task, _INVALID, "生成结果不是可保存的音频。")
    except VoiceGenerationLockTimeoutError:
        if stored is not None:
            delete_image_file(stored)
        session.rollback()
        held_task = session.get(VoiceGenerationTask, task_id)
        if held_task is not None and _has_recoverable_result(held_task) and held_task.asset_id is None:
            return _fail(session, held_task, _SAVE, "音频已生成，但保存失败。可安全重试保存。")
        raise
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
    current = session.get(VoiceGenerationTask, task.id)
    if current is None:
        raise VoiceGenerationNotFoundError

    def _action() -> VoiceGenerationTask:
        _lock_readable_scope(session, current.workspace_id, current.project_id, current.content_idea_id)
        locked = session.scalar(
            select(VoiceGenerationTask)
            .where(
                VoiceGenerationTask.id == current.id,
                VoiceGenerationTask.workspace_id == current.workspace_id,
            )
            .with_for_update()
        )
        if locked is None:
            raise VoiceGenerationNotFoundError
        locked.status = "failed"
        locked.error_code = code
        locked.error_message = message
        locked.finished_at = datetime.now(timezone.utc)
        session.flush()
        return locked

    locked = _write(session, _action)
    session.commit()
    return present_task(locked)


def _load_shot(session: Session, workspace_id: UUID, shot_id: UUID) -> ScriptShot:
    shot = session.scalar(
        select(ScriptShot).where(ScriptShot.id == shot_id, ScriptShot.workspace_id == workspace_id)
    )
    if shot is None:
        raise ShotNotFoundError
    return shot


def _lock_shot(session: Session, workspace_id: UUID, shot_id: UUID) -> ScriptShot:
    shot = session.scalar(
        select(ScriptShot)
        .where(ScriptShot.id == shot_id, ScriptShot.workspace_id == workspace_id)
        .with_for_update()
    )
    if shot is None:
        raise ShotNotFoundError
    return shot


def _reject_cancelled_production(
    session: Session,
    workspace_id: UUID,
    *,
    content_idea_id: UUID,
    breakdown_id: UUID,
    production_job_id: UUID | None,
) -> None:
    if production_job_id is not None:
        job = session.scalar(
            select(VideoProductionJob).where(
                VideoProductionJob.id == production_job_id,
                VideoProductionJob.workspace_id == workspace_id,
            )
        )
        if job is None:
            raise VideoProductionNotFoundError
        if job.status == "cancelled":
            raise VideoProductionCancelledError
        return
    jobs = list(
        session.scalars(
            select(VideoProductionJob).where(
                VideoProductionJob.workspace_id == workspace_id,
                VideoProductionJob.content_idea_id == content_idea_id,
                VideoProductionJob.breakdown_id == breakdown_id,
            )
        ).all()
    )
    if jobs and all(job.status == "cancelled" for job in jobs):
        raise VideoProductionCancelledError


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


def _present_shot_voice(
    session: Session,
    shot: ScriptShot,
    job: VideoProductionJob,
) -> ProductionVoiceShotResponse:
    _recover_stale(session, shot.id)
    current_narration = shot.narration.strip()
    latest = _latest_task_for_job(session, shot.id, job.id)
    if latest is None:
        ready = _latest_ready_audio_task(session, shot.id, current_narration)
        if ready is not None:
            presented = present_task(ready)
            return ProductionVoiceShotResponse(
                shot_id=shot.id,
                sequence_no=shot.sequence_no,
                shot_key=shot.shot_key,
                narration=shot.narration,
                status="succeeded",
                asset_id=presented.asset_id,
                task_id=presented.id,
                error_code=None,
                error_message=None,
                can_retry=False,
                retry_requires_confirmation=False,
            )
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
    stale_success = status == "succeeded" and not _task_matches_narration(latest, current_narration)
    if status == "succeeded" and (stale_success or not _asset_ready(session, presented.asset_id)):
        status = "missing"
    return ProductionVoiceShotResponse(
        shot_id=shot.id,
        sequence_no=shot.sequence_no,
        shot_key=shot.shot_key,
        narration=shot.narration,
        status=status,
        asset_id=presented.asset_id if status == "succeeded" else None,
        task_id=None if stale_success else presented.id,
        error_code=None if stale_success else presented.error_code,
        error_message=None if stale_success else presented.error_message,
        can_retry=False if stale_success else presented.can_retry,
        retry_requires_confirmation=False if stale_success else presented.retry_requires_confirmation,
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


def _latest_task_for_job(session: Session, shot_id: UUID, job_id: UUID) -> VoiceGenerationTask | None:
    return session.scalar(
        select(VoiceGenerationTask)
        .where(
            VoiceGenerationTask.shot_id == shot_id,
            VoiceGenerationTask.production_job_id == job_id,
        )
        .order_by(VoiceGenerationTask.created_at.desc(), VoiceGenerationTask.id.desc())
        .limit(1)
    )


def _task_matches_narration(task: VoiceGenerationTask, narration: str) -> bool:
    return task.narration.strip() == narration.strip()


def _latest_succeeded_task(session: Session, shot_id: UUID) -> VoiceGenerationTask | None:
    return session.scalar(
        select(VoiceGenerationTask)
        .where(
            VoiceGenerationTask.shot_id == shot_id,
            VoiceGenerationTask.status == "succeeded",
        )
        .order_by(VoiceGenerationTask.created_at.desc(), VoiceGenerationTask.id.desc())
        .limit(1)
    )


def _latest_ready_audio_task(
    session: Session,
    shot_id: UUID,
    narration: str,
) -> VoiceGenerationTask | None:
    expected = narration.strip()
    tasks = session.scalars(
        select(VoiceGenerationTask)
        .where(
            VoiceGenerationTask.shot_id == shot_id,
            VoiceGenerationTask.status == "succeeded",
        )
        .order_by(VoiceGenerationTask.created_at.desc(), VoiceGenerationTask.id.desc())
    ).all()
    for task in tasks:
        if _task_matches_narration(task, expected) and _asset_ready(session, task.asset_id):
            return task
    return None


def _has_live_production_job(
    session: Session,
    workspace_id: UUID,
    content_idea_id: UUID,
    breakdown_id: UUID,
) -> bool:
    job_id = session.scalar(
        select(VideoProductionJob.id).where(
            VideoProductionJob.workspace_id == workspace_id,
            VideoProductionJob.content_idea_id == content_idea_id,
            VideoProductionJob.breakdown_id == breakdown_id,
            VideoProductionJob.status != "cancelled",
        )
    )
    return job_id is not None


def _bound_to_cancelled_job(
    session: Session,
    workspace_id: UUID,
    task: VoiceGenerationTask,
) -> bool:
    if task.production_job_id is None:
        return False
    job = session.scalar(
        select(VideoProductionJob).where(
            VideoProductionJob.id == task.production_job_id,
            VideoProductionJob.workspace_id == workspace_id,
        )
    )
    return job is not None and job.status == "cancelled"


def _release_cancelled_queued_task(session: Session, workspace_id: UUID, shot_id: UUID) -> None:
    active = _active_task(session, shot_id)
    if active is None or active.status != "queued":
        return
    if not _bound_to_cancelled_job(session, workspace_id, active):
        return
    active.status = "failed"
    active.error_code = "voice_generation_failed"
    active.error_message = "生产任务已取消，未调用供应商。"
    active.finished_at = datetime.now(timezone.utc)
    session.flush()


def _latest_owned_task(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
    production_job_id: UUID | None,
    live_job: bool,
) -> VoiceGenerationTask | None:
    if production_job_id is not None:
        return _latest_task_for_job(session, shot_id, production_job_id)
    tasks = session.scalars(
        select(VoiceGenerationTask)
        .where(VoiceGenerationTask.shot_id == shot_id)
        .order_by(VoiceGenerationTask.created_at.desc(), VoiceGenerationTask.id.desc())
    ).all()
    for task in tasks:
        if live_job and _bound_to_cancelled_job(session, workspace_id, task):
            continue
        return task
    return None


def _idempotency_reusable(
    session: Session,
    workspace_id: UUID,
    existing: VoiceGenerationTask,
    shot_id: UUID,
    production_job_id: UUID | None,
    live_job: bool,
) -> bool:
    if existing.shot_id != shot_id:
        return True
    if _bound_to_cancelled_job(session, workspace_id, existing) and (
        production_job_id is not None or live_job
    ):
        return False
    if (
        production_job_id is not None
        and existing.production_job_id is not None
        and existing.production_job_id != production_job_id
    ):
        return False
    return True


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
    return _hold_audio_state(task) == "valid"


def _queue_invalid_recovery(task: VoiceGenerationTask, settings: Settings) -> bool:
    if task.status != "failed" or task.error_code != _INVALID or task.retry_count >= _MAX_RETRY:
        return False
    _delete_hold(task)
    if not describe_voice(settings).configured:
        raise VoiceNotConfiguredError
    task.retry_count += 1
    task.status = "queued"
    task.error_code = None
    task.error_message = None
    task.finished_at = None
    return True


def _hold_audio_state(task: VoiceGenerationTask) -> str:
    try:
        path = _hold_path(task)
    except AssetPathInvalidError:
        return "missing"
    if not path.is_file() or path.is_symlink():
        return "missing"
    payload = path.read_bytes()
    if not payload:
        return "invalid"
    try:
        validate_audio_bytes(payload)
    except (AssetFileInvalidError, AssetFileTooLargeError):
        return "invalid"
    return "valid"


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
        raise VoiceHoldStoreError("provider result could not be stored") from None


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
    hold_state = _hold_audio_state(task)
    if hold_state == "valid":
        task.status = "failed"
        task.error_code = _SAVE
        task.error_message = "音频已生成，但保存未完成。可安全重试保存。"
    elif hold_state == "invalid":
        _delete_hold(task)
        task.status = "failed"
        task.error_code = _INVALID
        task.error_message = "生成结果不是可保存的音频。"
    else:
        task.status = "failed"
        task.error_code = _UNKNOWN
        task.error_message = "供应商结果不明确，未确认前不会再次调用。"
    task.finished_at = datetime.now(timezone.utc)
    session.flush()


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
