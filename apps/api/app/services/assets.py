"""Asset metadata commands. Registration does not read, create, or delete files."""

import re
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ArtifactVersion, Asset, ContentIdea, Project, VideoTask
from app.schemas.asset import ASSET_KINDS, AssetCreate, AssetResponse
from app.services.projects import ProjectNotFoundError, get_project, lock_project
from app.services.video_tasks import (
    ProjectArchivedError,
    TaskNotFoundError,
    get_task,
    lock_task,
)

_PATH_SEGMENT = re.compile(r"[A-Za-z0-9._-]+")
_STORAGE_ROOTS = frozenset({"projects", "audio", "videos", "covers", "assets"})
_PATH_CONSTRAINT = "uq_assets_workspace_storage_path"
_TASK_VERSION_CONSTRAINT = "uq_assets_task_logical_version"
_PROJECT_VERSION_CONSTRAINT = "uq_assets_project_logical_version"


class AssetNotFoundError(Exception):
    pass


class AssetArchivedError(Exception):
    pass


class AssetProjectMismatchError(Exception):
    pass


class AssetExecutionBindingError(Exception):
    pass


class AssetOriginInvalidError(Exception):
    pass


class AssetKindInvalidError(Exception):
    pass


class AssetPathInvalidError(Exception):
    pass


class AssetUpdateEmptyError(Exception):
    pass


class TaskArchivedError(Exception):
    pass


class AssetTaskConflictError(Exception):
    pass


class AssetPathConflictError(Exception):
    pass


class AssetVersionConflictError(Exception):
    pass


class AssetIdeaInvalidError(Exception):
    pass


class AssetShotInvalidError(Exception):
    pass


class AssetReviewBlockedError(Exception):
    pass


class AssetScriptRequiredError(Exception):
    pass


class AssetFileRequiredError(Exception):
    pass


def get_storage_root() -> Path:
    """Project storage directory chosen by the server, never by the request."""
    return Path(__file__).resolve().parents[4] / "storage"


def ensure_storage_path(
    storage_root: Path,
    relative: str,
    workspace_id: UUID,
    project_id: UUID,
) -> None:
    """Reject a relative path that escapes the real storage directory.

    A later upload must run this check again. Passing it here does not create
    the file or authorize a future write.
    """
    parts = _storage_parts(relative, workspace_id, project_id)
    root = storage_root.resolve()
    if not root.is_dir():
        raise AssetPathInvalidError
    current = root
    for index, part in enumerate(parts):
        candidate = current / part
        if not candidate.exists() and not candidate.is_symlink():
            if not current.is_dir():
                raise AssetPathInvalidError
            return
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError):
            raise AssetPathInvalidError from None
        if not _is_inside(root, resolved):
            raise AssetPathInvalidError
        if index < len(parts) - 1 and not resolved.is_dir():
            raise AssetPathInvalidError
        current = resolved


def create_asset(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    payload: AssetCreate,
) -> Asset:
    if payload.kind not in ASSET_KINDS:
        raise AssetKindInvalidError
    ensure_storage_path(get_storage_root(), payload.storage_path, workspace_id, project_id)
    task_id = payload.video_task_id
    if task_id is not None:
        task_project_id = _task_project_id(session, workspace_id, task_id)
        if task_project_id != project_id:
            raise AssetProjectMismatchError
    project = lock_project(session, workspace_id, project_id)
    if project.status == "archived":
        raise ProjectArchivedError
    task: VideoTask | None = None
    if task_id is not None:
        task = lock_task(session, workspace_id, task_id)
        if task.project_id != project.id or task.workspace_id != workspace_id:
            raise AssetProjectMismatchError
        if task.status == "cancelled":
            raise TaskArchivedError
    version = _next_version(
        session,
        workspace_id=workspace_id,
        project_id=project.id,
        kind=payload.kind,
        logical_name=payload.logical_name,
        video_task_id=None if task is None else task.id,
    )
    asset = Asset(
        workspace_id=workspace_id,
        project_id=project.id,
        video_task_id=None if task is None else task.id,
        task_execution_id=None,
        kind=payload.kind,
        logical_name=payload.logical_name,
        version=version,
        storage_path=payload.storage_path,
        byte_size=payload.byte_size,
        format=payload.format,
        origin="manual",
        status="active",
        checksum_sha256=payload.checksum_sha256,
        duration_ms=payload.duration_ms,
        content_idea_id=None,
        shot_key=None,
        mime_type=None,
    )
    session.add(asset)
    _flush_asset(session)
    return asset


