"""Asset API tests. Serial cases roll back; concurrency cases delete their rows."""

from collections.abc import Iterator
from datetime import UTC, datetime
from threading import Barrier, Thread
from types import SimpleNamespace
from uuid import UUID, uuid4
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import create_db_engine, get_db
from app.main import app
from app.models import Asset, Project, TaskExecution, VideoTask, Workspace
from app.schemas.asset import AssetCreate
from app.services.assets import (
    AssetArchivedError,
    AssetPathConflictError,
    AssetTaskConflictError,
    AssetVersionConflictError,
    TaskArchivedError,
    _flush_asset,
    archive_asset,
    create_asset,
    get_storage_root,
    link_asset,
    lock_asset,
)
from app.services.projects import archive_project, lock_project
from app.services.video_tasks import ProjectArchivedError, archive_task, lock_task

CHECKSUM = "ab" * 32


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_db_engine()
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        if outer.is_active:
            outer.rollback()
        connection.close()
        engine.dispose()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    def override_db() -> Iterator[Session]:
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _slug(prefix: str = "asset") -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _code(response) -> str:
    return response.json()["detail"]["code"]


def _project(client: TestClient, title: str = "素材项目") -> dict:
    response = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": title, "status": "active"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _task(client: TestClient, project_id: str, title: str = "素材任务") -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"title": title},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _storage_path(workspace_id: str, project_id: str, name: str) -> str:
    return f"assets/{workspace_id}/{project_id}/{name}"


def _body(
    project: dict,
    name: str = "cover.png",
    logical_name: str = "poster",
    **extra: object,
) -> dict:
    payload = {
        "kind": "cover",
        "logical_name": logical_name,
        "storage_path": _storage_path(project["workspace_id"], project["id"], name),
        "byte_size": 12,
        "format": "png",
    }
    payload.update(extra)
    return payload


def _create(client: TestClient, project: dict, **extra: object) -> dict:
    response = client.post(f"/api/v1/projects/{project['id']}/assets", json=_body(project, **extra))
    assert response.status_code == 201, response.text
    return response.json()


def test_storage_root_is_the_project_storage_directory() -> None:
    root = get_storage_root()
    assert root.name == "storage"
    assert root.is_dir()
    assert (root.parent / "apps").is_dir()


def test_create_project_and_task_assets(client: TestClient) -> None:
    project = _project(client)
    created = _create(
        client,
        project,
        checksum_sha256=CHECKSUM,
        duration_ms=1500,
        logical_name="封面",
    )
    assert created["origin"] == "manual"
    assert created["status"] == "active"
    assert created["version"] == 1
    assert created["task_execution_id"] is None
    assert created["video_task_id"] is None
    assert created["workspace_id"] == project["workspace_id"]
    assert created["checksum_sha256"] == CHECKSUM
    assert created["duration_ms"] == 1500
    assert not (get_storage_root() / created["storage_path"]).exists()

    task = _task(client, project["id"])
    task_asset = _create(
        client,
        project,
        name="voice.wav",
        logical_name="旁白",
        kind="audio",
        format="wav",
        video_task_id=task["id"],
    )
    assert task_asset["video_task_id"] == task["id"]
    assert task_asset["version"] == 1
    assert task_asset["task_execution_id"] is None
    refreshed = client.get(f"/api/v1/tasks/{task['id']}")
    assert refreshed.json()["status"] == "draft"


