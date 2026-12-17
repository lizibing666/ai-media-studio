"""Execution API tests. API inserts stay inside a rolled-back transaction.

Concurrent cases use separate committed rows and delete those rows afterward.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from threading import Barrier, Thread
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import UniqueViolation
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.db.session import create_db_engine, get_db
from app.main import app
from app.models import Asset, Project, TaskExecution, VideoTask, Workspace
from app.schemas.execution import ExecutionCreate, ExecutionTransition
from app.services.executions import (
    ExecutionAlreadyActiveError,
    ExecutionAttemptConflictError,
    TaskStatusTransitionError,
    _constraint_name,
    _flush_execution,
    create_execution,
    transition_execution,
)
from app.services.video_tasks import archive_task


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


def _slug(prefix: str = "p") -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _create_project(client: TestClient, status: str = "active") -> dict:
    response = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": "执行项目", "status": status},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_task(client: TestClient, project_id: str, title: str = "执行任务") -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/tasks",
        json={"title": title, "assignee_role": "writer"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create_execution(client: TestClient, task_id: str, trigger: str = "manual", **extra: object) -> dict:
    response = client.post(
        f"/api/v1/tasks/{task_id}/executions",
        json={"trigger": trigger, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _transition(client: TestClient, execution_id: str, status: str, **extra: object) -> dict:
    response = client.post(
        f"/api/v1/executions/{execution_id}/transition",
        json={"status": status, **extra},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_create_execution_queues_task(client: TestClient) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    digest = "a" * 64
    created = _create_execution(
        client,
        task["id"],
        prompt_key="prompts/writer.md",
        prompt_sha256=digest,
        external_ref="manual-1",
    )
    assert created["status"] == "pending"
    assert created["trigger"] == "manual"
    assert created["attempt_number"] == 1
    assert created["video_task_id"] == task["id"]
    assert created["workspace_id"] == task["workspace_id"]
    assert created["started_at"] is None
    assert created["finished_at"] is None
    assert created["duration_ms"] is None
    assert created["prompt_key"] == "prompts/writer.md"
    assert created["prompt_sha256"] == digest
    detail = client.get(f"/api/v1/tasks/{task['id']}")
    assert detail.json()["status"] == "queued"
    assert detail.json()["assignee_role"] == "writer"


def test_create_execution_rejects_missing_other_workspace_and_archived(
    client: TestClient,
    db_session: Session,
) -> None:
    missing = client.post(f"/api/v1/tasks/{uuid4()}/executions", json={"trigger": "manual"})
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "task_not_found"

    other = Workspace(slug=_slug("ws"), name="其他工作室", status="active")
    db_session.add(other)
    db_session.flush()
    hidden_project = Project(
        workspace_id=other.id,
        slug=_slug("hid"),
        title="其他项目",
        status="active",
    )
    db_session.add(hidden_project)
    db_session.flush()
    hidden_task = VideoTask(
        workspace_id=other.id,
        project_id=hidden_project.id,
        title="其他任务",
        assignee_role="media",
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    db_session.add(hidden_task)
    db_session.commit()
    foreign = client.post(
        f"/api/v1/tasks/{hidden_task.id}/executions",
        json={"trigger": "manual"},
    )
    assert foreign.status_code == 404
    assert foreign.json()["detail"]["code"] == "task_not_found"

    project = _create_project(client)
    task = _create_task(client, project["id"])
    archived = client.post(f"/api/v1/projects/{project['id']}/archive")
    assert archived.status_code == 200
    rejected = client.post(
        f"/api/v1/tasks/{task['id']}/executions",
        json={"trigger": "manual"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "project_archived"


def test_create_execution_rejects_task_states_and_draft_retry(client: TestClient) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    retry = client.post(f"/api/v1/tasks/{task['id']}/executions", json={"trigger": "retry"})
    assert retry.status_code == 422
    assert retry.json()["detail"]["code"] == "execution_trigger_invalid"

    created = _create_execution(client, task["id"])
    again = client.post(f"/api/v1/tasks/{task['id']}/executions", json={"trigger": "manual"})
    assert again.status_code == 422
    assert again.json()["detail"]["code"] == "task_status_transition_invalid"
    _transition(client, created["id"], "cancelled")
    after_cancel = client.post(
        f"/api/v1/tasks/{task['id']}/executions",
        json={"trigger": "manual"},
    )
    assert after_cancel.status_code == 422
    assert after_cancel.json()["detail"]["code"] == "task_status_transition_invalid"


def test_list_pagination_and_detail(client: TestClient) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    first = _create_execution(client, task["id"])
    _transition(client, first["id"], "running")
    _transition(client, first["id"], "succeeded")
    second = _create_execution(client, task["id"], "retry")
    _transition(client, second["id"], "running")
    failed = _transition(client, second["id"], "failed", error_code="write_failed")
    third = _create_execution(client, task["id"], "manual")

    page = client.get(
        f"/api/v1/tasks/{task['id']}/executions",
        params={"page": 1, "page_size": 2},
    )
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert [item["attempt_number"] for item in page.json()["items"]] == [3, 2]
    only_failed = client.get(
        f"/api/v1/tasks/{task['id']}/executions",
        params={"status": "failed"},
    )
    assert [item["id"] for item in only_failed.json()["items"]] == [failed["id"]]
    detail = client.get(f"/api/v1/executions/{failed['id']}")
    assert detail.status_code == 200
    assert detail.json()["error_code"] == "write_failed"
    assert detail.json()["attempt_number"] == 2
    bad_status = client.get(
        f"/api/v1/tasks/{task['id']}/executions",
        params={"status": "archived"},
    )
    assert bad_status.status_code == 422
    assert bad_status.json()["detail"]["code"] == "execution_status_invalid"
    assert third["attempt_number"] == 3


def test_transition_time_rules_and_terminal(client: TestClient) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    created = _create_execution(client, task["id"])
    running = _transition(client, created["id"], "running")
    assert running["started_at"] is not None
    assert running["finished_at"] is None
    assert running["duration_ms"] is None
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"] == "running"
    failed = _transition(
        client,
        created["id"],
        "failed",
        error_code="render_failed",
        error_message="素材缺失",
    )
    assert failed["status"] == "failed"
    assert failed["finished_at"] is not None
    assert failed["duration_ms"] is not None
    assert failed["duration_ms"] >= 0
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"] == "failed"
    terminal = client.post(
        f"/api/v1/executions/{created['id']}/transition",
        json={"status": "running"},
    )
    assert terminal.status_code == 422
    assert terminal.json()["detail"]["code"] == "execution_status_terminal"
    stored = client.get(f"/api/v1/executions/{created['id']}")
    assert stored.json()["status"] == "failed"
    assert stored.json()["error_code"] == "render_failed"

    other = _create_task(client, project["id"], "取消任务")
    pending = _create_execution(client, other["id"])
    cancelled = _transition(client, pending["id"], "cancelled")
    assert cancelled["status"] == "cancelled"
    assert cancelled["started_at"] is None
    assert cancelled["finished_at"] is not None
    assert cancelled["duration_ms"] is None
    assert client.get(f"/api/v1/tasks/{other['id']}").json()["status"] == "cancelled"

    started = _create_task(client, project["id"], "启动后取消")
    started_execution = _create_execution(client, started["id"])
    _transition(client, started_execution["id"], "running")
    stopped = _transition(client, started_execution["id"], "cancelled")
    assert stopped["started_at"] is not None
    assert stopped["finished_at"] is not None
    assert stopped["duration_ms"] is not None
    assert client.get(f"/api/v1/tasks/{started['id']}").json()["status"] == "cancelled"
    extra_error = client.post(
        f"/api/v1/tasks/{started['id']}/executions",
        json={"trigger": "manual"},
    )
    assert extra_error.status_code == 422


def test_retry_and_rerun_keep_history_and_assets(client: TestClient, db_session: Session) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    first = _create_execution(client, task["id"])
    _transition(client, first["id"], "running")
    _transition(client, first["id"], "failed", error_code="draft_failed")
    asset = Asset(
        workspace_id=UUID(first["workspace_id"]),
        project_id=UUID(project["id"]),
        video_task_id=UUID(task["id"]),
        task_execution_id=UUID(first["id"]),
        kind="material",
        logical_name="master",
        version=1,
        storage_path=f"projects/{uuid4().hex}.txt",
        byte_size=4,
        format="txt",
        origin="manual",
    )
    db_session.add(asset)
    db_session.commit()
    retried = _create_execution(client, task["id"], "retry")
    assert retried["attempt_number"] == 2
    assert retried["status"] == "pending"
    assert client.get(f"/api/v1/executions/{first['id']}").json()["status"] == "failed"
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"] == "queued"
    stored_asset = db_session.get(Asset, asset.id)
    assert stored_asset is not None
    assert str(stored_asset.task_execution_id) == first["id"]
    _transition(client, retried["id"], "running")
    _transition(client, retried["id"], "succeeded")
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"] == "succeeded"
    rerun = _create_execution(client, task["id"], "manual")
    assert rerun["attempt_number"] == 3
    assert client.get(f"/api/v1/executions/{retried['id']}").json()["status"] == "succeeded"
    db_session.refresh(stored_asset)
    assert stored_asset.storage_path == asset.storage_path


def test_workspace_id_and_unknown_fields_are_rejected(client: TestClient) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    body = client.post(
        f"/api/v1/tasks/{task['id']}/executions",
        json={"trigger": "manual", "workspace_id": str(uuid4())},
    )
    assert body.status_code == 422
    assert body.json()["detail"]["code"] == "workspace_id_not_allowed"
    query = client.post(
        f"/api/v1/tasks/{task['id']}/executions",
        params={"workspace_id": str(uuid4())},
        json={"trigger": "manual"},
    )
    assert query.status_code == 422
    assert query.json()["detail"]["code"] == "workspace_id_not_allowed"
    unknown = client.post(
        f"/api/v1/tasks/{task['id']}/executions",
        json={"trigger": "manual", "attempt_number": 9},
    )
    assert unknown.status_code == 422
    assert isinstance(unknown.json()["detail"], list)
    listed = client.get(f"/api/v1/tasks/{task['id']}/executions")
    assert listed.json()["total"] == 0
    bad_hash = client.post(
        f"/api/v1/tasks/{task['id']}/executions",
        json={"trigger": "manual", "prompt_sha256": "ABC"},
    )
    assert bad_hash.status_code == 422


def test_list_executions_rejects_client_workspace_id(client: TestClient) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    created = _create_execution(client, task["id"])
    rejected = client.get(
        f"/api/v1/tasks/{task['id']}/executions",
        params={"workspace_id": str(uuid4()), "page": 1, "page_size": 20, "status": "pending"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == {
        "code": "workspace_id_not_allowed",
        "message": "workspace_id is taken from the local workspace.",
    }
    listed = client.get(
        f"/api/v1/tasks/{task['id']}/executions",
        params={"page": 1, "page_size": 20, "status": "pending", "unexpected": "1"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["page"] == 1
    assert listed.json()["page_size"] == 20
    assert listed.json()["items"][0]["id"] == created["id"]


def test_get_execution_rejects_client_workspace_id(client: TestClient) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    created = _create_execution(client, task["id"])
    rejected = client.get(
        f"/api/v1/executions/{created['id']}",
        params={"workspace_id": str(uuid4())},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == {
        "code": "workspace_id_not_allowed",
        "message": "workspace_id is taken from the local workspace.",
    }
    detail = client.get(
        f"/api/v1/executions/{created['id']}",
        params={"unexpected": "1"},
    )
    assert detail.status_code == 200
    assert detail.json()["id"] == created["id"]
    assert detail.json()["status"] == "pending"


class _NamedConstraint:
    def __init__(self, name: str | None) -> None:
        self.constraint_name = name


class _DriverError(Exception):
    def __init__(self, name: str | None) -> None:
        super().__init__("unique violation")
        self.diag = _NamedConstraint(name)


class _DiagWithoutName:
    pass


class _ErrorWithoutConstraintName(Exception):
    def __init__(self) -> None:
        super().__init__("unique violation")
        self.diag = _DiagWithoutName()


def _integrity_error(orig: BaseException | None) -> IntegrityError:
    return IntegrityError("INSERT", {}, orig)


def _session_flushing(exc: IntegrityError) -> MagicMock:
    session = MagicMock()
    session.in_transaction.return_value = True
    session.flush.side_effect = exc
    return session


def test_active_constraint_maps_to_already_active() -> None:
    error = _integrity_error(_DriverError("uq_task_executions_one_active"))
    session = _session_flushing(error)
    assert _constraint_name(error) == "uq_task_executions_one_active"
    with pytest.raises(ExecutionAlreadyActiveError) as caught:
        _flush_execution(session)
    assert caught.value.__cause__ is error
    session.rollback.assert_called_once()


def test_attempt_constraint_maps_to_attempt_conflict() -> None:
    error = _integrity_error(_DriverError("uq_task_executions_video_task_attempt"))
    session = _session_flushing(error)
    assert _constraint_name(error) == "uq_task_executions_video_task_attempt"
    with pytest.raises(ExecutionAttemptConflictError) as caught:
        _flush_execution(session)
    assert caught.value.__cause__ is error
    session.rollback.assert_called_once()


def test_unknown_constraint_reraises_integrity_error() -> None:
    error = _integrity_error(_DriverError("uq_other_constraint"))
    session = _session_flushing(error)
    assert _constraint_name(error) == "uq_other_constraint"
    with pytest.raises(IntegrityError) as caught:
        _flush_execution(session)
    assert caught.value is error
    session.rollback.assert_called_once()


class _WrappedDriverError(Exception):
    def __init__(self, inner: BaseException) -> None:
        super().__init__("wrapped driver error")
        self.inner = inner

    @property
    def driver_exception(self) -> BaseException:
        return self.inner


class _BrokenDriverWrapper(Exception):
    @property
    def driver_exception(self) -> BaseException:
        raise ValueError("driver exception is missing")


def test_constraint_name_reads_driver_exception_on_orig() -> None:
    error = _integrity_error(_WrappedDriverError(_DriverError("uq_task_executions_one_active")))
    assert _constraint_name(error) == "uq_task_executions_one_active"
    broken = _integrity_error(_BrokenDriverWrapper("missing driver exception"))
    assert _constraint_name(broken) is None


@pytest.mark.parametrize(
    "orig",
    [
        Exception("database rejected the write"),
        _ErrorWithoutConstraintName(),
        _DriverError(None),
        UniqueViolation("duplicate key"),
        None,
    ],
)
def test_integrity_error_without_constraint_name_is_reraised(orig: BaseException | None) -> None:
    error = _integrity_error(orig)
    session = _session_flushing(error)
    assert _constraint_name(error) is None
    with pytest.raises(IntegrityError) as caught:
        _flush_execution(session)
    assert caught.value is error
    session.rollback.assert_called_once()


def test_other_workspace_execution_is_hidden(client: TestClient, db_session: Session) -> None:
    other = Workspace(slug=_slug("ws"), name="其他工作室", status="active")
    db_session.add(other)
    db_session.flush()
    project = Project(workspace_id=other.id, slug=_slug("hid"), title="其他项目", status="active")
    db_session.add(project)
    db_session.flush()
    task = VideoTask(
        workspace_id=other.id,
        project_id=project.id,
        title="其他任务",
        assignee_role="media",
        status="queued",
        status_changed_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    db_session.add(task)
    db_session.flush()
    execution = TaskExecution(
        workspace_id=other.id,
        video_task_id=task.id,
        attempt_number=1,
        status="pending",
        trigger="manual",
    )
    db_session.add(execution)
    db_session.commit()
    original = (execution.status, execution.attempt_number, task.status, task.status_changed_at)
    detail = client.get(f"/api/v1/executions/{execution.id}")
    assert detail.status_code == 404
    assert detail.json()["detail"]["code"] == "execution_not_found"
    changed = client.post(
        f"/api/v1/executions/{execution.id}/transition",
        json={"status": "running"},
    )
    assert changed.status_code == 404
    assert changed.json()["detail"]["code"] == "execution_not_found"
    db_session.refresh(execution)
    db_session.refresh(task)
    assert (execution.status, execution.attempt_number, task.status, task.status_changed_at) == original


def test_database_error_rolls_back(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_project(client)
    task = _create_task(client, project["id"])
    real_flush = Session.flush

    def fail_flush(self: Session, *args: object, **kwargs: object) -> None:
        real_flush(self, *args, **kwargs)
        raise OperationalError("INSERT", {}, Exception("forced database failure"))

    monkeypatch.setattr(Session, "flush", fail_flush)
    with pytest.raises(OperationalError):
        client.post(f"/api/v1/tasks/{task['id']}/executions", json={"trigger": "manual"})
    monkeypatch.undo()
    with db_session.no_autoflush:
        stored = db_session.connection().execute(
            text("SELECT count(*) FROM task_executions WHERE video_task_id = :task_id"),
            {"task_id": task["id"]},
        ).scalar_one()
    assert stored == 0
    assert client.get(f"/api/v1/tasks/{task['id']}").json()["status"] == "draft"


def _committed_task(status: str, *, with_execution: bool = False) -> tuple[object, UUID, UUID, UUID]:
    engine = create_db_engine()
    session = Session(engine)
    try:
        workspace = session.scalar(select(Workspace).where(Workspace.slug == "local"))
        assert workspace is not None
        project = Project(
            workspace_id=workspace.id,
            slug=_slug("race"),
            title="并发项目",
            status="active",
        )
        session.add(project)
        session.flush()
        task = VideoTask(
            workspace_id=workspace.id,
            project_id=project.id,
            title="并发任务",
            assignee_role="media",
            status=status,
            status_changed_at=datetime(2020, 1, 1, tzinfo=UTC),
        )
        session.add(task)
        session.flush()
        if with_execution:
            session.add(
                TaskExecution(
                    workspace_id=workspace.id,
                    video_task_id=task.id,
                    attempt_number=1,
                    status="pending",
                    trigger="manual",
                )
            )
        session.commit()
        return engine, workspace.id, project.id, task.id
    except Exception:
        session.rollback()
        session.close()
        engine.dispose()
        raise
    finally:
        session.close()


def _cleanup_committed(engine: object, project_id: UUID, task_id: UUID) -> None:
    session = Session(engine)
    try:
        session.execute(delete(Asset).where(Asset.video_task_id == task_id))
        session.execute(delete(TaskExecution).where(TaskExecution.video_task_id == task_id))
        session.execute(delete(VideoTask).where(VideoTask.id == task_id))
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
            barrier.wait(timeout=5)
            fn()
        except BaseException as exc:  # noqa: BLE001
            errors[index] = exc

    threads = [Thread(target=run, args=(0, first)), Thread(target=run, args=(1, second))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
        assert not thread.is_alive()
    return errors


def _call_in_transaction(engine: object, fn) -> None:
    session = Session(engine)
    try:
        with session.begin():
            session.connection().execute(text("SET LOCAL lock_timeout = '3s'"))
            fn(session)
    finally:
        session.close()


def test_concurrent_creates_keep_one_attempt_and_one_active_execution() -> None:
    engine, _workspace_id, project_id, task_id = _committed_task("draft")
    try:
        errors = _run_together(
            lambda: _call_in_transaction(
                engine,
                lambda session: create_execution(
                    session,
                    session.get(VideoTask, task_id).workspace_id,
                    task_id,
                    ExecutionCreate(trigger="manual"),
                ),
            ),
            lambda: _call_in_transaction(
                engine,
                lambda session: create_execution(
                    session,
                    session.get(VideoTask, task_id).workspace_id,
                    task_id,
                    ExecutionCreate(trigger="n8n"),
                ),
            ),
        )
        assert sum(error is None for error in errors) == 1
        assert any(isinstance(error, TaskStatusTransitionError) for error in errors)
        check = Session(engine)
        try:
            rows = check.scalars(
                select(TaskExecution).where(TaskExecution.video_task_id == task_id)
            ).all()
            assert len(rows) == 1
            assert rows[0].attempt_number == 1
            assert rows[0].status == "pending"
            assert len([row for row in rows if row.status in {"pending", "running"}]) == 1
            task = check.get(VideoTask, task_id)
            assert task is not None
            assert task.status == "queued"
        finally:
            check.close()
    finally:
        _cleanup_committed(engine, project_id, task_id)


def test_concurrent_create_and_archive_do_not_lose_updates() -> None:
    engine, workspace_id, project_id, task_id = _committed_task("draft")
    try:
        errors = _run_together(
            lambda: _call_in_transaction(
                engine,
                lambda session: create_execution(
                    session,
                    workspace_id,
                    task_id,
                    ExecutionCreate(trigger="manual"),
                ),
            ),
            lambda: _call_in_transaction(
                engine,
                lambda session: archive_task(session, workspace_id, task_id),
            ),
        )
        assert all(error is None or isinstance(error, TaskStatusTransitionError) for error in errors)
        check = Session(engine)
        try:
            task = check.get(VideoTask, task_id)
            rows = check.scalars(
                select(TaskExecution).where(TaskExecution.video_task_id == task_id)
            ).all()
            assert task is not None
            assert task.status == "cancelled"
            assert len(rows) in {0, 1}
            if rows:
                assert rows[0].status == "pending"
                assert rows[0].attempt_number == 1
        finally:
            check.close()
    finally:
        _cleanup_committed(engine, project_id, task_id)


def test_concurrent_transition_and_archive_do_not_lose_updates() -> None:
    engine, workspace_id, project_id, task_id = _committed_task("queued", with_execution=True)
    try:
        check = Session(engine)
        execution_id = check.scalar(
            select(TaskExecution.id).where(TaskExecution.video_task_id == task_id)
        )
        check.close()
        assert execution_id is not None
        errors = _run_together(
            lambda: _call_in_transaction(
                engine,
                lambda session: transition_execution(
                    session,
                    workspace_id,
                    execution_id,
                    ExecutionTransition(status="running"),
                ),
            ),
            lambda: _call_in_transaction(
                engine,
                lambda session: archive_task(session, workspace_id, task_id),
            ),
        )
        assert all(
            error is None or isinstance(error, TaskStatusTransitionError) for error in errors
        )
        verify = Session(engine)
        try:
            task = verify.get(VideoTask, task_id)
            execution = verify.get(TaskExecution, execution_id)
            assert task is not None
            assert execution is not None
            assert task.status == "cancelled"
            assert execution.status in {"pending", "running"}
            assert execution.attempt_number == 1
        finally:
            verify.close()
    finally:
        _cleanup_committed(engine, project_id, task_id)


def test_execution_update_failure_leaves_task_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    engine, _workspace_id, project_id, task_id = _committed_task("queued", with_execution=True)
    try:
        session = Session(engine)
        execution = session.scalar(select(TaskExecution).where(TaskExecution.video_task_id == task_id))
        assert execution is not None
        execution_id = execution.id
        workspace_id = execution.workspace_id
        session.close()
        real_flush = Session.flush

        def fail_execution_flush(self: Session, *args: object, **kwargs: object) -> None:
            if self.in_transaction():
                for obj in list(self.dirty):
                    if isinstance(obj, TaskExecution):
                        obj.duration_ms = -1
            real_flush(self, *args, **kwargs)

        monkeypatch.setattr(Session, "flush", fail_execution_flush)
        try:
            with pytest.raises(IntegrityError):
                _call_in_transaction(
                    engine,
                    lambda db: transition_execution(
                        db,
                        workspace_id,
                        execution_id,
                        ExecutionTransition(status="running"),
                    ),
                )
        finally:
            monkeypatch.undo()
        verify = Session(engine)
        try:
            task = verify.get(VideoTask, task_id)
            stored = verify.get(TaskExecution, execution_id)
            assert task is not None
            assert stored is not None
            assert task.status == "queued"
            assert stored.status == "pending"
            assert stored.duration_ms is None
            assert stored.started_at is None
        finally:
            verify.close()
    finally:
        _cleanup_committed(engine, project_id, task_id)


def test_task_update_failure_leaves_execution_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    engine, workspace_id, project_id, task_id = _committed_task("queued", with_execution=True)
    try:
        lookup = Session(engine)
        execution_id = lookup.scalar(
            select(TaskExecution.id).where(TaskExecution.video_task_id == task_id)
        )
        lookup.close()
        assert execution_id is not None

        def break_task_status(task: VideoTask, new_status: str, now: datetime) -> None:
            task.status = "bogus"
            task.status_changed_at = now

        monkeypatch.setattr("app.services.executions._set_task_status", break_task_status)
        try:
            with pytest.raises(IntegrityError):
                _call_in_transaction(
                    engine,
                    lambda db: transition_execution(
                        db,
                        workspace_id,
                        execution_id,
                        ExecutionTransition(status="running"),
                    ),
                )
        finally:
            monkeypatch.undo()
        verify = Session(engine)
        try:
            task = verify.get(VideoTask, task_id)
            stored = verify.get(TaskExecution, execution_id)
            assert task is not None
            assert stored is not None
            assert task.status == "queued"
            assert task.status_changed_at == datetime(2020, 1, 1, tzinfo=UTC)
            assert stored.status == "pending"
            assert stored.started_at is None
        finally:
            verify.close()
    finally:
        _cleanup_committed(engine, project_id, task_id)
