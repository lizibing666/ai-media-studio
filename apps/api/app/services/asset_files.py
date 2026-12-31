"""Validate, write, and read local image files under storage/."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from uuid import UUID

from app.core.config import get_settings
from app.services.assets import AssetPathInvalidError, ensure_storage_path, get_storage_root

_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_GIF87 = b"GIF87a"
_GIF89 = b"GIF89a"
_ALLOWED_EXT = {
    "png": ("image/png", "png"),
    "jpg": ("image/jpeg", "jpg"),
    "jpeg": ("image/jpeg", "jpg"),
    "webp": ("image/webp", "webp"),
    "gif": ("image/gif", "gif"),
}
_ALLOWED_MIME = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
_AUDIO_MIME = frozenset({"audio/mpeg", "audio/wav"})


class AssetFileInvalidError(Exception):
    pass


class AssetFileTooLargeError(Exception):
    pass


class AssetFileMissingError(Exception):
    pass


def max_upload_bytes() -> int:
    return int(get_settings().asset_upload_max_bytes)


def detect_image(payload: bytes) -> tuple[str, str]:
    if payload.startswith(_PNG):
        return "image/png", "png"
    if payload.startswith(_JPEG):
        return "image/jpeg", "jpg"
    if payload.startswith(_GIF87) or payload.startswith(_GIF89):
        return "image/gif", "gif"
    if len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        return "image/webp", "webp"
    raise AssetFileInvalidError


def normalize_extension(filename: str | None) -> str:
    if not filename or "." not in filename:
        raise AssetFileInvalidError
    ext = filename.rsplit(".", 1)[-1].strip().lower()
    if ext not in _ALLOWED_EXT:
        raise AssetFileInvalidError
    return ext


def validate_image_bytes(payload: bytes) -> tuple[str, str, str]:
    if not payload:
        raise AssetFileInvalidError
    if len(payload) > max_upload_bytes():
        raise AssetFileTooLargeError
    mime, stored_ext = detect_image(payload)
    digest = hashlib.sha256(payload).hexdigest()
    return mime, stored_ext, digest


def validate_image_upload(
    *,
    filename: str | None,
    content_type: str | None,
    payload: bytes,
) -> tuple[str, str, str]:
    if not payload:
        raise AssetFileInvalidError
    if len(payload) > max_upload_bytes():
        raise AssetFileTooLargeError
    ext = normalize_extension(filename)
    declared = (content_type or "").split(";", 1)[0].strip().lower()
    if declared == "image/jpg":
        declared = "image/jpeg"
    if declared and declared not in _ALLOWED_MIME:
        raise AssetFileInvalidError
    mime, stored_ext = detect_image(payload)
    expected_mime, expected_ext = _ALLOWED_EXT[ext]
    if mime != expected_mime or stored_ext != expected_ext:
        raise AssetFileInvalidError
    if declared and declared != mime:
        raise AssetFileInvalidError
    digest = hashlib.sha256(payload).hexdigest()
    return mime, stored_ext, digest


def detect_audio(payload: bytes) -> tuple[str, str]:
    if payload.startswith(b"ID3") or (
        len(payload) >= 2 and payload[0] == 0xFF and payload[1] & 0xE0 == 0xE0
    ):
        return "audio/mpeg", "mp3"
    if len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WAVE":
        return "audio/wav", "wav"
    raise AssetFileInvalidError


def validate_audio_bytes(payload: bytes) -> tuple[str, str, str]:
    if not payload:
        raise AssetFileInvalidError
    if len(payload) > max_upload_bytes():
        raise AssetFileTooLargeError
    mime, stored_ext = detect_audio(payload)
    if mime not in _AUDIO_MIME:
        raise AssetFileInvalidError
    digest = hashlib.sha256(payload).hexdigest()
    return mime, stored_ext, digest


def relative_image_path(
    workspace_id: UUID,
    project_id: UUID,
    asset_id: UUID,
    extension: str,
) -> str:
    return f"assets/{workspace_id}/{project_id}/{asset_id}.{extension}"


def relative_audio_path(
    workspace_id: UUID,
    project_id: UUID,
    asset_id: UUID,
    extension: str,
) -> str:
    return f"audio/{workspace_id}/{project_id}/{asset_id}.{extension}"


def relative_video_path(
    workspace_id: UUID,
    project_id: UUID,
    asset_id: UUID,
) -> str:
    return f"videos/{workspace_id}/{project_id}/{asset_id}.mp4"


def write_image_file(
    storage_root: Path,
    relative: str,
    workspace_id: UUID,
    project_id: UUID,
    payload: bytes,
) -> Path:
    ensure_storage_path(storage_root, relative, workspace_id, project_id)
    root = storage_root.resolve()
    target = root.joinpath(*relative.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    ensure_storage_path(storage_root, relative, workspace_id, project_id)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        fd = os.open(target, flags, 0o644)
    except OSError:
        raise AssetPathInvalidError from None
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    resolved = target.resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        resolved.unlink(missing_ok=True)
        raise AssetPathInvalidError from None
    return resolved


def delete_image_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def resolve_asset_file(
    storage_path: str,
    workspace_id: UUID,
    project_id: UUID,
) -> Path:
    root = get_storage_root()
    ensure_storage_path(root, storage_path, workspace_id, project_id)
    candidate = root.joinpath(*storage_path.split("/"))
    try:
        resolved = candidate.resolve()
        resolved.relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError):
        raise AssetPathInvalidError from None
    if not resolved.is_file() or resolved.is_symlink() and not resolved.exists():
        raise AssetFileMissingError
    if not resolved.is_file():
        raise AssetFileMissingError
    return resolved


def file_exists(storage_path: str, workspace_id: UUID, project_id: UUID) -> bool:
    try:
        resolve_asset_file(storage_path, workspace_id, project_id)
    except (AssetPathInvalidError, AssetFileMissingError, AssetFileInvalidError):
        return False
    return True