def test_list_detail_pagination_filter_and_sort(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    first = _create(client, project, name="one.png", logical_name="one")
    second = _create(
        client,
        project,
        name="two.wav",
        logical_name="two",
        kind="audio",
        format="wav",
        video_task_id=task["id"],
    )
    third = _create(client, project, name="three.png", logical_name="three")
    archived = client.post(f"/api/v1/assets/{third['id']}/archive")
    assert archived.status_code == 200

    listed = client.get(f"/api/v1/projects/{project['id']}/assets")
    body = listed.json()
    assert listed.status_code == 200
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [second["id"], first["id"]] or body[
        "items"
    ] == sorted(body["items"], key=lambda item: (item["created_at"], item["id"]), reverse=True)
    assert third["id"] not in {item["id"] for item in body["items"]}

    page1 = client.get(
        f"/api/v1/projects/{project['id']}/assets",
        params={"page": 1, "page_size": 1, "status": "active"},
    ).json()
    page2 = client.get(
        f"/api/v1/projects/{project['id']}/assets",
        params={"page": 2, "page_size": 1, "status": "active"},
    ).json()
    assert page1["total"] == 2
    assert len(page1["items"]) == 1
    assert len(page2["items"]) == 1
    combined = page1["items"] + page2["items"]
    assert combined == sorted(
        combined,
        key=lambda item: (item["created_at"], item["id"]),
        reverse=True,
    )

    audio = client.get(
        f"/api/v1/projects/{project['id']}/assets",
        params={"kind": "audio"},
    ).json()
    assert [item["id"] for item in audio["items"]] == [second["id"]]
    by_task = client.get(
        f"/api/v1/projects/{project['id']}/assets",
        params={"video_task_id": task["id"]},
    ).json()
    assert [item["id"] for item in by_task["items"]] == [second["id"]]
    archived_only = client.get(
        f"/api/v1/projects/{project['id']}/assets",
        params={"status": "archived"},
    ).json()
    assert [item["id"] for item in archived_only["items"]] == [third["id"]]

    task_list = client.get(f"/api/v1/tasks/{task['id']}/assets").json()
    assert [item["id"] for item in task_list["items"]] == [second["id"]]
    detail = client.get(f"/api/v1/assets/{third['id']}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "archived"
    assert client.get(f"/api/v1/projects/{project['id']}/assets", params={"page_size": 101}).status_code == 422


def test_workspace_isolation_and_workspace_id_rejected(
    client: TestClient,
    db_session: Session,
) -> None:
    project = _project(client)
    created = _create(client, project)
    other = Workspace(slug=_slug("ws"), name="其他工作室", status="active")
    db_session.add(other)
    db_session.flush()
    other_project = Project(
        workspace_id=other.id,
        slug=_slug("other"),
        title="其他项目",
        status="active",
    )
    db_session.add(other_project)
    db_session.flush()
    other_task = VideoTask(
        workspace_id=other.id,
        project_id=other_project.id,
        title="其他任务",
        assignee_role="media",
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    db_session.add(other_task)
    db_session.flush()
    other_asset = Asset(
        workspace_id=other.id,
        project_id=other_project.id,
        kind="cover",
        logical_name="foreign",
        version=1,
        storage_path=f"assets/{other.id}/{other_project.id}/foreign.png",
        byte_size=1,
        format="png",
        origin="manual",
        status="active",
    )
    db_session.add(other_asset)
    db_session.commit()

    assert client.get(f"/api/v1/assets/{other_asset.id}").status_code == 404
    assert _code(client.get(f"/api/v1/projects/{other_project.id}/assets")) == "project_not_found"
    assert _code(client.get(f"/api/v1/tasks/{other_task.id}/assets")) == "task_not_found"
    assert client.get(f"/api/v1/assets/{uuid4()}").status_code == 404

    task = _task(client, project["id"])
    for path in (
        f"/api/v1/projects/{project['id']}/assets",
        f"/api/v1/tasks/{task['id']}/assets",
        f"/api/v1/assets/{created['id']}",
    ):
        rejected = client.get(path, params={"workspace_id": str(uuid4())})
        assert rejected.status_code == 422
        assert _code(rejected) == "workspace_id_not_allowed"

    rejected_body = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, name="body.png", logical_name="body", workspace_id=str(uuid4())),
    )
    assert _code(rejected_body) == "workspace_id_not_allowed"
    linked = client.post(
        f"/api/v1/assets/{created['id']}/task",
        json={"video_task_id": str(uuid4()), "workspace_id": str(uuid4())},
    )
    assert _code(linked) == "workspace_id_not_allowed"


@pytest.mark.parametrize("route", ["create", "update", "archive", "link", "unlink"])
@pytest.mark.parametrize("source", ["query", "body", "both", "none"])
def test_write_routes_reject_workspace_id_from_query_and_body(
    client: TestClient,
    route: str,
    source: str,
) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    asset = _create(client, project, name=f"{route}-{source}.png", logical_name=f"{route}-{source}")
    if route == "unlink":
        prepared = client.post(
            f"/api/v1/assets/{asset['id']}/task",
            json={"video_task_id": task["id"]},
        )
        assert prepared.status_code == 200, prepared.text

    foreign = str(uuid4())
    params = {"workspace_id": foreign} if source in {"query", "both"} else None
    include_body = source in {"body", "both"}
    if route == "create":
        payload = _body(project, name=f"new-{source}.png", logical_name=f"new-{source}")
        if include_body:
            payload["workspace_id"] = foreign
        response = client.post(
            f"/api/v1/projects/{project['id']}/assets",
            params=params,
            json=payload,
        )
    elif route == "update":
        payload = {"format": "jpg"}
        if include_body:
            payload["workspace_id"] = foreign
        response = client.patch(f"/api/v1/assets/{asset['id']}", params=params, json=payload)
    elif route == "archive":
        payload = {"workspace_id": foreign} if include_body else None
        response = client.post(
            f"/api/v1/assets/{asset['id']}/archive",
            params=params,
            json=payload,
        )
    elif route == "link":
        payload = {"video_task_id": task["id"]}
        if include_body:
            payload["workspace_id"] = foreign
        response = client.post(f"/api/v1/assets/{asset['id']}/task", params=params, json=payload)
    else:
        payload = {"workspace_id": foreign} if include_body else None
        response = client.request(
            "DELETE",
            f"/api/v1/assets/{asset['id']}/task",
            params=params,
            json=payload,
        )

    if source == "none":
        assert response.status_code in {200, 201}, response.text
        body = response.json()
        assert body["workspace_id"] == project["workspace_id"]
        if route == "create":
            assert body["origin"] == "manual"
            assert body["version"] == 1
        elif route == "update":
            assert body["format"] == "jpg"
        elif route == "archive":
            assert body["status"] == "archived"
        elif route == "link":
            assert body["video_task_id"] == task["id"]
        else:
            assert body["video_task_id"] is None
            assert body["version"] == asset["version"]
        return

    assert response.status_code == 422
    assert _code(response) == "workspace_id_not_allowed"
    stored = client.get(f"/api/v1/assets/{asset['id']}").json()
    assert stored["format"] == "png"
    assert stored["status"] == "active"
    if route == "unlink":
        assert stored["video_task_id"] == task["id"]
    else:
        assert stored["video_task_id"] is None
    listed = client.get(f"/api/v1/projects/{project['id']}/assets").json()
    assert listed["total"] == 1


def test_archived_project_and_task_cannot_create(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    assert client.post(f"/api/v1/tasks/{task['id']}/archive").status_code == 200
    rejected_task = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, name="task.png", video_task_id=task["id"]),
    )
    assert _code(rejected_task) == "task_archived"

    assert client.post(f"/api/v1/projects/{project['id']}/archive").status_code == 200
    rejected_project = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, name="project.png", logical_name="after-archive"),
    )
    assert _code(rejected_project) == "project_archived"


