"""Open a prompt file without leaving the trusted prompts directory.

The key must match the same expression as ``ck_workflow_steps_prompt_key``.
The file is reached from a directory file descriptor, one path segment at a
time, with ``O_NOFOLLOW``. Content is read from that file descriptor. Nothing
in this module checks a path and then opens that path again, follows a symlink,
decodes the key, or writes the file contents to a log.

POSIX systems that provide ``O_NOFOLLOW``, ``O_DIRECTORY``, and ``O_CLOEXEC``
are supported, including macOS and Linux. Other platforms fail closed. There is
no path-based fallback.

The architecture does not set a prompt size limit. This loader refuses a file
larger than ``MAX_PROMPT_BYTES`` (1 MiB) so a requested key cannot pull an
unbounded amount of text into memory.
"""

import errno
import fcntl
import os
import re
import stat
import sys
from pathlib import Path
from typing import NoReturn

from app.models.content_checks import PROMPT_KEY_CHECK

MAX_PROMPT_BYTES = 1024 * 1024
PROMPT_KEY_REGEX = "^prompts(/[a-z0-9][a-z0-9_-]*)+\\.(md|txt)$"
if PROMPT_KEY_REGEX not in PROMPT_KEY_CHECK:
    raise RuntimeError("prompt_key CHECK pattern is missing")
PROMPT_KEY_PATTERN = re.compile(PROMPT_KEY_REGEX)

_READ_CHUNK = 64 * 1024


class PromptPathInvalidError(Exception):
    code = "prompt_path_invalid"


class PromptNotFoundError(Exception):
    code = "prompt_not_found"


class PromptSymlinkError(Exception):
    code = "prompt_symlink"


class PromptFileTypeError(Exception):
    code = "prompt_not_file"


class PromptEncodingError(Exception):
    code = "prompt_encoding"


class PromptTooLargeError(Exception):
    code = "prompt_too_large"


class PromptRootError(Exception):
    code = "prompt_root_unavailable"


class PromptAccessError(Exception):
    code = "prompt_unavailable"


def load_prompt_text(root: Path, prompt_key: str) -> str:
    """Return the UTF-8 text of one prompt key under ``root``.

    The directory descriptor opened here belongs to this call and is closed
    before returning. HTTP reads must use ``read_prompt_from_root`` so the
    process-wide root descriptor stays open. The key is rejected before the
    root is opened, so an invalid key does not touch the filesystem.
    """

    _segments(prompt_key)
    directory = _open_root(root)
    try:
        return load_prompt_text_at(directory, prompt_key)
    finally:
        pending = sys.exc_info()[0]
        failed = _close_quiet(directory)
        if pending is None and failed:
            raise PromptAccessError


def load_prompt_text_at(directory: int, prompt_key: str) -> str:
    """Read ``prompt_key`` from an already opened directory descriptor.

    ``directory`` is not closed. Callers that duplicated a process root must
    close only that duplicate.
    """

    if not isinstance(directory, int) or isinstance(directory, bool) or directory < 0:
        raise PromptRootError
    segments = _segments(prompt_key)
    current = directory
    owned: list[int] = []
    file_descriptor: int | None = None
    try:
        for segment in segments[:-1]:
            child = _open_child_directory(current, segment)
            owned.append(child)
            current = child
        file_descriptor = _open_regular_file(current, segments[-1])
        payload = _read_limited(file_descriptor)
    finally:
        pending = sys.exc_info()[0]
        file_failed = _close_quiet(file_descriptor)
        owned_failed = False
        for descriptor in reversed(owned):
            if _close_quiet(descriptor):
                owned_failed = True
        if pending is None and (file_failed or owned_failed):
            raise PromptAccessError
    return _decode_limited(payload)


def open_prompt_root(root: Path) -> int:
    """Open ``root`` from the filesystem root, one segment at a time.

    The caller owns the returned descriptor. Intermediate descriptors are
    closed before this function returns. A symlink, ``.`` or ``..`` segment
    fails closed and does not keep any descriptor from this attempt.
    """

    segments = _root_segments(root)
    opened: list[int] = []
    try:
        opened.append(os.open(os.sep, _directory_flags()))
        for segment in segments:
            opened.append(os.open(segment, _directory_flags(), dir_fd=opened[-1]))
            if _close_quiet(opened[-2]):
                raise PromptRootError
            opened[-2] = -1
    except PromptRootError:
        _close_opened(opened)
        raise
    except OSError:
        _close_opened(opened)
        raise PromptRootError from None
    return opened[-1]


def duplicate_prompt_root(root_fd: int) -> int:
    """Return a close-on-exec duplicate. The original descriptor stays open."""

    if not isinstance(root_fd, int) or isinstance(root_fd, bool) or root_fd < 0:
        raise PromptRootError
    try:
        return fcntl.fcntl(root_fd, fcntl.F_DUPFD_CLOEXEC, 0)
    except OSError as exc:
        if exc.errno == errno.EBADF:
            raise PromptRootError from None
        raise PromptAccessError from None


def read_prompt_from_root(root_fd: int, prompt_key: str) -> str:
    """Read one key from a duplicate of the process root.

    The key is checked before the root descriptor is duplicated. Only the
    duplicate is closed.
    """

    _segments(prompt_key)
    copy = duplicate_prompt_root(root_fd)
    try:
        return load_prompt_text_at(copy, prompt_key)
    finally:
        pending = sys.exc_info()[0]
        failed = _close_quiet(copy)
        if pending is None and failed:
            raise PromptAccessError


