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
    duplicate_prompt_root,
    load_prompt_text,
    load_prompt_text_at,
    open_prompt_root,
    read_prompt_from_root,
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
    reads = 0
    rejected = 0
    try:
        for _ in range(80):
            try:
                text = load_prompt_text(root, "prompts/note.md")
            except (PromptNotFoundError, PromptSymlinkError, PromptFileTypeError):
                rejected += 1
                continue
            reads += 1
            # Between unlink and the rewrite the path is briefly an empty regular
            # file inside the trusted root. That read is not an escape.
            assert "SECRET_OUTSIDE" not in text
            assert text in {"", "SAFE_CONTENT"}
    finally:
        stop.set()
        worker.join()
    assert reads + rejected == 80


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
    reads = 0
    rejected = 0
    try:
        for _ in range(80):
            try:
                text = load_prompt_text(root, "prompts/box/note.md")
            except (
                PromptNotFoundError,
                PromptSymlinkError,
                PromptFileTypeError,
                PromptPathInvalidError,
                PromptRootError,
                PromptAccessError,
            ):
                # A directory swapped for a symlink can surface as ENOTDIR when
                # the follow-up nofollow stat no longer sees the symlink. The
                # read is still refused. It is not outside content.
                rejected += 1
                continue
            reads += 1
            assert text == "SAFE_CONTENT"
            assert "SECRET_OUTSIDE" not in text
    finally:
        stop.set()
        worker.join()
    assert reads + rejected == 80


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
    assert "realpath(" not in source
    assert "read_text(" not in source
    assert "unquote" not in source
    assert "logging" not in source
    root = _root(tmp_path)
    (root / "writer.md").write_text("visible", encoding="utf-8")
    assert load_prompt_text(root, "prompts/writer.md") == "visible"


def _descriptors() -> set[int]:
    live: set[int] = set()
    for name in os.listdir("/dev/fd"):
        if not name.isdigit():
            continue
        number = int(name)
        try:
            os.fstat(number)
        except OSError:
            continue
        live.add(number)
    return live


def _physical(path: Path) -> Path:
    """Test-only. Production open never calls realpath."""

    return Path(os.path.realpath(path))


def test_open_prompt_root_reads_without_following_symlinks(tmp_path: Path) -> None:
    root = _physical(tmp_path) / "prompts"
    root.mkdir()
    nested = root / "writer"
    nested.mkdir()
    (nested / "script.txt").write_text("plain", encoding="utf-8")
    before = _descriptors()
    descriptor = open_prompt_root(root)
    try:
        extra = _descriptors() - before
        assert extra == {descriptor}
        assert load_prompt_text_at(descriptor, "prompts/writer/script.txt") == "plain"
        assert descriptor in _descriptors()
    finally:
        os.close(descriptor)
    assert descriptor not in _descriptors()