def test_archive_blocks_later_changes_and_hides_default_list(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    created = _create(client, project)
    assert client.post(f"/api/v1/assets/{created['id']}/archive").status_code == 200
    listed = client.get(f"/api/v1/projects/{project['id']}/assets").json()
    assert listed["total"] == 0

    update = client.patch(f"/api/v1/assets/{created['id']}", json={"format": "jpg"})
    link = client.post(
        f"/api/v1/assets/{created['id']}/task",
        json={"video_task_id": task["id"]},
    )
    unlink = client.delete(f"/api/v1/assets/{created['id']}/task")
    assert _code(update) == "asset_archived"
    assert _code(link) == "asset_archived"
    assert _code(unlink) == "asset_archived"
    detail = client.get(f"/api/v1/assets/{created['id']}").json()
    assert detail["format"] == "png"
    assert detail["video_task_id"] is None
    assert detail["status"] == "archived"


def test_repeat_archive_keeps_updated_at(client: TestClient) -> None:
    project = _project(client)
    created = _create(client, project)
    first = client.post(f"/api/v1/assets/{created['id']}/archive")
    second = client.post(f"/api/v1/assets/{created['id']}/archive")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["updated_at"] == second.json()["updated_at"]
    assert second.json()["status"] == "archived"


def test_same_task_relink_is_idempotent(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    created = _create(client, project)
    first = client.post(
        f"/api/v1/assets/{created['id']}/task",
        json={"video_task_id": task["id"]},
    )
    second = client.post(
        f"/api/v1/assets/{created['id']}/task",
        json={"video_task_id": task["id"]},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["version"] == second.json()["version"] == 1
    assert first.json()["updated_at"] == second.json()["updated_at"]
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"] == "draft"


def test_other_task_link_conflicts(client: TestClient) -> None:
    project = _project(client)
    first_task = _task(client, project["id"], "任务一")
    second_task = _task(client, project["id"], "任务二")
    created = _create(client, project)
    assert (
        client.post(
            f"/api/v1/assets/{created['id']}/task",
            json={"video_task_id": first_task["id"]},
        ).status_code
        == 200
    )
    conflict = client.post(
        f"/api/v1/assets/{created['id']}/task",
        json={"video_task_id": second_task["id"]},
    )
    assert _code(conflict) == "asset_task_conflict"
    detail = client.get(f"/api/v1/assets/{created['id']}").json()
    assert detail["video_task_id"] == first_task["id"]
    assert detail["version"] == 1


def test_unlink_keeps_version(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    created = _create(client, project, logical_name="keep-version")
    linked = client.post(
        f"/api/v1/assets/{created['id']}/task",
        json={"video_task_id": task["id"]},
    ).json()
    unlinked = client.delete(f"/api/v1/assets/{created['id']}/task")
    assert unlinked.status_code == 200
    body = unlinked.json()
    assert body["version"] == linked["version"]
    assert body["video_task_id"] is None
    assert body["storage_path"] == created["storage_path"]
    assert not (get_storage_root() / body["storage_path"]).exists()


def test_unlink_conflict_keeps_original_link(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    linked = _create(client, project, name="linked.png", logical_name="same-name")
    assert (
        client.post(
            f"/api/v1/assets/{linked['id']}/task",
            json={"video_task_id": task["id"]},
        ).status_code
        == 200
    )
    replacement = _create(client, project, name="replacement.png", logical_name="same-name")
    assert replacement["version"] == 1
    assert replacement["video_task_id"] is None
    conflict = client.delete(f"/api/v1/assets/{linked['id']}/task")
    assert _code(conflict) == "asset_version_conflict"
    detail = client.get(f"/api/v1/assets/{linked['id']}").json()
    assert detail["video_task_id"] == task["id"]
    assert detail["version"] == 1


def test_link_conflict_keeps_project_asset(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    owned = _create(
        client,
        project,
        name="owned.png",
        logical_name="same-name",
        video_task_id=task["id"],
    )
    project_asset = _create(client, project, name="free.png", logical_name="same-name")
    conflict = client.post(
        f"/api/v1/assets/{project_asset['id']}/task",
        json={"video_task_id": task["id"]},
    )
    assert _code(conflict) == "asset_version_conflict"
    assert client.get(f"/api/v1/assets/{project_asset['id']}").json()["video_task_id"] is None
    assert client.get(f"/api/v1/assets/{owned['id']}").json()["video_task_id"] == task["id"]


def test_execution_product_cannot_unlink(client: TestClient, db_session: Session) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    execution = client.post(
        f"/api/v1/tasks/{task['id']}/executions",
        json={"trigger": "manual"},
    )
    assert execution.status_code == 201, execution.text
    asset = Asset(
        workspace_id=project["workspace_id"],
        project_id=project["id"],
        video_task_id=task["id"],
        task_execution_id=execution.json()["id"],
        kind="video",
        logical_name="render",
        version=1,
        storage_path=_storage_path(project["workspace_id"], project["id"], "render.mp4"),
        byte_size=4,
        format="mp4",
        origin="ffmpeg",
        status="active",
    )
    db_session.add(asset)
    db_session.commit()
    rejected = client.delete(f"/api/v1/assets/{asset.id}/task")
    assert _code(rejected) == "asset_execution_binding"
    detail = client.get(f"/api/v1/assets/{asset.id}").json()
    assert detail["video_task_id"] == task["id"]
    assert detail["task_execution_id"] == execution.json()["id"]


def test_invalid_paths_are_rejected(client: TestClient) -> None:
    project = _project(client)
    workspace_id = project["workspace_id"]
    project_id = project["id"]
    valid = _storage_path(workspace_id, project_id, "cover.png")
    samples = [
        "/etc/passwd",
        f"assets/{workspace_id}/{project_id}/../secret.png",
        f"assets\\{workspace_id}\\{project_id}\\cover.png",
        "C:/Windows/cover.png",
        f"assets/{workspace_id}/{project_id}/%2e%2e/cover.png",
        f"~/{valid}",
        f"assets//{workspace_id}/{project_id}/cover.png",
        f"assets/{workspace_id}/{project_id}/./cover.png",
        f"assets/{workspace_id}/{project_id}/cover.png\n",
        f"tmp/{workspace_id}/{project_id}/cover.png",
        f"assets/{uuid4()}/{project_id}/cover.png",
        f"assets/{workspace_id}/{uuid4()}/cover.png",
        f"assets/{workspace_id}/{project_id}/cover png.png",
    ]
    for storage_path in samples:
        response = client.post(
            f"/api/v1/projects/{project_id}/assets",
            json=_body(project, storage_path=storage_path, logical_name=uuid4().hex),
        )
        assert response.status_code == 422, storage_path
        assert _code(response) == "asset_path_invalid"
    assert client.get(f"/api/v1/projects/{project_id}/assets").json()["total"] == 0


def test_client_cannot_choose_storage_root(client: TestClient, monkeypatch, tmp_path) -> None:
    project = _project(client)
    rejected = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, storage_root="/tmp/other-storage"),
    )
    assert rejected.status_code == 422
    assert isinstance(rejected.json()["detail"], list)

    server_root = tmp_path / "server-storage"
    header_root = tmp_path / "header-storage"
    outside = tmp_path / "outside"
    outside.mkdir()
    relative = _storage_path(project["workspace_id"], project["id"], "cover.png")
    server_file = server_root.joinpath(*relative.split("/"))
    server_file.parent.mkdir(parents=True)
    header_root.mkdir()
    (header_root / "assets").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr("app.services.assets.get_storage_root", lambda: server_root)
    created = client.post(
        f"/api/v1/projects/{project['id']}/assets?storage_root={header_root}",
        headers={"X-Storage-Root": str(header_root)},
        json=_body(project),
    )
    assert created.status_code == 201, created.text
    assert not server_file.exists()
    assert not (outside / project["workspace_id"]).exists()


def test_missing_file_rejects_parent_symlink_escape(client: TestClient, monkeypatch, tmp_path) -> None:
    project = _project(client)
    root = tmp_path / "storage"
    outside = tmp_path / "outside"
    outside.mkdir()
    parent = root / "projects" / project["workspace_id"]
    parent.mkdir(parents=True)
    (parent / project["id"]).symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr("app.services.assets.get_storage_root", lambda: root)
    response = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(
            project,
            storage_path=f"projects/{project['workspace_id']}/{project['id']}/cover.png",
        ),
    )
    assert _code(response) == "asset_path_invalid"
    assert not (outside / "cover.png").exists()


def test_symlink_inside_storage_is_allowed(client: TestClient, monkeypatch, tmp_path) -> None:
    project = _project(client)
    root = tmp_path / "storage"
    kept = root / "assets" / "kept"
    kept.mkdir(parents=True)
    parent = root / "projects" / project["workspace_id"] / project["id"]
    parent.mkdir(parents=True)
    (parent / "linked").symlink_to(kept, target_is_directory=True)
    monkeypatch.setattr("app.services.assets.get_storage_root", lambda: root)
    relative = f"projects/{project['workspace_id']}/{project['id']}/linked/cover.png"
    response = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, storage_path=relative),
    )
    assert response.status_code == 201, response.text
    assert not (kept / "cover.png").exists()

    escaped = root / "covers" / project["workspace_id"] / project["id"]
    escaped.mkdir(parents=True)
    outside = tmp_path / "leaf-outside"
    outside.mkdir()
    (escaped / "evil.png").symlink_to(outside / "secret.png")
    leaked = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(
            project,
            name="evil.png",
            logical_name="leaf",
            storage_path=f"covers/{project['workspace_id']}/{project['id']}/evil.png",
        ),
    )
    assert _code(leaked) == "asset_path_invalid"