def _decode_limited(payload: bytes) -> str:
    if len(payload) > MAX_PROMPT_BYTES:
        raise PromptTooLargeError
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        raise PromptEncodingError from None


def _root_segments(root: Path) -> tuple[str, ...]:
    if not isinstance(root, Path):
        raise PromptRootError
    raw = os.fspath(root)
    if not raw.startswith(os.sep) or raw != os.path.normpath(raw):
        raise PromptRootError
    segments = tuple(part for part in raw.split(os.sep) if part)
    if not segments or any(part in {".", ".."} for part in segments):
        raise PromptRootError
    return segments


def _close_opened(opened: list[int]) -> None:
    for descriptor in reversed(opened):
        if descriptor >= 0:
            _close_quiet(descriptor)
    opened.clear()


def parse_prompt_key(prompt_key: str) -> tuple[str, ...]:
    """Return the path segments under the trusted root, or reject the key."""

    return _segments(prompt_key)


def _segments(prompt_key: str) -> tuple[str, ...]:
    if (
        not isinstance(prompt_key, str)
        or len(prompt_key) > 512
        or PROMPT_KEY_PATTERN.fullmatch(prompt_key) is None
    ):
        raise PromptPathInvalidError
    segments = tuple(prompt_key.removeprefix("prompts/").split("/"))
    if any(segment in {"", ".", ".."} or "\\" in segment or "/" in segment for segment in segments):
        raise PromptPathInvalidError
    return segments


def _required_flag(name: str) -> int:
    flag = getattr(os, name, None)
    if os.name != "posix" or not isinstance(flag, int):
        raise PromptRootError
    return flag


def _directory_flags() -> int:
    return (
        os.O_RDONLY
        | _required_flag("O_DIRECTORY")
        | _required_flag("O_NOFOLLOW")
        | _required_flag("O_CLOEXEC")
    )


def _file_flags() -> int:
    return (
        os.O_RDONLY
        | _required_flag("O_NOFOLLOW")
        | _required_flag("O_CLOEXEC")
        | _required_flag("O_NONBLOCK")
    )


def _open_root(root: Path) -> int:
    if not isinstance(root, Path):
        raise PromptRootError
    try:
        return os.open(os.fspath(root), _directory_flags())
    except OSError as exc:
        _raise_root(exc, root)


def _open_child_directory(parent: int, name: str) -> int:
    try:
        return os.open(name, _directory_flags(), dir_fd=parent)
    except OSError as exc:
        _raise_entry(exc, parent=parent, name=name)


def _open_regular_file(parent: int, name: str) -> int:
    try:
        descriptor = os.open(name, _file_flags(), dir_fd=parent)
    except OSError as exc:
        _raise_entry(exc, parent=parent, name=name)
    try:
        try:
            info = os.fstat(descriptor)
        except OSError:
            raise PromptAccessError from None
        if not stat.S_ISREG(info.st_mode):
            raise PromptFileTypeError
        try:
            named = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except OSError as exc:
            _raise_entry(exc, parent=parent, name=name)
        if (
            stat.S_ISLNK(named.st_mode)
            or not stat.S_ISREG(named.st_mode)
            or named.st_ino != info.st_ino
            or named.st_dev != info.st_dev
        ):
            raise PromptSymlinkError
    except Exception:
        _close_quiet(descriptor)
        raise
    return descriptor


def _read_limited(descriptor: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    limit = MAX_PROMPT_BYTES + 1
    while total < limit:
        try:
            block = os.read(descriptor, min(_READ_CHUNK, limit - total))
        except OSError:
            raise PromptAccessError from None
        if not block:
            break
        chunks.append(block)
        total += len(block)
    return b"".join(chunks)


def _raise_root(exc: OSError, root: Path) -> NoReturn:
    try:
        info = os.lstat(root)
    except OSError:
        info = None
    if exc.errno == errno.ELOOP or (info is not None and stat.S_ISLNK(info.st_mode)):
        raise PromptSymlinkError from None
    raise PromptRootError from None


def _raise_entry(
    exc: OSError,
    parent: int | None = None,
    name: str | None = None,
) -> NoReturn:
    if exc.errno == errno.ELOOP or _is_symlink(exc, parent, name):
        raise PromptSymlinkError from None
    if exc.errno == errno.ENOENT:
        raise PromptNotFoundError from None
    if exc.errno in {errno.ENAMETOOLONG, errno.EINVAL, errno.ENOTDIR}:
        raise PromptPathInvalidError from None
    if exc.errno in {
        errno.EACCES,
        errno.EPERM,
        errno.EMFILE,
        errno.ENFILE,
        errno.EIO,
        errno.EBADF,
    }:
        raise PromptAccessError from None
    raise PromptAccessError from None


def _is_symlink(exc: OSError, parent: int | None, name: str | None) -> bool:
    if parent is None or name is None or exc.errno == errno.ENOENT:
        return False
    try:
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode)


def _close_quiet(descriptor: int | None) -> bool:
    if descriptor is None:
        return False
    try:
        os.close(descriptor)
    except OSError:
        return True
    return False
