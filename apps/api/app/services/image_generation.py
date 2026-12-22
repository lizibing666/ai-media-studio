"""Queue, run, and persist one image generation task per shot action."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import (
    ImageGenerationTask,
    Project,
    ScriptShot,
    ShotAssetLink,
    ShotMaterialRequirement,
)
from app.schemas.image_generation import (
    ImageGenerateRequest,
    ImageGenerationTaskResponse,
    ImageRetryRequest,
)
from app.schemas.shot_breakdown import ShotAssetLinkRequest
from app.services.asset_files import (
    AssetFileInvalidError,
    AssetFileTooLargeError,
    delete_image_file,
    relative_image_path,
    validate_image_bytes,
    write_image_file,
)
from app.services.assets import AssetPathInvalidError, create_generated_asset, ensure_storage_path, get_storage_root
from app.services.image_adapter import (
    ImageDownloadError,
    ImageNotConfiguredError,
    ImageProviderError,
    ImageProviderTimeoutError,
    ImageResponseInvalidError,
    describe_image,
    download_image,
    generate_image,
)
from app.services.shot_breakdown import ShotAssetMismatchError, ShotNotFoundError, link_shot_asset
from app.services.workflow_locks import (
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

_STALE_RUNNING = timedelta(seconds=180)
_MAX_RETRY = 3
_UNKNOWN = "image_provider_result_unknown"
_DOWNLOAD = "image_download_failed"
_INVALID = "image_file_invalid"


class ImageGenerationNotFoundError(Exception):
    code = "image_generation_not_found"


class ImageGenerationRetryBlockedError(Exception):
    code = "image_generation_retry_blocked"


class ImageGenerationRetryLimitError(Exception):
    code = "image_generation_retry_limit"


class ImageGenerationConfirmRequiredError(Exception):
    code = "image_generation_confirm_required"


def start_shot_generation(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
    payload: ImageGenerateRequest,
    *,
    settings: Settings,
) -> ImageGenerationTaskResponse:
    shot = _lock_shot(session, workspace_id, shot_id)
    _require_editable_project(session, workspace_id, shot.project_id)
    _recover_stale(session, shot.id)
    active = _active_task(session, shot.id)
    if active is not None:
        return present_task(active)
    if payload.idempotency_key:
        existing = session.scalar(
            select(ImageGenerationTask).where(
                ImageGenerationTask.workspace_id == workspace_id,
                ImageGenerationTask.idempotency_key == payload.idempotency_key,
            )
        )
        if existing is not None:
            return present_task(existing)
    latest = _latest_task(session, shot.id)
    if latest is not None and latest.status == "failed":
        return present_task(latest)
    if latest is not None and latest.status == "succeeded" and not payload.confirm_regenerate:
        if _shot_has_asset(session, shot.id, latest.asset_id):
            return present_task(latest)
        raise ImageGenerationConfirmRequiredError
    if not describe_image(settings).configured:
        raise ImageNotConfiguredError
    prompt = _prompt_for_shot(session, shot)
    runtime = describe_image(settings)
    task = ImageGenerationTask(
        workspace_id=workspace_id,
        project_id=shot.project_id,
        content_idea_id=shot.content_idea_id,
        shot_id=shot.id,
        status="queued",
        prompt=prompt,
        provider=runtime.provider,
        model=runtime.model,
        image_count=1,
        idempotency_key=payload.idempotency_key,
        retry_count=0,
        provider_call_count=0,
        download_attempt_count=0,
    )
    session.add(task)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        replay = _active_task(session, shot.id) or (
            session.scalar(
                select(ImageGenerationTask).where(
                    ImageGenerationTask.workspace_id == workspace_id,
                    ImageGenerationTask.idempotency_key == payload.idempotency_key,
                )
            )
            if payload.idempotency_key
            else None
        )
        if replay is None:
            raise
        return present_task(replay)
    return _run_task(session, workspace_id, task.id, settings=settings, allow_provider=True)


def get_shot_generation(
    session: Session,
    workspace_id: UUID,
    shot_id: UUID,
) -> ImageGenerationTaskResponse:
    shot = session.scalar(
        select(ScriptShot).where(ScriptShot.id == shot_id, ScriptShot.workspace_id == workspace_id)
    )
    if shot is None:
        raise ShotNotFoundError
    _recover_stale(session, shot.id)
    latest = _latest_task(session, shot.id)
    if latest is None:
        raise ImageGenerationNotFoundError
    session.commit()
    return present_task(latest)


def get_generation_task(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
) -> ImageGenerationTaskResponse:
    task = session.scalar(
        select(ImageGenerationTask).where(
            ImageGenerationTask.id == task_id,
            ImageGenerationTask.workspace_id == workspace_id,
        )
    )
    if task is None:
        raise ImageGenerationNotFoundError
    _recover_stale(session, task.shot_id)
    session.refresh(task)
    session.commit()
    return present_task(task)


def retry_generation(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    payload: ImageRetryRequest,
    *,
    settings: Settings,
) -> ImageGenerationTaskResponse:
    task = session.scalar(
        select(ImageGenerationTask)
        .where(
            ImageGenerationTask.id == task_id,
            ImageGenerationTask.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if task is None:
        raise ImageGenerationNotFoundError
    _recover_stale(session, task.shot_id)
    session.refresh(task)
    if task.status in {"queued", "running"}:
        return present_task(task)
    if task.status == "succeeded":
        return present_task(task)
    if task.retry_count >= _MAX_RETRY:
        raise ImageGenerationRetryLimitError
    download_only = _has_recoverable_result(task) and task.error_code in {_DOWNLOAD, _INVALID}
    unknown = task.error_code == _UNKNOWN
    if unknown and not payload.confirm_unknown_result:
        raise ImageGenerationRetryBlockedError
    if not download_only and not describe_image(settings).configured:
        raise ImageNotConfiguredError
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
        allow_provider=not download_only,
    )


def present_task(task: ImageGenerationTask) -> ImageGenerationTaskResponse:
    unknown = task.status == "failed" and task.error_code == _UNKNOWN
    can_retry = task.status == "failed" and task.retry_count < _MAX_RETRY
    return ImageGenerationTaskResponse(
        id=task.id,
        shot_id=task.shot_id,
        project_id=task.project_id,
        content_idea_id=task.content_idea_id,
        status=task.status,
        prompt=task.prompt,
        provider=task.provider,
        model=task.model,
        image_count=task.image_count,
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
) -> ImageGenerationTaskResponse:
    task = session.scalar(
        select(ImageGenerationTask)
        .where(
            ImageGenerationTask.id == task_id,
            ImageGenerationTask.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    if task is None:
        raise ImageGenerationNotFoundError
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
        elif task.provider_result_url:
            task.download_attempt_count += 1
            session.commit()
            payload = download_image(task.provider_result_url)
            _write_hold(task, payload)
        elif allow_provider:
            task.provider_call_count += 1
            session.commit()
            result = generate_image(settings, prompt=task.prompt)
            if result.payload:
                payload = result.payload
                _write_hold(task, payload)
            elif result.url:
                task.provider_result_url = result.url
                session.commit()
                task.download_attempt_count += 1
                session.commit()
                payload = download_image(result.url)
                _write_hold(task, payload)
            else:
                raise ImageResponseInvalidError("provider returned no image")
        else:
            raise ImageDownloadError("provider result is missing")
        mime, extension, digest = validate_image_bytes(payload or b"")
        shot = _lock_shot(session, workspace_id, task.shot_id)
        asset_id = uuid4()
        relative = relative_image_path(workspace_id, task.project_id, asset_id, extension)
        stored = write_image_file(
            get_storage_root(),
            relative,
            workspace_id,
            task.project_id,
            payload or b"",
        )
        asset = create_generated_asset(
            session,
            workspace_id,
            task.project_id,
            asset_id=asset_id,
            logical_name=f"{shot.shot_key}-ai",
            storage_path=relative,
            byte_size=len(payload or b""),
            image_format=extension,
            mime_type=mime,
            checksum_sha256=digest,
            content_idea_id=task.content_idea_id,
            shot_key=shot.shot_key,
        )
        link_shot_asset(
            session,
            workspace_id,
            shot.id,
            ShotAssetLinkRequest(asset_id=asset.id),
        )
        task.asset_id = asset.id
        task.status = "succeeded"
        task.error_code = None
        task.error_message = None
        task.finished_at = datetime.now(timezone.utc)
        session.commit()
        _delete_hold(task)
        return present_task(task)
    except ImageProviderTimeoutError:
        return _fail(session, task, _UNKNOWN, "供应商结果不明确，未确认前不会再次调用。")
    except ImageProviderError:
        return _fail(session, task, "image_provider_error", "图片生成供应商请求失败。")
    except ImageResponseInvalidError:
        return _fail(session, task, "image_response_invalid", "图片生成响应无法使用。")
    except ImageDownloadError:
        if stored is not None:
            delete_image_file(stored)
        return _fail(session, task, _DOWNLOAD, "图片已生成，但下载失败。可安全重试下载。")
    except (AssetFileInvalidError, AssetFileTooLargeError):
        if stored is not None:
            delete_image_file(stored)
        return _fail(session, task, _INVALID, "生成结果不是可保存的图片。")
    except (ShotAssetMismatchError, ShotNotFoundError):
        if stored is not None:
            delete_image_file(stored)
        return _fail(session, task, "shot_asset_mismatch", "生成素材无法关联到当前镜头。")
    except Exception:
        if stored is not None:
            delete_image_file(stored)
        session.rollback()
        task = session.get(ImageGenerationTask, task_id)
        if task is None:
            raise
        if _has_recoverable_result(task) and task.asset_id is None:
            return _fail(session, task, _DOWNLOAD, "图片已生成，但保存失败。可安全重试下载。")
        if task.provider_call_count > 0 and not _has_recoverable_result(task) and task.asset_id is None:
            return _fail(session, task, _UNKNOWN, "供应商结果不明确，未确认前不会再次调用。")
        return _fail(session, task, "image_generation_failed", "图片生成任务失败。")


def _fail(
    session: Session,
    task: ImageGenerationTask,
    code: str,
    message: str,
) -> ImageGenerationTaskResponse:
    session.rollback()
    locked = session.scalar(
        select(ImageGenerationTask).where(ImageGenerationTask.id == task.id).with_for_update()
    )
    if locked is None:
        raise ImageGenerationNotFoundError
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


def _prompt_for_shot(session: Session, shot: ScriptShot) -> str:
    requirement = session.scalar(
        select(ShotMaterialRequirement).where(ShotMaterialRequirement.shot_id == shot.id)
    )
    prompt = (requirement.image_prompt if requirement is not None else shot.image_prompt).strip()
    if not prompt:
        prompt = shot.image_prompt.strip()
    return prompt


def _active_task(session: Session, shot_id: UUID) -> ImageGenerationTask | None:
    return session.scalar(
        select(ImageGenerationTask).where(
            ImageGenerationTask.shot_id == shot_id,
            ImageGenerationTask.status.in_(("queued", "running")),
        )
    )


def _latest_task(session: Session, shot_id: UUID) -> ImageGenerationTask | None:
    return session.scalar(
        select(ImageGenerationTask)
        .where(ImageGenerationTask.shot_id == shot_id)
        .order_by(ImageGenerationTask.created_at.desc(), ImageGenerationTask.id.desc())
        .limit(1)
    )


def _shot_has_asset(session: Session, shot_id: UUID, asset_id: UUID | None) -> bool:
    if asset_id is None:
        return False
    link = session.scalar(
        select(ShotAssetLink).where(
            ShotAssetLink.shot_id == shot_id,
            ShotAssetLink.asset_id == asset_id,
        )
    )
    return link is not None


def _hold_relative(task: ImageGenerationTask) -> str:
    return f"assets/{task.workspace_id}/{task.project_id}/{task.id}.hold"


def _hold_path(task: ImageGenerationTask) -> Path:
    relative = _hold_relative(task)
    root = get_storage_root()
    ensure_storage_path(root, relative, task.workspace_id, task.project_id)
    return root.joinpath(*relative.split("/"))


def _has_recoverable_result(task: ImageGenerationTask) -> bool:
    if task.provider_result_url:
        return True
    try:
        path = _hold_path(task)
    except AssetPathInvalidError:
        return False
    return path.is_file() and not path.is_symlink()


def _write_hold(task: ImageGenerationTask, payload: bytes) -> None:
    path = _hold_path(task)
    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    flags_path = path
    try:
        with flags_path.open("xb") as handle:
            handle.write(payload)
            handle.flush()
    except FileExistsError:
        return
    except OSError:
        raise ImageDownloadError("provider result could not be stored") from None


def _read_hold(task: ImageGenerationTask) -> bytes | None:
    try:
        path = _hold_path(task)
    except AssetPathInvalidError:
        return None
    if not path.is_file() or path.is_symlink():
        return None
    payload = path.read_bytes()
    return payload or None


def _delete_hold(task: ImageGenerationTask) -> None:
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
        task.error_code = _DOWNLOAD
        task.error_message = "图片已生成，但下载未完成。可安全重试下载。"
    else:
        task.status = "failed"
        task.error_code = _UNKNOWN
        task.error_message = "供应商结果不明确，未确认前不会再次调用。"
    task.finished_at = datetime.now(timezone.utc)
    session.commit()