def test_client_origin_is_rejected(client: TestClient) -> None:
    project = _project(client)
    created = _create(client, project, name="no-origin.png", logical_name="no-origin")
    assert created["origin"] == "manual"

    for origin in ("manual", "upload"):
        response = client.post(
            f"/api/v1/projects/{project['id']}/assets",
            json=_body(
                project,
                name=f"{origin}.png",
                logical_name=origin,
                origin=origin,
            ),
        )
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], list)

    listed = client.get(f"/api/v1/projects/{project['id']}/assets").json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == created["id"]
    assert listed["items"][0]["origin"] == "manual"


def test_invalid_metadata_is_rejected(client: TestClient) -> None:
    project = _project(client)
    created = _create(client, project, checksum_sha256=CHECKSUM, duration_ms=10)

    kind = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, name="bad-kind.png", logical_name="kind", kind="image"),
    )
    assert _code(kind) == "asset_kind_invalid"
    for payload in (
        _body(project, name="bad-format.png", logical_name="format", format="a/b"),
        _body(project, name="bad-size.png", logical_name="size", byte_size=-1),
        _body(project, name="bad-sum.png", logical_name="sum", checksum_sha256="ABC"),
        _body(project, name="null-format.png", logical_name="null-format", format=None),
        _body(project, version=2),
        _body(project, task_execution_id=str(uuid4())),
        _body(project, note="extra"),
    ):
        response = client.post(f"/api/v1/projects/{project['id']}/assets", json=payload)
        assert response.status_code == 422
        assert isinstance(response.json()["detail"], list)

    empty = client.patch(f"/api/v1/assets/{created['id']}", json={})
    assert _code(empty) == "asset_update_empty"
    null_format = client.patch(f"/api/v1/assets/{created['id']}", json={"format": None})
    null_size = client.patch(f"/api/v1/assets/{created['id']}", json={"byte_size": None})
    assert isinstance(null_format.json()["detail"], list)
    assert isinstance(null_size.json()["detail"], list)
    cleared = client.patch(
        f"/api/v1/assets/{created['id']}",
        json={"checksum_sha256": None, "duration_ms": None, "format": "jpg", "byte_size": 20},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["checksum_sha256"] is None
    assert cleared.json()["duration_ms"] is None
    assert cleared.json()["format"] == "jpg"
    assert cleared.json()["byte_size"] == 20
    assert client.get(f"/api/v1/projects/{project['id']}/assets").json()["total"] == 1


def test_versions_increase_inside_each_scope(client: TestClient) -> None:
    project = _project(client)
    task = _task(client, project["id"])
    project_v1 = _create(client, project, name="p1.png", logical_name="shared")
    project_v2 = _create(client, project, name="p2.png", logical_name="shared")
    task_v1 = _create(
        client,
        project,
        name="t1.png",
        logical_name="shared",
        video_task_id=task["id"],
    )
    task_v2 = _create(
        client,
        project,
        name="t2.png",
        logical_name="shared",
        video_task_id=task["id"],
    )
    assert [project_v1["version"], project_v2["version"]] == [1, 2]
    assert [task_v1["version"], task_v2["version"]] == [1, 2]
    duplicate_path = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, name="p1.png", logical_name="different"),
    )
    assert _code(duplicate_path) == "asset_path_conflict"
    assert client.get(f"/api/v1/assets/{project_v1['id']}").json()["logical_name"] == "shared"


