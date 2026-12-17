"""Video task API tests. Inserts stay inside a rolled-back transaction."""

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import app
from app.models import Asset, Project, TaskExecution, VideoTask, Workspace


@pytest.fixture
def db_session() -> Iterator[Session]:
    from app.db.session import create_db_engine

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


def _slug(prefix: str = "p") -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _create_project(client: TestClient, status: str = "active") -> dict:
    response = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": "视频项目", "status": status},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_task(client: TestClient, project_id: str, title: str = "海边成片", **extra: object) -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"title": title, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _task_state(task: VideoTask) -> dict[str, object]:
    return {
        "id": task.id,
        "workspace_id": task.workspace_id,
        "project_id": task.project_id,
        "title": task.title,
        "assignee_role": task.assignee_role,
        "status": task.status,
        "status_changed_at": task.status_changed_at,
        "created_at": task.created_at,
    }


def test_create_task(client: TestClient) -> None:
    project = _create_project(client)
    body = _create_task(client, project["id"], "海边成片", assignee_role="writer")
    assert body["title"] == "海边成片"
    assert body["assignee_role"] == "writer"
    assert body["status"] == "draft"
    assert body["project_id"] == project["id"]
    assert body["workspace_id"] == project["workspace_id"]
    assert body["status_changed_at"]
    default_role = _create_task(client, project["id"], "默认工种")
    assert default_role["assignee_role"] == "media"
    assert default_role["status"] == "draft"


def test_create_task_project_not_found(client: TestClient) -> None:
    missing = uuid4()
    created = client.post(
        f"/api/v1/projects/{missing}/tasks",
        json={"title": "不存在的项目"},
    )
    assert created.status_code == 404
    assert created.json()["detail"]["code"] == "project_not_found"
    listed = client.get(f"/api/v1/projects/{missing}/tasks")
    assert listed.status_code == 404
    assert listed.json()["detail"]["code"] == "project_not_found"


def test_create_task_project_in_other_workspace(client: TestClient, db_session: Session) -> None:
    other = Workspace(slug=_slug("ws"), name="其他工作室", status="active")
    db_session.add(other)
    db_session.flush()
    hidden = Project(
        workspace_id=other.id,
        slug=_slug("hid"),
        title="其他项目",
        status="active",
    )
    db_session.add(hidden)
    db_session.commit()
    response = client.post(
        f"/api/v1/projects/{hidden.id}/tasks",
        json={"title": "越权任务", "workspace_id": str(other.id)},
    )
    assert response.status_code == 422
    listed = client.get(
        f"/api/v1/projects/{hidden.id}/tasks",
        params={"workspace_id": str(other.id)},
    )
    assert listed.status_code == 422
    rejected = client.post(
        f"/api/v1/projects/{hidden.id}/tasks",
        json={"title": "越权任务"},
    )
    assert rejected.status_code == 404
    assert rejected.json()["detail"]["code"] == "project_not_found"


def test_create_task_rejects_client_workspace_id(client: TestClient) -> None:
    project = _create_project(client)
    body = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"title": "请求体工作区", "workspace_id": str(uuid4())},
    )
    assert body.status_code == 422
    assert body.json()["detail"]["code"] == "workspace_id_not_allowed"
    query = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        params={"workspace_id": str(uuid4())},
        json={"title": "查询工作区"},
    )
    assert query.status_code == 422
    assert query.json()["detail"]["code"] == "workspace_id_not_allowed"
    listed = client.get(f"/api/v1/projects/{project['id']}/tasks")
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


def test_create_task_rejects_unknown_fields(client: TestClient) -> None:
    project = _create_project(client)
    response = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"title": "未知字段", "priority": "high"},
    )
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    listed = client.get(f"/api/v1/projects/{project['id']}/tasks")
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


def test_create_task_archived_project_is_rejected(client: TestClient) -> None:
    project = _create_project(client)
    existing = _create_task(client, project["id"], "归档前的任务")
    archived = client.post(f"/api/v1/projects/{project['id']}/archive")
    assert archived.status_code == 200
    rejected = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"title": "归档后的任务"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "project_archived"
    listed = client.get(f"/api/v1/projects/{project['id']}/tasks")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [existing["id"]]
    task_archived = client.post(f"/api/v1/tasks/{existing['id']}/archive")
    assert task_archived.status_code == 200
    assert task_archived.json()["status"] == "cancelled"


