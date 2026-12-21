"""Prompt HTTP reads stay on an isolated directory and do not open a database."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import local_workspace
from app.db.session import get_db
from app.main import create_app
from app.services.prompt_files import MAX_PROMPT_BYTES, PromptRootError

API_ROOT = Path(__file__).resolve().parents[1]


def _physical(path: Path) -> Path:
    return Path(os.path.realpath(path))


def _descriptors() -> set[int]:
    return {int(name) for name in os.listdir("/dev/fd") if name.isdigit()}


def _forbid_engine(*_args, **_kwargs):
    raise AssertionError("studio database must not be opened")


def _contains_root_error(exc: BaseException) -> bool:
    if isinstance(exc, PromptRootError):
        return True
    exceptions = getattr(exc, "exceptions", None)
    if exceptions:
        return any(_contains_root_error(item) for item in exceptions)
    nested = exc.__cause__ or exc.__context__
    return nested is not None and nested is not exc and _contains_root_error(nested)


@pytest.fixture
def prompt_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = _physical(tmp_path) / "prompts"
    root.mkdir()
    (root / "writer.md").write_text("你好\n", encoding="utf-8")
    outside = _physical(tmp_path) / "secret.md"
    outside.write_text("SECRET_OUTSIDE", encoding="utf-8")
    monkeypatch.setenv("PROMPT_ROOT", str(root))
    monkeypatch.setattr("app.db.session.create_engine", _forbid_engine)
    monkeypatch.setattr("app.db.session.get_engine", _forbid_engine)
    monkeypatch.setattr(
        local_workspace,
        "find_local_workspace",
        lambda session: SimpleNamespace(slug="local"),
    )
    application = create_app()

    def override_db():
        yield None

    application.dependency_overrides[get_db] = override_db
    return application, root, outside


def _detail(response) -> dict:
    body = response.json()
    assert set(body) == {"detail"}
    assert set(body["detail"]) == {"code", "message"}
    rendered = response.text
    assert "SECRET_OUTSIDE" not in rendered
    return body["detail"]


def test_import_does_not_open_a_prompt_root() -> None:
    code = (
        "from app.main import app, create_app\n"
        "created = create_app()\n"
        "assert getattr(app.state, 'prompt_root_fd', None) is None\n"
        "assert getattr(created.state, 'prompt_root_fd', None) is None\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=API_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_reads_a_prompt_without_a_server_path(prompt_tree) -> None:
    application, root, _outside = prompt_tree
    with TestClient(application) as client:
        response = client.get("/api/v1/prompt-files/prompts/writer.md")
        descriptor = application.state.prompt_root_fd
        os.fstat(descriptor)
        again = client.get("/api/v1/prompt-files/prompts/writer.md")
        os.fstat(descriptor)
    assert response.status_code == 200
    assert again.status_code == 200
    body = response.json()
    assert set(body) == {"prompt_key", "content", "byte_size"}
    assert body == {
        "prompt_key": "prompts/writer.md",
        "content": "你好\n",
        "byte_size": len("你好\n".encode()),
    }
    assert str(root) not in response.text
    with pytest.raises(OSError):
        os.fstat(descriptor)


def test_missing_invalid_and_escape_paths(prompt_tree) -> None:
    application, root, _outside = prompt_tree
    with TestClient(application) as client:
        missing = client.get("/api/v1/prompt-files/prompts/missing.md")
        invalid = client.get("/api/v1/prompt-files/prompts/Foo.md")
        encoded = client.get("/api/v1/prompt-files/prompts/%2e%2e/secret.md")
        slashed = client.get("/api/v1/prompt-files/prompts%2F..%2Fsecret.md")
    assert missing.status_code == 404
    assert _detail(missing)["code"] == "prompt_not_found"
    assert invalid.status_code == 422
    assert _detail(invalid)["code"] == "prompt_path_invalid"
    assert encoded.status_code == 422
    assert _detail(encoded)["code"] == "prompt_path_invalid"
    assert slashed.status_code == 422
    assert str(root) not in encoded.text
    assert str(root) not in slashed.text


def test_symlink_file_and_intermediate_directory(prompt_tree) -> None:
    application, root, outside = prompt_tree
    (root / "escape.md").symlink_to(outside)
    linked = _physical(root.parent) / "outside-dir"
    linked.mkdir()
    (linked / "note.md").write_text("SECRET_OUTSIDE", encoding="utf-8")
    (root / "jump").symlink_to(linked, target_is_directory=True)
    with TestClient(application) as client:
        file_link = client.get("/api/v1/prompt-files/prompts/escape.md")
        directory_link = client.get("/api/v1/prompt-files/prompts/jump/note.md")
    assert file_link.status_code == 422
    assert _detail(file_link)["code"] == "prompt_symlink"
    assert directory_link.status_code == 422
    assert _detail(directory_link)["code"] == "prompt_symlink"


def test_long_and_oversized_files(prompt_tree) -> None:
    application, root, _outside = prompt_tree
    (root / "big.md").write_bytes(b"a" * (MAX_PROMPT_BYTES + 1))
    long_key = "prompts/" + ("b" * 300) + ".md"
    with TestClient(application) as client:
        huge = client.get("/api/v1/prompt-files/prompts/big.md")
        long = client.get(f"/api/v1/prompt-files/{long_key}")
    assert huge.status_code == 413
    assert _detail(huge)["code"] == "prompt_too_large"
    assert long.status_code == 422
    assert _detail(long)["code"] == "prompt_path_invalid"
    assert str(root) not in long.text
    assert "a" * 100 not in huge.text


def test_permission_error_is_unavailable(prompt_tree) -> None:
    application, root, _outside = prompt_tree
    locked = root / "locked.md"
    locked.write_text("hidden-body", encoding="utf-8")
    os.chmod(locked, 0)
    try:
        with TestClient(application) as client:
            response = client.get("/api/v1/prompt-files/prompts/locked.md")
    finally:
        os.chmod(locked, 0o644)
    assert response.status_code == 503
    assert _detail(response)["code"] == "prompt_unavailable"
    assert "hidden-body" not in response.text


def test_client_cannot_choose_root_or_project(prompt_tree, monkeypatch: pytest.MonkeyPatch) -> None:
    application, _root, _outside = prompt_tree
    calls = {"count": 0}

    def count(session):
        calls["count"] += 1
        return SimpleNamespace(slug="local")

    monkeypatch.setattr(local_workspace, "find_local_workspace", count)
    with TestClient(application) as client:
        query = client.get(
            "/api/v1/prompt-files/prompts/writer.md",
            params={"project_id": "project-other", "prompt_root": "/tmp"},
        )
        body = client.request(
            "GET",
            "/api/v1/prompt-files/prompts/writer.md",
            content=json.dumps({"path": "/etc/passwd", "root": "/"}).encode(),
            headers={"content-type": "application/json"},
        )
        workspace = client.get(
            "/api/v1/prompt-files/prompts/writer.md",
            params={"workspace_id": "00000000-0000-0000-0000-000000000001"},
        )
    assert query.status_code == 422
    assert _detail(query)["code"] == "prompt_root_not_allowed"
    assert body.status_code == 422
    assert _detail(body)["code"] == "prompt_root_not_allowed"
    assert calls["count"] == 0
    assert workspace.status_code == 422
    assert _detail(workspace)["code"] == "workspace_id_not_allowed"


def test_missing_workspace_and_closed_root(prompt_tree, monkeypatch: pytest.MonkeyPatch) -> None:
    application, _root, _outside = prompt_tree
    monkeypatch.setattr(local_workspace, "find_local_workspace", lambda session: None)
    with TestClient(application) as client:
        missing = client.get("/api/v1/prompt-files/prompts/writer.md")
        monkeypatch.setattr(local_workspace, "find_local_workspace", lambda session: SimpleNamespace(slug="local"))
        application.state.prompt_root_fd = None
        unavailable = client.get("/api/v1/prompt-files/prompts/writer.md")
    assert missing.status_code == 503
    assert _detail(missing)["code"] == "local_workspace_missing"
    assert unavailable.status_code == 503
    assert _detail(unavailable)["code"] == "prompt_root_unavailable"


def test_concurrent_http_reads(prompt_tree) -> None:
    application, _root, _outside = prompt_tree
    with TestClient(application) as client:
        found: list[dict] = []
        errors: list[BaseException] = []

        def read_once() -> None:
            try:
                response = client.get("/api/v1/prompt-files/prompts/writer.md")
                if response.status_code != 200:
                    raise AssertionError(response.status_code)
                found.append(response.json())
            except BaseException as exc:
                errors.append(exc)

        workers = [threading.Thread(target=read_once) for _ in range(6)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
    assert errors == []
    assert len(found) == 6
    assert all(item["content"] == "你好\n" for item in found)


def test_startup_failure_does_not_leak_a_descriptor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROMPT_ROOT", "/var/folders/prompt-root-must-not-follow")
    monkeypatch.setattr("app.db.session.create_engine", _forbid_engine)
    application = create_app()
    before = _descriptors()
    with pytest.raises(BaseException) as caught:
        with TestClient(application):
            pass
    assert _contains_root_error(caught.value)
    assert _descriptors() == before


def test_relative_and_dotdot_roots_do_not_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.db.session.create_engine", _forbid_engine)
    for value in ("prompts", "/tmp/../etc"):
        monkeypatch.setenv("PROMPT_ROOT", value)
        application = create_app()
        before = _descriptors()
        with pytest.raises(BaseException) as caught:
            with TestClient(application):
                pass
        assert _contains_root_error(caught.value)
        assert _descriptors() == before