def test_failed_registration_does_not_delete_existing_file(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    project = _project(client)
    root = tmp_path / "storage"
    relative = _storage_path(project["workspace_id"], project["id"], "keep.png")
    target = root.joinpath(*relative.split("/"))
    target.parent.mkdir(parents=True)
    target.write_bytes(b"keep")
    monkeypatch.setattr("app.services.assets.get_storage_root", lambda: root)
    created = _create(client, project, name="keep.png", logical_name="kept")
    rejected = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json=_body(project, name="keep.png", logical_name="other"),
    )
    assert _code(rejected) == "asset_path_conflict"
    assert target.read_bytes() == b"keep"
    assert client.get(f"/api/v1/assets/{created['id']}").json()["logical_name"] == "kept"


def test_linkable_task_statuses_and_archived_project(client: TestClient, db_session: Session) -> None:
    project = _project(client)
    for status in ("draft", "queued", "running", "succeeded", "failed"):
        task = _task(client, project["id"], status)
        if status != "draft":
            row = db_session.get(VideoTask, UUID(task["id"]))
            assert row is not None
            row.status = status
            db_session.commit()
        created = _create(client, project, name=f"{status}.png", logical_name=status)
        linked = client.post(
            f"/api/v1/assets/{created['id']}/task",
            json={"video_task_id": task["id"]},
        )
        assert linked.status_code == 200, linked.text
        assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"] == status

    other = _project(client, "另一个项目")
    other_task = _task(client, other["id"])
    mismatch = client.post(
        f"/api/v1/assets/{_create(client, project, name='mismatch.png', logical_name='mismatch')['id']}/task",
        json={"video_task_id": other_task["id"]},
    )
    assert _code(mismatch) == "asset_project_mismatch"

    archived = _project(client, "待归档")
    asset = _create(client, archived, name="later.png", logical_name="later")
    task = _task(client, archived["id"])
    assert client.post(f"/api/v1/projects/{archived['id']}/archive").status_code == 200
    rejected = client.post(
        f"/api/v1/assets/{asset['id']}/task",
        json={"video_task_id": task["id"]},
    )
    assert _code(rejected) == "project_archived"
    assert client.get(f"/api/v1/assets/{asset['id']}").json()["video_task_id"] is None