def test_list_pagination_status_and_keyword(client: TestClient) -> None:
    project = _create_project(client)
    prefix = uuid4().hex[:8]
    first = _create_task(client, project["id"], f"{prefix}-码头")
    second = _create_task(client, project["id"], f"{prefix}-灯塔")
    third = _create_task(client, project["id"], "无关标题")
    cancelled = _create_task(client, project["id"], f"{prefix}-已归档")
    archived = client.post(f"/api/v1/tasks/{cancelled['id']}/archive")
    assert archived.status_code == 200

    page_one = client.get(
        f"/api/v1/projects/{project['id']}/tasks",
        params={"keyword": prefix, "page": 1, "page_size": 1},
    )
    page_two = client.get(
        f"/api/v1/projects/{project['id']}/tasks",
        params={"keyword": prefix, "page": 2, "page_size": 1},
    )
    assert page_one.status_code == 200
    assert page_one.json()["total"] == 2
    assert len(page_one.json()["items"]) == 1
    assert page_two.json()["total"] == 2
    assert len(page_two.json()["items"]) == 1
    visible_ids = {
        item["id"]
        for item in client.get(
            f"/api/v1/projects/{project['id']}/tasks",
            params={"keyword": prefix},
        ).json()["items"]
    }
    assert visible_ids == {first["id"], second["id"]}
    only_cancelled = client.get(
        f"/api/v1/projects/{project['id']}/tasks",
        params={"status": "cancelled"},
    )
    assert [item["id"] for item in only_cancelled.json()["items"]] == [cancelled["id"]]
    only_draft = client.get(
        f"/api/v1/projects/{project['id']}/tasks",
        params={"status": "draft", "keyword": prefix},
    )
    assert {item["id"] for item in only_draft.json()["items"]} == {first["id"], second["id"]}
    by_title = client.get(
        f"/api/v1/projects/{project['id']}/tasks",
        params={"keyword": "灯塔"},
    )
    assert [item["id"] for item in by_title.json()["items"]] == [second["id"]]
    assert third["id"] not in {item["id"] for item in by_title.json()["items"]}


