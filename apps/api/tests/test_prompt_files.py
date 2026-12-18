"""Prompt loading uses temporary files only. It does not read the repository prompts directory."""

import errno
import os
import threading
from pathlib import Path

import pytest

from app.models.content_checks import PROMPT_KEY_CHECK
from app.services.prompt_files import (
    MAX_PROMPT_BYTES,
    PROMPT_KEY_REGEX,
    PromptAccessError,
    PromptEncodingError,
    PromptFileTypeError,
    PromptNotFoundError,
    PromptPathInvalidError,
    PromptRootError,
    PromptSymlinkError,
    PromptTooLargeError,
    load_prompt_text,
)


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "prompts"
    root.mkdir()
    return root


def _assert_no_path(exc: BaseException, tmp_path: Path) -> None:
    rendered = f"{exc} {exc!r}"
    assert str(tmp_path) not in rendered
    assert "SECRET_OUTSIDE" not in rendered


def test_prompt_pattern_matches_the_database_check() -> None:
    assert PROMPT_KEY_REGEX in PROMPT_KEY_CHECK
    assert MAX_PROMPT_BYTES == 1024 * 1024


def test_posix_open_flags_are_present() -> None:
    assert os.name == "posix"
    for name in ("O_NOFOLLOW", "O_DIRECTORY", "O_CLOEXEC", "O_NONBLOCK"):
        assert isinstance(getattr(os, name), int)


def test_reads_markdown_and_text(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "writer.md").write_text("你好\n", encoding="utf-8")
    nested = root / "writer"
    nested.mkdir()
    (nested / "script.txt").write_text("plain", encoding="utf-8")
    (root / "empty.md").write_bytes(b"")
    assert load_prompt_text(root, "prompts/writer.md") == "你好\n"
    assert load_prompt_text(root, "prompts/writer/script.txt") == "plain"
    assert load_prompt_text(root, "prompts/empty.md") == ""


def test_missing_file_and_missing_root(tmp_path: Path) -> None:
    root = _root(tmp_path)
    with pytest.raises(PromptNotFoundError) as missing:
        load_prompt_text(root, "prompts/missing.md")
    _assert_no_path(missing.value, tmp_path)

    with pytest.raises(PromptRootError) as absent:
        load_prompt_text(tmp_path / "absent", "prompts/missing.md")
    _assert_no_path(absent.value, tmp_path)


def test_invalid_keys_do_not_need_a_root(tmp_path: Path) -> None:
    absent = tmp_path / "absent"
    outside = tmp_path / "outside.md"
    outside.write_text("SECRET_OUTSIDE", encoding="utf-8")
    samples = [
        "",
        "prompts",
        "prompts/",
        "/prompts/writer.md",
        "prompts/../outside.md",
        "prompts/writer/../../outside.md",
        "prompts/%2e%2e/outside.md",
        "prompts/Foo.md",
        "prompts/writer.json",
        "prompts/writer.md ",
        "prompts/a\nb.md",
        "prompts\\writer.md",
        "other/writer.md",
    ]
    for prompt_key in samples:
        with pytest.raises(PromptPathInvalidError):
            load_prompt_text(absent, prompt_key)


def test_rejects_symlink_root_and_links_inside_or_outside(tmp_path: Path) -> None:
    real = _root(tmp_path)
    (real / "writer.md").write_text("SAFE", encoding="utf-8")
    linked_root = tmp_path / "linked-prompts"
    linked_root.symlink_to(real, target_is_directory=True)
    with pytest.raises(PromptSymlinkError):
        load_prompt_text(linked_root, "prompts/writer.md")

    outside = tmp_path / "secret.md"
    outside.write_text("SECRET_OUTSIDE", encoding="utf-8")
    (real / "escape.md").symlink_to(outside)
    with pytest.raises(PromptSymlinkError) as escaped:
        load_prompt_text(real, "prompts/escape.md")
    _assert_no_path(escaped.value, tmp_path)

    (real / "also.md").write_text("INSIDE", encoding="utf-8")
    (real / "alias.md").symlink_to(real / "also.md")
    with pytest.raises(PromptSymlinkError):
        load_prompt_text(real, "prompts/alias.md")

    outside_dir = tmp_path / "outside-dir"
    outside_dir.mkdir()
    (outside_dir / "note.md").write_text("SECRET_OUTSIDE", encoding="utf-8")
    (real / "out").symlink_to(outside_dir, target_is_directory=True)
    with pytest.raises(PromptSymlinkError):
        load_prompt_text(real, "prompts/out/note.md")

    inside = real / "nested"
    inside.mkdir()
    (inside / "note.md").write_text("NESTED", encoding="utf-8")
    (real / "jump").symlink_to(inside, target_is_directory=True)
    with pytest.raises(PromptSymlinkError):
        load_prompt_text(real, "prompts/jump/note.md")


def test_rejects_directory_fifo_and_non_utf8(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "folder.md").mkdir()
    with pytest.raises(PromptFileTypeError):
        load_prompt_text(root, "prompts/folder.md")

    os.mkfifo(root / "pipe.md")
    with pytest.raises(PromptFileTypeError):
        load_prompt_text(root, "prompts/pipe.md")

    (root / "binary.md").write_bytes(b"\xff\xfe")
    with pytest.raises(PromptEncodingError):
        load_prompt_text(root, "prompts/binary.md")


def test_enforces_the_size_limit(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "fit.md").write_bytes(b"a" * MAX_PROMPT_BYTES)
    (root / "big.md").write_bytes(b"a" * (MAX_PROMPT_BYTES + 1))
    assert load_prompt_text(root, "prompts/fit.md") == "a" * MAX_PROMPT_BYTES
    with pytest.raises(PromptTooLargeError):
        load_prompt_text(root, "prompts/big.md")