def test_dotdot_configuration_does_not_open(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.prompt_files as prompt_files

    opened: list[object] = []
    real_open = prompt_files.os.open

    def track(path, flags, dir_fd=None):
        opened.append(path)
        if dir_fd is None:
            return real_open(path, flags)
        return real_open(path, flags, dir_fd=dir_fd)

    monkeypatch.setattr(prompt_files.os, "open", track)
    before = _descriptors()
    with pytest.raises(PromptRootError):
        open_prompt_root(Path("/tmp/../etc"))
    assert opened == []
    assert _descriptors() == before


def test_symlink_ancestor_refuses_and_closes_descriptors() -> None:
    before = _descriptors()
    with pytest.raises(PromptRootError):
        open_prompt_root(Path("/var/folders/prompt-root-must-not-follow"))
    assert _descriptors() == before


def test_partial_root_open_closes_descriptors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _physical(tmp_path) / "prompts"
    root.mkdir()
    import app.services.prompt_files as prompt_files

    real_open = prompt_files.os.open
    calls = {"count": 0}

    def fail_second(path, flags, dir_fd=None):
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError(errno.EIO, "stopped")
        if dir_fd is None:
            return real_open(path, flags)
        return real_open(path, flags, dir_fd=dir_fd)

    monkeypatch.setattr(prompt_files.os, "open", fail_second)
    before = _descriptors()
    with pytest.raises(PromptRootError):
        open_prompt_root(root)
    assert _descriptors() == before


def test_request_copy_close_keeps_the_root(tmp_path: Path) -> None:
    root = _physical(tmp_path) / "prompts"
    root.mkdir()
    (root / "writer.md").write_text("你好\n", encoding="utf-8")
    descriptor = open_prompt_root(root)
    try:
        copy = duplicate_prompt_root(descriptor)
        os.close(copy)
        os.fstat(descriptor)
        assert read_prompt_from_root(descriptor, "prompts/writer.md") == "你好\n"
        os.fstat(descriptor)
        second = duplicate_prompt_root(descriptor)
        os.close(second)
        assert load_prompt_text_at(descriptor, "prompts/writer.md") == "你好\n"
    finally:
        os.close(descriptor)


def test_concurrent_reads_share_one_root(tmp_path: Path) -> None:
    root = _physical(tmp_path) / "prompts"
    root.mkdir()
    (root / "writer.md").write_text("SAFE", encoding="utf-8")
    descriptor = open_prompt_root(root)
    try:
        errors: list[BaseException] = []
        found: list[str] = []

        def read_once() -> None:
            try:
                found.append(read_prompt_from_root(descriptor, "prompts/writer.md"))
            except BaseException as exc:
                errors.append(exc)

        workers = [threading.Thread(target=read_once) for _ in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        assert errors == []
        assert found == ["SAFE"] * 8
        assert read_prompt_from_root(descriptor, "prompts/writer.md") == "SAFE"
    finally:
        os.close(descriptor)


def test_replaced_root_path_keeps_the_opened_directory(tmp_path: Path) -> None:
    root = _physical(tmp_path) / "prompts"
    root.mkdir()
    (root / "note.md").write_text("SAFE", encoding="utf-8")
    outside = _physical(tmp_path) / "outside"
    outside.mkdir()
    (outside / "note.md").write_text("SECRET_OUTSIDE", encoding="utf-8")
    held = _physical(tmp_path) / "held"
    before = _descriptors()
    descriptor = open_prompt_root(root)
    opened_ino = os.fstat(descriptor).st_ino
    try:
        root.rename(held)
        root.symlink_to(outside, target_is_directory=True)
        assert root.is_symlink()
        assert os.fstat(descriptor).st_ino == opened_ino
        assert os.stat(held).st_ino == opened_ino
        text = read_prompt_from_root(descriptor, "prompts/note.md")
        assert text == "SAFE"
        assert "SECRET_OUTSIDE" not in text
        assert os.fstat(descriptor).st_ino == opened_ino
        with pytest.raises(PromptNotFoundError):
            read_prompt_from_root(descriptor, "prompts/missing.md")
        assert os.fstat(descriptor).st_ino == opened_ino
        assert read_prompt_from_root(descriptor, "prompts/note.md") == "SAFE"
    finally:
        os.close(descriptor)
    assert descriptor not in _descriptors()
    assert _descriptors() == before


def test_long_segment_is_invalid_not_unavailable(tmp_path: Path) -> None:
    root = _root(tmp_path)
    key = "prompts/" + ("a" * 300) + ".md"
    with pytest.raises(PromptPathInvalidError) as rejected:
        load_prompt_text(root, key)
    _assert_no_path(rejected.value, tmp_path)


def test_permission_error_is_not_missing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    target = root / "secret.md"
    target.write_text("SECRET_OUTSIDE", encoding="utf-8")
    os.chmod(target, 0)
    try:
        with pytest.raises(PromptAccessError) as rejected:
            load_prompt_text(root, "prompts/secret.md")
    finally:
        os.chmod(target, 0o644)
    _assert_no_path(rejected.value, tmp_path)
    assert not isinstance(rejected.value, PromptNotFoundError)


def test_stat_permission_error_is_not_a_symlink(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    (root / "note.md").write_text("hello", encoding="utf-8")
    import app.services.prompt_files as prompt_files

    real_stat = prompt_files.os.stat

    def deny(path, *args, **kwargs):
        if path == "note.md":
            raise OSError(errno.EACCES, "denied")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(prompt_files.os, "stat", deny)
    with pytest.raises(PromptAccessError) as rejected:
        load_prompt_text(root, "prompts/note.md")
    assert not isinstance(rejected.value, PromptSymlinkError)
    assert not isinstance(rejected.value, PromptNotFoundError)
    _assert_no_path(rejected.value, tmp_path)


def test_close_failure_preserves_file_type_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    (root / "note.md").mkdir()
    import app.services.prompt_files as prompt_files

    real_close = prompt_files.os.close
    before = _descriptors()

    def flaky_close(descriptor: int) -> None:
        raise OSError(errno.EIO, "close failed")

    monkeypatch.setattr(prompt_files.os, "close", flaky_close)
    try:
        with pytest.raises(PromptFileTypeError) as rejected:
            load_prompt_text(root, "prompts/note.md")
    finally:
        monkeypatch.setattr(prompt_files.os, "close", real_close)
        for descriptor in _descriptors() - before:
            try:
                real_close(descriptor)
            except OSError:
                pass
    _assert_no_path(rejected.value, tmp_path)


def test_intermediate_file_is_an_invalid_path(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "writer").write_text("not-a-directory", encoding="utf-8")
    with pytest.raises(PromptPathInvalidError):
        load_prompt_text(root, "prompts/writer/child.md")


def test_passed_directory_stays_open(tmp_path: Path) -> None:
    root = _physical(tmp_path) / "prompts"
    root.mkdir()
    (root / "writer.md").write_text("visible", encoding="utf-8")
    descriptor = open_prompt_root(root)
    try:
        assert load_prompt_text_at(descriptor, "prompts/writer.md") == "visible"
        os.fstat(descriptor)
        with pytest.raises(PromptPathInvalidError):
            load_prompt_text_at(descriptor, "prompts/../outside.md")
        os.fstat(descriptor)
    finally:
        os.close(descriptor)
