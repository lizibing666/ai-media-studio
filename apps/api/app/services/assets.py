"""Asset metadata commands. Registration does not read, create, or delete files."""

import re
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Asset, Project, VideoTask
from app.schemas.asset import ASSET_KINDS, AssetCreate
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
) -> tuple[list[Asset], int]:
    filters = [Asset.workspace_id == workspace_id]
    if project_id is not None:
        filters.append(Asset.project_id == project_id)
    if task_id is not None:
        filters.append(Asset.video_task_id == task_id)
    if video_task_id is not None:
        filters.append(Asset.video_task_id == video_task_id)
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