def test_replacement_cannot_return_an_outside_target(tmp_path: Path) -> None:
    root = _root(tmp_path)
    outside = tmp_path / "secret.md"
    outside.write_text("SECRET_OUTSIDE", encoding="utf-8")
    target = root / "note.md"
    target.write_text("SAFE_CONTENT", encoding="utf-8")
    stop = threading.Event()

    def swap() -> None:
        while not stop.is_set():
            try:
                target.unlink(missing_ok=True)
                target.symlink_to(outside)
            except OSError:
                continue
            try:
                target.unlink(missing_ok=True)
                target.write_text("SAFE_CONTENT", encoding="utf-8")
            except OSError:
                continue

    worker = threading.Thread(target=swap)
    worker.start()
    try:
        for _ in range(80):
            try:
                text = load_prompt_text(root, "prompts/note.md")
            except (PromptNotFoundError, PromptSymlinkError, PromptFileTypeError):
                continue
            assert text == "SAFE_CONTENT"
            assert "SECRET_OUTSIDE" not in text
    finally:
        stop.set()
        worker.join()


def test_directory_component_swap_cannot_escape(tmp_path: Path) -> None:
    root = _root(tmp_path)
    box = root / "box"
    box.mkdir()
    (box / "note.md").write_text("SAFE_CONTENT", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "note.md").write_text("SECRET_OUTSIDE", encoding="utf-8")
    held = root / "box-held"
    stop = threading.Event()

    def swap() -> None:
        while not stop.is_set():
            try:
                if box.is_symlink():
                    box.unlink()
                elif box.is_dir():
                    box.rename(held)
                    box.symlink_to(outside, target_is_directory=True)
                if box.is_symlink() or not box.exists():
                    if box.is_symlink():
                        box.unlink()
                    if held.is_dir() and not held.is_symlink():
                        held.rename(box)
            except OSError:
                continue

    worker = threading.Thread(target=swap)
    worker.start()
    try:
        for _ in range(80):
            try:
                text = load_prompt_text(root, "prompts/box/note.md")
            except (
                PromptNotFoundError,
                PromptSymlinkError,
                PromptFileTypeError,
                PromptRootError,
                PromptAccessError,
            ):
                continue
            assert text == "SAFE_CONTENT"
            assert "SECRET_OUTSIDE" not in text
    finally:
        stop.set()
        worker.join()


def test_fstat_error_closes_the_open_descriptor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    (root / "note.md").write_text("hello", encoding="utf-8")
    import app.services.prompt_files as prompt_files

    closed: list[int] = []
    real_close = prompt_files.os.close
    real_fstat = prompt_files.os.fstat
    failed = False

    def fail_fstat(descriptor: int):
        nonlocal failed
        if not failed:
            failed = True
            raise OSError(errno.EIO, "fstat failed")
        return real_fstat(descriptor)

    def track_close(descriptor: int) -> None:
        closed.append(descriptor)
        real_close(descriptor)

    monkeypatch.setattr(prompt_files.os, "fstat", fail_fstat)
    monkeypatch.setattr(prompt_files.os, "close", track_close)
    with pytest.raises(PromptAccessError) as rejected:
        load_prompt_text(root, "prompts/note.md")
    assert closed
    _assert_no_path(rejected.value, tmp_path)


def test_close_error_still_closes_the_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    (root / "note.md").write_text("hello", encoding="utf-8")
    import app.services.prompt_files as prompt_files

    closed: list[int] = []
    real_close = prompt_files.os.close
    failed = False

    def flaky_close(descriptor: int) -> None:
        nonlocal failed
        closed.append(descriptor)
        if not failed:
            failed = True
            raise OSError(errno.EIO, "close failed")
        real_close(descriptor)

    monkeypatch.setattr(prompt_files.os, "close", flaky_close)
    with pytest.raises(PromptAccessError) as rejected:
        load_prompt_text(root, "prompts/note.md")
    assert len(closed) == 2
    _assert_no_path(rejected.value, tmp_path)


def test_stat_window_rejects_a_replaced_directory_entry(tmp_path: Path) -> None:
    root = _root(tmp_path)
    target = root / "note.md"
    target.write_text("SAFE_CONTENT", encoding="utf-8")
    outside = tmp_path / "secret.md"
    outside.write_text("SECRET_OUTSIDE", encoding="utf-8")
    import app.services.prompt_files as prompt_files

    real_stat = prompt_files.os.stat

    def swap_then_stat(path, *args, **kwargs):
        if path == "note.md" and "dir_fd" in kwargs:
            prompt_files.os.unlink(path, dir_fd=kwargs["dir_fd"])
            prompt_files.os.symlink(os.fspath(outside), path, dir_fd=kwargs["dir_fd"])
        return real_stat(path, *args, **kwargs)

    prompt_files.os.stat = swap_then_stat
    try:
        with pytest.raises(PromptSymlinkError) as rejected:
            load_prompt_text(root, "prompts/note.md")
    finally:
        prompt_files.os.stat = real_stat
    _assert_no_path(rejected.value, tmp_path)


def test_loader_source_does_not_resolve_or_log(tmp_path: Path) -> None:
    source = Path("app/services/prompt_files.py").read_text(encoding="utf-8")
    assert "resolve(" not in source
    assert "read_text(" not in source
    assert "unquote" not in source
    assert "logging" not in source
    root = _root(tmp_path)
    (root / "writer.md").write_text("visible", encoding="utf-8")
    assert load_prompt_text(root, "prompts/writer.md") == "visible"