class _DriverError(Exception):
    def __init__(self, name: str | None) -> None:
        super().__init__("unique violation")
        self.diag = SimpleNamespace(constraint_name=name)


def test_only_known_asset_constraints_become_conflicts() -> None:
    def flush(name: str | None) -> MagicMock:
        session = MagicMock()
        session.flush.side_effect = IntegrityError("INSERT", {}, _DriverError(name))
        session.in_transaction.return_value = True
        return session

    with pytest.raises(AssetPathConflictError):
        _flush_asset(flush("uq_assets_workspace_storage_path"))
    with pytest.raises(AssetVersionConflictError):
        _flush_asset(flush("uq_assets_task_logical_version"))
    with pytest.raises(AssetVersionConflictError):
        _flush_asset(flush("uq_assets_project_logical_version"))
    with pytest.raises(IntegrityError):
        _flush_asset(flush("assets_pkey"))
    with pytest.raises(IntegrityError):
        _flush_asset(flush(None))


def test_openapi_lists_asset_routes(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "post" in paths["/api/v1/projects/{project_id}/assets"]
    assert "get" in paths["/api/v1/projects/{project_id}/assets"]
    assert "get" in paths["/api/v1/tasks/{task_id}/assets"]
    assert "get" in paths["/api/v1/assets/{asset_id}"]
    assert "patch" in paths["/api/v1/assets/{asset_id}"]
    assert "post" in paths["/api/v1/assets/{asset_id}/archive"]
    assert "post" in paths["/api/v1/assets/{asset_id}/task"]
    assert "delete" in paths["/api/v1/assets/{asset_id}/task"]


def _workspace_id(session: Session) -> UUID:
    workspace_id = session.scalar(select(Workspace.id).where(Workspace.slug == "local"))
    assert isinstance(workspace_id, UUID)
    return workspace_id


def _cleanup(engine: Engine, project_id: UUID) -> None:
    session = Session(engine)
    try:
        task_ids = select(VideoTask.id).where(VideoTask.project_id == project_id)
        session.execute(delete(Asset).where(Asset.project_id == project_id))
        session.execute(delete(TaskExecution).where(TaskExecution.video_task_id.in_(task_ids)))
        session.execute(delete(VideoTask).where(VideoTask.project_id == project_id))
        session.execute(delete(Project).where(Project.id == project_id))
        session.commit()
    finally:
        session.close()
        engine.dispose()


def _run_together(first, second) -> list[BaseException | None]:
    barrier = Barrier(2)
    errors: list[BaseException | None] = [None, None]

    def run(index: int, fn) -> None:
        try:
            fn(barrier)
        except BaseException as exc:  # noqa: BLE001
            errors[index] = exc

    threads = [Thread(target=run, args=(0, first)), Thread(target=run, args=(1, second))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
        assert not thread.is_alive()
    return errors


def _call(engine: Engine, fn) -> None:
    session = Session(engine)
    try:
        with session.begin():
            session.connection().execute(text("SET LOCAL lock_timeout = '3s'"))
            fn(session)
    finally:
        session.close()


def _payload(workspace_id: UUID, project_id: UUID, name: str, logical_name: str, task_id: UUID | None = None) -> AssetCreate:
    return AssetCreate(
        kind="cover",
        logical_name=logical_name,
        storage_path=f"assets/{workspace_id}/{project_id}/{name}",
        byte_size=8,
        format="png",
        video_task_id=task_id,
    )


def test_concurrent_creates_allocate_two_versions() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        setup = Session(engine)
        workspace_id = _workspace_id(setup)
        project = Project(
            workspace_id=workspace_id,
            slug=_slug("race"),
            title="并发版本",
            status="active",
        )
        setup.add(project)
        setup.commit()
        project_id = project.id
        setup.close()
        payloads = [
            _payload(workspace_id, project_id, "a.png", "same"),
            _payload(workspace_id, project_id, "b.png", "same"),
        ]

        def build(payload: AssetCreate):
            def run(barrier: Barrier) -> None:
                barrier.wait(timeout=5)
                _call(
                    engine,
                    lambda session: create_asset(session, workspace_id, project_id, payload),
                )

            return run

        errors = _run_together(build(payloads[0]), build(payloads[1]))
        assert errors == [None, None]
        check = Session(engine)
        try:
            rows = list(check.scalars(select(Asset).where(Asset.project_id == project_id)))
            assert sorted(row.version for row in rows) == [1, 2]
            assert {row.storage_path for row in rows} == {
                payloads[0].storage_path,
                payloads[1].storage_path,
            }
            for row in rows:
                assert not (get_storage_root() / row.storage_path).exists()
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_create_waits_and_sees_archived_project() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        setup = Session(engine)
        workspace_id = _workspace_id(setup)
        project = Project(
            workspace_id=workspace_id,
            slug=_slug("hold"),
            title="归档竞争",
            status="active",
        )
        setup.add(project)
        setup.commit()
        project_id = project.id
        setup.close()
        payload = _payload(workspace_id, project_id, "late.png", "late")

        def holder(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                locked = lock_project(session, workspace_id, project_id)
                locked.status = "archived"
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))

            _call(engine, body)

        def creator(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: create_asset(session, workspace_id, project_id, payload))

        errors = _run_together(holder, creator)
        assert errors[0] is None
        assert isinstance(errors[1], ProjectArchivedError)
        check = Session(engine)
        try:
            stored = check.get(Project, project_id)
            assert stored is not None
            assert stored.status == "archived"
            assert list(check.scalars(select(Asset).where(Asset.project_id == project_id))) == []
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_create_and_project_archive_leave_a_consistent_result() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        setup = Session(engine)
        workspace_id = _workspace_id(setup)
        project = Project(
            workspace_id=workspace_id,
            slug=_slug("both"),
            title="同时归档",
            status="active",
        )
        setup.add(project)
        setup.commit()
        project_id = project.id
        setup.close()
        payload = _payload(workspace_id, project_id, "race.png", "race")

        def creator(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: create_asset(session, workspace_id, project_id, payload))

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_project(session, workspace_id, project_id))

        errors = _run_together(creator, archiver)
        assert errors[0] is None or isinstance(errors[0], ProjectArchivedError)
        assert errors[1] is None
        check = Session(engine)
        try:
            stored = check.get(Project, project_id)
            rows = list(check.scalars(select(Asset).where(Asset.project_id == project_id)))
            assert stored is not None
            assert stored.status == "archived"
            if errors[0] is None:
                assert len(rows) == 1
                assert rows[0].status == "active"
                assert rows[0].version == 1
            else:
                assert rows == []
            assert not (get_storage_root() / payload.storage_path).exists()
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def _project_task_asset(engine: Engine) -> tuple[UUID, UUID, UUID, UUID]:
    setup = Session(engine)
    workspace_id = _workspace_id(setup)
    project = Project(
        workspace_id=workspace_id,
        slug=_slug("link"),
        title="关联竞争",
        status="active",
    )
    setup.add(project)
    setup.flush()
    task = VideoTask(
        workspace_id=workspace_id,
        project_id=project.id,
        title="关联任务",
        assignee_role="media",
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    setup.add(task)
    setup.flush()
    asset = Asset(
        workspace_id=workspace_id,
        project_id=project.id,
        kind="cover",
        logical_name="poster",
        version=1,
        storage_path=f"assets/{workspace_id}/{project.id}/{uuid4().hex}.png",
        byte_size=3,
        format="png",
        origin="manual",
        status="active",
    )
    setup.add(asset)
    setup.commit()
    ids = (workspace_id, project.id, task.id, asset.id)
    setup.close()
    return ids


def test_link_waits_and_sees_archived_task() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_id, asset_id = _project_task_asset(engine)

        def holder(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                lock_project(session, workspace_id, project_id)
                task = lock_task(session, workspace_id, task_id)
                task.status = "cancelled"
                task.status_changed_at = datetime.now(UTC)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))

            _call(engine, body)

        def linker(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: link_asset(session, workspace_id, asset_id, task_id))

        errors = _run_together(holder, linker)
        assert errors[0] is None
        assert isinstance(errors[1], TaskArchivedError)
        check = Session(engine)
        try:
            asset = check.get(Asset, asset_id)
            task = check.get(VideoTask, task_id)
            assert asset is not None and task is not None
            assert task.status == "cancelled"
            assert asset.video_task_id is None
            assert asset.version == 1
            assert not (get_storage_root() / asset.storage_path).exists()
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_link_and_task_archive_leave_a_consistent_result() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_id, asset_id = _project_task_asset(engine)

        def linker(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: link_asset(session, workspace_id, asset_id, task_id))

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_task(session, workspace_id, task_id))

        errors = _run_together(linker, archiver)
        assert errors[0] is None or isinstance(errors[0], TaskArchivedError)
        assert errors[1] is None
        check = Session(engine)
        try:
            asset = check.get(Asset, asset_id)
            task = check.get(VideoTask, task_id)
            assert asset is not None and task is not None
            assert task.status == "cancelled"
            assert asset.version == 1
            if errors[0] is None:
                assert asset.video_task_id == task_id
            else:
                assert asset.video_task_id is None
            assert not (get_storage_root() / asset.storage_path).exists()
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_link_waits_and_sees_archived_asset() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_id, asset_id = _project_task_asset(engine)

        def holder(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                lock_project(session, workspace_id, project_id)
                asset = lock_asset(session, workspace_id, asset_id)
                asset.status = "archived"
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))

            _call(engine, body)

        def linker(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: link_asset(session, workspace_id, asset_id, task_id))

        errors = _run_together(holder, linker)
        assert errors[0] is None
        assert isinstance(errors[1], AssetArchivedError)
        check = Session(engine)
        try:
            asset = check.get(Asset, asset_id)
            assert asset is not None
            assert asset.status == "archived"
            assert asset.video_task_id is None
            assert asset.version == 1
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_link_and_asset_archive_leave_a_consistent_result() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_id, asset_id = _project_task_asset(engine)

        def linker(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: link_asset(session, workspace_id, asset_id, task_id))

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_asset(session, workspace_id, asset_id))

        errors = _run_together(linker, archiver)
        assert errors[0] is None or isinstance(errors[0], AssetArchivedError)
        assert errors[1] is None
        check = Session(engine)
        try:
            asset = check.get(Asset, asset_id)
            task = check.get(VideoTask, task_id)
            assert asset is not None and task is not None
            assert asset.status == "archived"
            assert asset.version == 1
            assert task.status == "draft"
            if errors[0] is None:
                assert asset.video_task_id == task_id
            else:
                assert asset.video_task_id is None
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_two_tasks_cannot_link_the_same_asset() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_a, asset_id = _project_task_asset(engine)
        setup = Session(engine)
        task_b = VideoTask(
            workspace_id=workspace_id,
            project_id=project_id,
            title="第二个任务",
            assignee_role="media",
            status="draft",
            status_changed_at=datetime.now(UTC),
        )
        setup.add(task_b)
        setup.commit()
        task_b_id = task_b.id
        setup.close()

        def link(task_id: UUID):
            def run(barrier: Barrier) -> None:
                barrier.wait(timeout=5)
                _call(engine, lambda session: link_asset(session, workspace_id, asset_id, task_id))

            return run

        errors = _run_together(link(task_a), link(task_b_id))
        assert sum(error is None for error in errors) == 1
        assert any(isinstance(error, AssetTaskConflictError) for error in errors)
        check = Session(engine)
        try:
            asset = check.get(Asset, asset_id)
            first = check.get(VideoTask, task_a)
            second = check.get(VideoTask, task_b_id)
            assert asset is not None and first is not None and second is not None
            assert asset.video_task_id in {task_a, task_b_id}
            assert asset.version == 1
            assert first.status == "draft"
            assert second.status == "draft"
            assert not (get_storage_root() / asset.storage_path).exists()
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()