def list_project_assets(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    page: int,
    page_size: int,
    kind: str | None,
    status: str | None,
    video_task_id: UUID | None,
    content_idea_id: UUID | None = None,
) -> tuple[list[Asset], int]:
    get_project(session, workspace_id, project_id)
    return _list_assets(
        session,
        workspace_id,
        project_id=project_id,
        task_id=None,
        page=page,
        page_size=page_size,
        kind=kind,
        status=status,
        video_task_id=video_task_id,
        content_idea_id=content_idea_id,
    )


def list_task_assets(
    session: Session,
    workspace_id: UUID,
    task_id: UUID,
    *,
    page: int,
    page_size: int,
    kind: str | None,
    status: str | None,
    video_task_id: UUID | None,
) -> tuple[list[Asset], int]:
    get_task(session, workspace_id, task_id)
    return _list_assets(
        session,
        workspace_id,
        project_id=None,
        task_id=task_id,
        page=page,
        page_size=page_size,
        kind=kind,
        status=status,
        video_task_id=video_task_id,
    )


def get_asset(session: Session, workspace_id: UUID, asset_id: UUID) -> Asset:
    asset = session.scalar(
        select(Asset).where(
            Asset.id == asset_id,
            Asset.workspace_id == workspace_id,
        )
    )
    if asset is None:
        raise AssetNotFoundError
    return asset


def update_asset(
    session: Session,
    workspace_id: UUID,
    asset_id: UUID,
    changes: dict[str, object],
) -> Asset:
    asset = _lock_asset_for_write(session, workspace_id, asset_id)
    if asset.status == "archived":
        raise AssetArchivedError
    if not changes:
        raise AssetUpdateEmptyError
    for key, value in changes.items():
        setattr(asset, key, value)
    _flush_asset(session)
    return asset


def archive_asset(session: Session, workspace_id: UUID, asset_id: UUID) -> Asset:
    asset = _lock_asset_for_write(session, workspace_id, asset_id)
    if asset.status == "archived":
        return asset
    asset.status = "archived"
    _flush_asset(session)
    return asset


def link_asset(
    session: Session,
    workspace_id: UUID,
    asset_id: UUID,
    video_task_id: UUID,
) -> Asset:
    project_id = _asset_project_id(session, workspace_id, asset_id)
    task_project_id = _task_project_id(session, workspace_id, video_task_id)
    if task_project_id != project_id:
        raise AssetProjectMismatchError
    project = lock_project(session, workspace_id, project_id)
    task = lock_task(session, workspace_id, video_task_id)
    if task.project_id != project.id or task.workspace_id != workspace_id:
        raise AssetProjectMismatchError
    asset = lock_asset(session, workspace_id, asset_id)
    _recheck_asset(asset, project)
    if asset.status == "archived":
        raise AssetArchivedError
    if asset.video_task_id == task.id:
        return asset
    if project.status == "archived":
        raise ProjectArchivedError
    if task.status == "cancelled":
        raise TaskArchivedError
    if asset.video_task_id is not None:
        raise AssetTaskConflictError
    asset.video_task_id = task.id
    _flush_asset(session)
    return asset


def unlink_asset(session: Session, workspace_id: UUID, asset_id: UUID) -> Asset:
    asset = _lock_asset_for_write(session, workspace_id, asset_id)
    if asset.status == "archived":
        raise AssetArchivedError
    if asset.task_execution_id is not None:
        raise AssetExecutionBindingError
    if asset.video_task_id is None:
        return asset
    asset.video_task_id = None
    _flush_asset(session)
    return asset