def test_get_and_update_task(client: TestClient) -> None:
    project = _create_project(client)
    created = _create_task(client, project["id"], "原标题")
    detail = client.get(f"/api/v1/tasks/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["title"] == "原标题"
    assert detail.json()["project_id"] == project["id"]
    updated = client.patch(
        f"/api/v1/tasks/{created['id']}",
        json={"title": "新标题", "assignee_role": "reviewer"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "新标题"
    assert updated.json()["assignee_role"] == "reviewer"
    assert updated.json()["status"] == "draft"
    assert updated.json()["id"] == created["id"]
    assert updated.json()["workspace_id"] == created["workspace_id"]
    assert updated.json()["project_id"] == created["project_id"]
    assert updated.json()["status_changed_at"] == created["status_changed_at"]
    empty = client.patch(f"/api/v1/tasks/{created['id']}", json={})
    assert empty.status_code == 422
    assert empty.json()["detail"]["code"] == "task_update_empty"
    null_title = client.patch(f"/api/v1/tasks/{created['id']}", json={"title": None})
    assert null_title.status_code == 422
    forbidden = client.patch(
        f"/api/v1/tasks/{created['id']}",
        json={"status": "queued", "workspace_id": created["workspace_id"]},
    )
    assert forbidden.status_code == 422


def test_invalid_task_status(client: TestClient, db_session: Session) -> None:
    project = _create_project(client)
    created = _create_task(client, project["id"], "状态任务")
    rejected = client.post(
        f"/api/v1/projects/{project['id']}/tasks",
        json={"title": "直接运行", "status": "running"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "task_status_invalid"
    bad_filter = client.get(
        f"/api/v1/projects/{project['id']}/tasks",
        params={"status": "archived"},
    )
    assert bad_filter.status_code == 422
    assert bad_filter.json()["detail"]["code"] == "task_status_invalid"

    task = db_session.get(VideoTask, created["id"])
    assert task is not None
    past = datetime(2020, 1, 1, tzinfo=UTC)
    task.status = "succeeded"
    task.status_changed_at = past
    db_session.commit()
    archived = client.post(f"/api/v1/tasks/{created['id']}/archive")
    assert archived.status_code == 422
    assert archived.json()["detail"]["code"] == "task_status_transition_invalid"
    db_session.refresh(task)
    assert task.status == "succeeded"
    assert task.status_changed_at == past

    for allowed in ("draft", "queued", "running", "failed"):
        task.status = allowed
        task.status_changed_at = past
        db_session.commit()
        changed = client.post(f"/api/v1/tasks/{created['id']}/archive")
        assert changed.status_code == 200
        assert changed.json()["status"] == "cancelled"
        db_session.refresh(task)
        assert task.status_changed_at != past
        db_session.refresh(task)
        unchanged_status_at = task.status_changed_at
        unchanged_updated_at = task.updated_at
        repeated = client.post(f"/api/v1/tasks/{created['id']}/archive")
        assert repeated.status_code == 200
        db_session.refresh(task)
        assert task.status == "cancelled"
        assert task.status_changed_at == unchanged_status_at
        assert task.updated_at == unchanged_updated_at
        assert task.status_changed_at.isoformat() == changed.json()["status_changed_at"].replace("Z", "+00:00")


def test_other_workspace_task_cannot_be_read_or_changed(
    client: TestClient,
    db_session: Session,
) -> None:
    other = Workspace(slug=_slug("ws"), name="其他工作室", status="active")
    db_session.add(other)
    db_session.flush()
    project = Project(
        workspace_id=other.id,
        slug=_slug("hid"),
        title="其他项目",
        status="active",
    )
    db_session.add(project)
    db_session.flush()
    hidden = VideoTask(
        workspace_id=other.id,
        project_id=project.id,
        title="其他任务",
        assignee_role="media",
        status="queued",
        status_changed_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    db_session.add(hidden)
    db_session.commit()
    original = _task_state(hidden)

    detail = client.get(f"/api/v1/tasks/{hidden.id}")
    assert detail.status_code == 404
    assert detail.json()["detail"]["code"] == "task_not_found"
    db_session.refresh(hidden)
    assert _task_state(hidden) == original

    updated = client.patch(f"/api/v1/tasks/{hidden.id}", json={"title": "被改掉"})
    assert updated.status_code == 404
    assert updated.json()["detail"]["code"] == "task_not_found"
    db_session.refresh(hidden)
    assert _task_state(hidden) == original

    archived = client.post(f"/api/v1/tasks/{hidden.id}/archive")
    assert archived.status_code == 404
    assert archived.json()["detail"]["code"] == "task_not_found"
    db_session.refresh(hidden)
    assert _task_state(hidden) == original


def test_archive_keeps_executions_and_assets(client: TestClient, db_session: Session) -> None:
    project = _create_project(client)
    created = _create_task(client, project["id"], "保留关联")
    execution = TaskExecution(
        workspace_id=created["workspace_id"],
        video_task_id=created["id"],
        attempt_number=1,
        status="pending",
        trigger="manual",
    )
    asset = Asset(
        workspace_id=created["workspace_id"],
        project_id=created["project_id"],
        video_task_id=created["id"],
        kind="material",
        logical_name="master",
        version=1,
        storage_path=f"projects/{uuid4().hex}.txt",
        byte_size=12,
        format="txt",
        origin="manual",
    )
    db_session.add(execution)
    db_session.add(asset)
    db_session.commit()
    execution_id = execution.id
    asset_id = asset.id
    storage_path = asset.storage_path

    archived = client.post(f"/api/v1/tasks/{created['id']}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "cancelled"
    stored_execution = db_session.get(TaskExecution, execution_id)
    stored_asset = db_session.get(Asset, asset_id)
    assert stored_execution is not None
    assert stored_asset is not None
    assert stored_execution.status == "pending"
    assert str(stored_execution.video_task_id) == created["id"]
    assert str(stored_asset.video_task_id) == created["id"]
    assert stored_asset.storage_path == storage_path
    remaining_executions = db_session.scalars(
        select(TaskExecution).where(TaskExecution.video_task_id == created["id"])
    ).all()
    remaining_assets = db_session.scalars(
        select(Asset).where(Asset.video_task_id == created["id"])
    ).all()
    assert len(remaining_executions) == 1
    assert len(remaining_assets) == 1


def test_database_error_rolls_back(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_project(client)
    real_flush = Session.flush

    def fail_flush(self: Session, *args: object, **kwargs: object) -> None:
        real_flush(self, *args, **kwargs)
        raise OperationalError("INSERT", {}, Exception("forced database failure"))

    monkeypatch.setattr(Session, "flush", fail_flush)
    with pytest.raises(OperationalError):
        client.post(
            f"/api/v1/projects/{project['id']}/tasks",
            json={"title": "失败的任务"},
        )
    monkeypatch.undo()
    with db_session.no_autoflush:
        stored = db_session.connection().execute(
            text("SELECT count(*) FROM video_tasks WHERE title = '失败的任务'")
        ).scalar_one()
    assert stored == 0


def test_integrity_error_is_not_a_business_conflict(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_project(client)
    real_flush = Session.flush

    def fail_flush(self: Session, *args: object, **kwargs: object) -> None:
        real_flush(self, *args, **kwargs)
        raise IntegrityError("INSERT", {}, Exception("forced integrity failure"))

    monkeypatch.setattr(Session, "flush", fail_flush)
    with pytest.raises(IntegrityError):
        client.post(
            f"/api/v1/projects/{project['id']}/tasks",
            json={"title": "完整性失败的任务"},
        )
    monkeypatch.undo()
    with db_session.no_autoflush:
        stored = db_session.connection().execute(
            text("SELECT count(*) FROM video_tasks WHERE title = '完整性失败的任务'")
        ).scalar_one()
    assert stored == 0