def _list_assets(
    session: Session,
    workspace_id: UUID,
    *,
    project_id: UUID | None,
    task_id: UUID | None,
    page: int,
    page_size: int,
    kind: str | None,
    status: str | None,
    video_task_id: UUID | None,
    content_idea_id: UUID | None = None,
) -> tuple[list[Asset], int]:
    filters = [Asset.workspace_id == workspace_id]
    if project_id is not None:
        filters.append(Asset.project_id == project_id)
    if task_id is not None:
        filters.append(Asset.video_task_id == task_id)
    if video_task_id is not None:
        filters.append(Asset.video_task_id == video_task_id)
    if content_idea_id is not None:
        filters.append(Asset.content_idea_id == content_idea_id)
    if kind is not None:
        filters.append(Asset.kind == kind)
    if status is None:
        filters.append(Asset.status != "archived")
    else:
        filters.append(Asset.status == status)
    total = session.scalar(select(func.count()).select_from(Asset).where(*filters)) or 0
    rows = session.scalars(
        select(Asset)
        .where(*filters)
        .order_by(Asset.created_at.desc(), Asset.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), int(total)


def _lock_asset_for_write(session: Session, workspace_id: UUID, asset_id: UUID) -> Asset:
    project_id = _asset_project_id(session, workspace_id, asset_id)
    project = lock_project(session, workspace_id, project_id)
    task_id = session.scalar(
        select(Asset.video_task_id).where(
            Asset.id == asset_id,
            Asset.workspace_id == workspace_id,
            Asset.project_id == project.id,
        )
    )
    if task_id is not None:
        task = lock_task(session, workspace_id, task_id)
        if task.project_id != project.id or task.workspace_id != workspace_id:
            raise AssetNotFoundError
    asset = lock_asset(session, workspace_id, asset_id)
    _recheck_asset(asset, project)
    if asset.video_task_id != task_id:
        raise AssetNotFoundError
    return asset


def lock_asset(session: Session, workspace_id: UUID, asset_id: UUID) -> Asset:
    asset = session.scalar(
        select(Asset)
        .where(
            Asset.id == asset_id,
            Asset.workspace_id == workspace_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if asset is None:
        raise AssetNotFoundError
    return asset


def _asset_project_id(session: Session, workspace_id: UUID, asset_id: UUID) -> UUID:
    project_id = session.scalar(
        select(Asset.project_id).where(
            Asset.id == asset_id,
            Asset.workspace_id == workspace_id,
        )
    )
    if project_id is None:
        raise AssetNotFoundError
    return project_id


def _task_project_id(session: Session, workspace_id: UUID, task_id: UUID) -> UUID:
    project_id = session.scalar(
        select(VideoTask.project_id).where(
            VideoTask.id == task_id,
            VideoTask.workspace_id == workspace_id,
        )
    )
    if project_id is None:
        raise TaskNotFoundError
    return project_id


def _recheck_asset(asset: Asset, project: Project) -> None:
    if asset.project_id != project.id or asset.workspace_id != project.workspace_id:
        raise AssetNotFoundError


def _next_version(
    session: Session,
    *,
    workspace_id: UUID,
    project_id: UUID,
    kind: str,
    logical_name: str,
    video_task_id: UUID | None,
) -> int:
    filters = [
        Asset.workspace_id == workspace_id,
        Asset.kind == kind,
        Asset.logical_name == logical_name,
    ]
    if video_task_id is None:
        filters.append(Asset.project_id == project_id)
        filters.append(Asset.video_task_id.is_(None))
    else:
        filters.append(Asset.video_task_id == video_task_id)
    current = session.scalar(select(func.max(Asset.version)).where(*filters))
    return int(current or 0) + 1


def _storage_parts(relative: str, workspace_id: UUID, project_id: UUID) -> list[str]:
    if (
        relative == ""
        or any(ord(char) < 32 or ord(char) == 127 for char in relative)
        or any(token in relative for token in ("\\", "%", "~", ":"))
        or relative.startswith("/")
    ):
        raise AssetPathInvalidError
    parts = relative.split("/")
    if len(parts) < 4 or any(part in {"", ".", ".."} for part in parts):
        raise AssetPathInvalidError
    if parts[0] not in _STORAGE_ROOTS:
        raise AssetPathInvalidError
    if parts[1] != str(workspace_id) or parts[2] != str(project_id):
        raise AssetPathInvalidError
    if any(_PATH_SEGMENT.fullmatch(part) is None for part in parts[3:]):
        raise AssetPathInvalidError
    return parts


def _is_inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
    except ValueError:
        return False
    return True


def _driver_exception(exc: IntegrityError) -> BaseException | None:
    orig = getattr(exc, "orig", None)
    if not isinstance(orig, BaseException):
        return None
    getter = getattr(type(orig), "driver_exception", None)
    if isinstance(getter, property) and getter.fget is not None:
        try:
            nested = getter.fget(orig)
        except Exception:
            nested = None
        if isinstance(nested, BaseException):
            return nested
    return orig


def _constraint_name(exc: IntegrityError) -> str | None:
    diag = getattr(_driver_exception(exc), "diag", None)
    name = getattr(diag, "constraint_name", None)
    if isinstance(name, str) and name:
        return name
    return None


def _rollback(session: Session) -> None:
    if session.in_transaction():
        session.rollback()


def _flush_asset(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        constraint_name = _constraint_name(exc)
        _rollback(session)
        if constraint_name == _PATH_CONSTRAINT:
            raise AssetPathConflictError from exc
        if constraint_name in {_TASK_VERSION_CONSTRAINT, _PROJECT_VERSION_CONSTRAINT}:
            raise AssetVersionConflictError from exc
        raise


def latest_review(session: Session, workspace_id: UUID, asset_id: UUID) -> ArtifactVersion | None:
    return session.scalar(
        select(ArtifactVersion)
        .where(
            ArtifactVersion.workspace_id == workspace_id,
            ArtifactVersion.asset_id == asset_id,
            ArtifactVersion.artifact_type == "shot_image",
        )
        .order_by(ArtifactVersion.version.desc(), ArtifactVersion.id.desc())
        .limit(1)
    )


def present_asset(session: Session, asset: Asset) -> AssetResponse:
    from app.services.asset_files import file_exists

    review = latest_review(session, asset.workspace_id, asset.id)
    payload = AssetResponse.model_validate(asset)
    return payload.model_copy(
        update={
            "preview_available": file_exists(
                asset.storage_path,
                asset.workspace_id,
                asset.project_id,
            ),
            "review_status": None if review is None else review.status,
            "review_artifact_id": None if review is None else review.id,
        }
    )


def _require_idea(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    idea_id: UUID,
) -> ContentIdea:
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == idea_id,
            ContentIdea.workspace_id == workspace_id,
            ContentIdea.project_id == project_id,
        )
    )
    if idea is None:
        raise AssetIdeaInvalidError
    if idea.status == "archived":
        raise AssetIdeaInvalidError
    return idea


def _normalize_shot_key(shot_key: str | None) -> str | None:
    if shot_key is None:
        return None
    value = shot_key.strip()
    if value == "":
        return None
    if len(value) > 80 or not value[0].isalnum():
        raise AssetShotInvalidError
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
    if any(char not in allowed for char in value):
        raise AssetShotInvalidError
    return value


def link_asset_idea(
    session: Session,
    workspace_id: UUID,
    asset_id: UUID,
    content_idea_id: UUID,
    shot_key: str | None,
) -> Asset:
    asset = _lock_asset_for_write(session, workspace_id, asset_id)
    if asset.status == "archived":
        raise AssetArchivedError
    review = latest_review(session, workspace_id, asset.id)
    if review is not None and review.status in {"submitted", "accepted"}:
        raise AssetReviewBlockedError
    _require_idea(session, workspace_id, asset.project_id, content_idea_id)
    asset.content_idea_id = content_idea_id
    asset.shot_key = _normalize_shot_key(shot_key)
    _flush_asset(session)
    return asset


def create_uploaded_asset(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    asset_id: UUID,
    kind: str,
    logical_name: str,
    storage_path: str,
    byte_size: int,
    image_format: str,
    mime_type: str,
    checksum_sha256: str,
    content_idea_id: UUID | None,
    shot_key: str | None,
) -> Asset:
    if kind not in ASSET_KINDS:
        raise AssetKindInvalidError
    ensure_storage_path(get_storage_root(), storage_path, workspace_id, project_id)
    project = lock_project(session, workspace_id, project_id)
    if project.status == "archived":
        raise ProjectArchivedError
    if content_idea_id is not None:
        _require_idea(session, workspace_id, project.id, content_idea_id)
    version = _next_version(
        session,
        workspace_id=workspace_id,
        project_id=project.id,
        kind=kind,
        logical_name=logical_name,
        video_task_id=None,
    )
    asset = Asset(
        id=asset_id,
        workspace_id=workspace_id,
        project_id=project.id,
        video_task_id=None,
        task_execution_id=None,
        kind=kind,
        logical_name=logical_name,
        version=version,
        storage_path=storage_path,
        byte_size=byte_size,
        format=image_format,
        origin="upload",
        status="active",
        checksum_sha256=checksum_sha256,
        duration_ms=None,
        content_idea_id=content_idea_id,
        shot_key=_normalize_shot_key(shot_key),
        mime_type=mime_type,
    )
    session.add(asset)
    _flush_asset(session)
    return asset


def create_generated_asset(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    asset_id: UUID,
    logical_name: str,
    storage_path: str,
    byte_size: int,
    image_format: str,
    mime_type: str,
    checksum_sha256: str,
    content_idea_id: UUID,
    shot_key: str,
) -> Asset:
    ensure_storage_path(get_storage_root(), storage_path, workspace_id, project_id)
    project = lock_project(session, workspace_id, project_id)
    if project.status == "archived":
        raise ProjectArchivedError
    _require_idea(session, workspace_id, project.id, content_idea_id)
    version = _next_version(
        session,
        workspace_id=workspace_id,
        project_id=project.id,
        kind="material",
        logical_name=logical_name,
        video_task_id=None,
    )
    asset = Asset(
        id=asset_id,
        workspace_id=workspace_id,
        project_id=project.id,
        video_task_id=None,
        task_execution_id=None,
        kind="material",
        logical_name=logical_name,
        version=version,
        storage_path=storage_path,
        byte_size=byte_size,
        format=image_format,
        origin="generate",
        status="active",
        checksum_sha256=checksum_sha256,
        duration_ms=None,
        content_idea_id=content_idea_id,
        shot_key=_normalize_shot_key(shot_key),
        mime_type=mime_type,
    )
    session.add(asset)
    _flush_asset(session)
    return asset


def create_generated_audio_asset(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    asset_id: UUID,
    logical_name: str,
    storage_path: str,
    byte_size: int,
    audio_format: str,
    mime_type: str,
    checksum_sha256: str,
    duration_ms: int | None,
    content_idea_id: UUID,
    shot_key: str,
    video_task_id: UUID | None = None,
) -> Asset:
    ensure_storage_path(get_storage_root(), storage_path, workspace_id, project_id)
    project = lock_project(session, workspace_id, project_id)
    if project.status == "archived":
        raise ProjectArchivedError
    _require_idea(session, workspace_id, project.id, content_idea_id)
    version = _next_version(
        session,
        workspace_id=workspace_id,
        project_id=project.id,
        kind="audio",
        logical_name=logical_name,
        video_task_id=video_task_id,
    )
    asset = Asset(
        id=asset_id,
        workspace_id=workspace_id,
        project_id=project.id,
        video_task_id=video_task_id,
        task_execution_id=None,
        kind="audio",
        logical_name=logical_name,
        version=version,
        storage_path=storage_path,
        byte_size=byte_size,
        format=audio_format,
        origin="generate",
        status="active",
        checksum_sha256=checksum_sha256,
        duration_ms=duration_ms,
        content_idea_id=content_idea_id,
        shot_key=_normalize_shot_key(shot_key),
        mime_type=mime_type,
    )
    session.add(asset)
    _flush_asset(session)
    return asset


def create_rendered_asset(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    asset_id: UUID,
    kind: str,
    origin: str,
    logical_name: str,
    storage_path: str,
    byte_size: int,
    file_format: str,
    mime_type: str,
    checksum_sha256: str,
    duration_ms: int | None,
    content_idea_id: UUID,
    video_task_id: UUID | None = None,
) -> Asset:
    if kind not in ASSET_KINDS:
        raise AssetKindInvalidError
    if origin not in {"ffmpeg", "generate", "manual"}:
        raise AssetOriginInvalidError
    ensure_storage_path(get_storage_root(), storage_path, workspace_id, project_id)
    project = lock_project(session, workspace_id, project_id)
    if project.status == "archived":
        raise ProjectArchivedError
    _require_idea(session, workspace_id, project.id, content_idea_id)
    version = _next_version(
        session,
        workspace_id=workspace_id,
        project_id=project.id,
        kind=kind,
        logical_name=logical_name,
        video_task_id=video_task_id,
    )
    asset = Asset(
        id=asset_id,
        workspace_id=workspace_id,
        project_id=project.id,
        video_task_id=video_task_id,
        task_execution_id=None,
        kind=kind,
        logical_name=logical_name,
        version=version,
        storage_path=storage_path,
        byte_size=byte_size,
        format=file_format,
        origin=origin,
        status="active",
        checksum_sha256=checksum_sha256,
        duration_ms=duration_ms,
        content_idea_id=content_idea_id,
        shot_key=None,
        mime_type=mime_type,
    )
    session.add(asset)
    _flush_asset(session)
    return asset


def require_reviewable_asset(session: Session, workspace_id: UUID, asset_id: UUID) -> Asset:
    from app.services.asset_files import AssetFileMissingError, resolve_asset_file

    asset = _lock_asset_for_write(session, workspace_id, asset_id)
    if asset.status == "archived":
        raise AssetArchivedError
    if asset.content_idea_id is None:
        raise AssetIdeaInvalidError
    _require_idea(session, workspace_id, asset.project_id, asset.content_idea_id)
    accepted = session.scalar(
        select(ArtifactVersion.id).where(
            ArtifactVersion.workspace_id == workspace_id,
            ArtifactVersion.content_idea_id == asset.content_idea_id,
            ArtifactVersion.artifact_type == "script",
            ArtifactVersion.status == "accepted",
        )
    )
    if accepted is None:
        raise AssetScriptRequiredError
    try:
        resolve_asset_file(asset.storage_path, asset.workspace_id, asset.project_id)
    except AssetFileMissingError:
        raise AssetFileRequiredError from None
    review = latest_review(session, workspace_id, asset.id)
    if review is not None and review.status in {"draft", "submitted", "accepted"}:
        raise AssetReviewBlockedError
    return asset
