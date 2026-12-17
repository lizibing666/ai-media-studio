"""Acceptance checks for asset concurrency, path safety, and transactions.

These tests use the real PostgreSQL database. Committed rows are deleted afterward.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from threading import Barrier, Thread
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.session import create_db_engine, get_db
from app.main import app
from app.models import Asset, Project, TaskExecution, VideoTask, Workspace
from app.schemas.asset import AssetCreate
from app.services.assets import (
    AssetArchivedError,
    AssetPathConflictError,
    create_asset,
    get_storage_root,
    link_asset,
    lock_project,
    update_asset,
)
from app.services.projects import archive_project
from app.services.video_tasks import ProjectArchivedError, archive_task, lock_task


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


def _slug() -> str:
    return f"accept-{uuid4().hex[:10]}"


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


def _call(engine: Engine, fn, lock_timeout: str = "3s") -> None:
    session = Session(engine)
    try:
        with session.begin():
            session.connection().execute(text(f"SET LOCAL lock_timeout = '{lock_timeout}'"))
            fn(session)
    finally:
        session.close()


def _payload(
    workspace_id: UUID,
    project_id: UUID,
    name: str,
    logical_name: str,
    task_id: UUID | None = None,
) -> AssetCreate:
    return AssetCreate(
        kind="cover",
        logical_name=logical_name,
        storage_path=f"assets/{workspace_id}/{project_id}/{name}",
        byte_size=4,
        format="png",
        video_task_id=task_id,
    )


def _project_with_task(engine: Engine) -> tuple[UUID, UUID, UUID]:
    setup = Session(engine)
    workspace_id = _workspace_id(setup)
    project = Project(
        workspace_id=workspace_id,
        slug=_slug(),
        title="验收项目",
        status="active",
    )
    setup.add(project)
    setup.flush()
    task = VideoTask(
        workspace_id=workspace_id,
        project_id=project.id,
        title="验收任务",
        assignee_role="media",
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    setup.add(task)
    setup.commit()
    ids = (workspace_id, project.id, task.id)
    setup.close()
    return ids


def test_acceptance_create_commits_before_project_archive() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, _task_id = _project_with_task(engine)
        payload = _payload(workspace_id, project_id, "first.png", "first")

        def creator(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                lock_project(session, workspace_id, project_id)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))
                create_asset(session, workspace_id, project_id, payload)

            _call(engine, body)

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_project(session, workspace_id, project_id))

        errors = _run_together(creator, archiver)
        assert errors == [None, None]
        check = Session(engine)
        try:
            project = check.get(Project, project_id)
            rows = list(check.scalars(select(Asset).where(Asset.project_id == project_id)))
            assert project is not None
            assert project.status == "archived"
            assert len(rows) == 1
            assert rows[0].status == "active"
            assert rows[0].version == 1
            assert rows[0].video_task_id is None
            assert not (get_storage_root() / rows[0].storage_path).exists()
        finally:
            check.close()
        with TestClient(app) as api:
            rejected = api.post(
                f"/api/v1/projects/{project_id}/assets",
                json={
                    "kind": "cover",
                    "logical_name": "second",
                    "storage_path": f"assets/{workspace_id}/{project_id}/second.png",
                    "byte_size": 4,
                    "format": "png",
                },
            )
        assert rejected.status_code == 422
        assert rejected.json()["detail"]["code"] == "project_archived"
        check = Session(engine)
        try:
            rows = list(check.scalars(select(Asset).where(Asset.project_id == project_id)))
            assert len(rows) == 1
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_acceptance_link_commits_before_task_archive() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_id = _project_with_task(engine)
        setup = Session(engine)
        asset = Asset(
            workspace_id=workspace_id,
            project_id=project_id,
            kind="cover",
            logical_name="poster",
            version=1,
            storage_path=f"assets/{workspace_id}/{project_id}/{uuid4().hex}.png",
            byte_size=2,
            format="png",
            origin="manual",
            status="active",
        )
        setup.add(asset)
        setup.commit()
        asset_id = asset.id
        setup.close()
        observed: dict[str, object] = {}

        def linker(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                lock_project(session, workspace_id, project_id)
                lock_task(session, workspace_id, task_id)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))
                linked = link_asset(session, workspace_id, asset_id, task_id)
                observed["version"] = linked.version
                observed["updated_at"] = linked.updated_at

            _call(engine, body)

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_task(session, workspace_id, task_id))

        errors = _run_together(linker, archiver)
        assert errors == [None, None]
        check = Session(engine)
        try:
            stored = check.get(Asset, asset_id)
            task = check.get(VideoTask, task_id)
            assert stored is not None and task is not None
            assert task.status == "cancelled"
            assert stored.video_task_id == task_id
            assert stored.status == "active"
            assert stored.version == observed["version"] == 1
            assert stored.updated_at == observed["updated_at"]
            assert not (get_storage_root() / stored.storage_path).exists()
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_acceptance_link_commits_before_asset_archive() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_id = _project_with_task(engine)
        setup = Session(engine)
        asset = Asset(
            workspace_id=workspace_id,
            project_id=project_id,
            kind="cover",
            logical_name="poster",
            version=1,
            storage_path=f"assets/{workspace_id}/{project_id}/{uuid4().hex}.png",
            byte_size=2,
            format="png",
            origin="manual",
            status="active",
        )
        setup.add(asset)
        setup.commit()
        asset_id = asset.id
        setup.close()

        def linker(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                lock_project(session, workspace_id, project_id)
                lock_task(session, workspace_id, task_id)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))
                link_asset(session, workspace_id, asset_id, task_id)

            _call(engine, body)

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_asset_call(session))

        def archive_asset_call(session: Session) -> None:
            from app.services.assets import archive_asset

            archive_asset(session, workspace_id, asset_id)

        errors = _run_together(linker, archiver)
        assert errors == [None, None]
        follow_up = Session(engine)
        try:
            with follow_up.begin():
                follow_up.connection().execute(text("SET LOCAL lock_timeout = '3s'"))
                with pytest.raises(AssetArchivedError):
                    link_asset(follow_up, workspace_id, asset_id, task_id)
            with follow_up.begin():
                with pytest.raises(AssetArchivedError):
                    update_asset(follow_up, workspace_id, asset_id, {"format": "jpg"})
            stored = follow_up.get(Asset, asset_id)
            assert stored is not None
            assert stored.status == "archived"
            assert stored.video_task_id == task_id
            assert stored.version == 1
            assert stored.format == "png"
        finally:
            follow_up.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_acceptance_task_level_versions_stay_unique() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, task_id = _project_with_task(engine)
        payloads = [
            _payload(workspace_id, project_id, "a.png", "shared", task_id),
            _payload(workspace_id, project_id, "b.png", "shared", task_id),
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
            task = check.get(VideoTask, task_id)
            assert task is not None
            assert task.status == "draft"
            assert sorted(row.version for row in rows) == [1, 2]
            assert {row.video_task_id for row in rows} == {task_id}
            assert len({(row.video_task_id, row.kind, row.logical_name, row.version) for row in rows}) == 2
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_acceptance_path_conflict_rolls_back_the_loser() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, _task_id = _project_with_task(engine)
        shared = f"assets/{workspace_id}/{project_id}/same.png"
        payloads = [
            AssetCreate(
                kind="cover",
                logical_name="left",
                storage_path=shared,
                byte_size=4,
                format="png",
            ),
            AssetCreate(
                kind="cover",
                logical_name="right",
                storage_path=shared,
                byte_size=4,
                format="png",
            ),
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
        assert sum(error is None for error in errors) == 1
        assert any(isinstance(error, AssetPathConflictError) for error in errors)
        check = Session(engine)
        try:
            rows = list(check.scalars(select(Asset).where(Asset.project_id == project_id)))
            assert len(rows) == 1
            assert rows[0].storage_path == shared
            assert rows[0].version == 1
            assert not (get_storage_root() / shared).exists()
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


def test_acceptance_lock_timeout_is_not_swallowed() -> None:
    engine = create_db_engine()
    project_id: UUID | None = None
    try:
        workspace_id, project_id, _task_id = _project_with_task(engine)
        payload = _payload(workspace_id, project_id, "blocked.png", "blocked")

        def holder(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                lock_project(session, workspace_id, project_id)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.8)"))

            _call(engine, body)

        def blocked(barrier: Barrier) -> None:
            barrier.wait(timeout=5)

            def body(session: Session) -> None:
                session.connection().execute(text("SET LOCAL lock_timeout = '200ms'"))
                create_asset(session, workspace_id, project_id, payload)

            _call(engine, body)

        errors = _run_together(holder, blocked)
        assert errors[0] is None
        assert isinstance(errors[1], OperationalError)
        assert not isinstance(errors[1], (ProjectArchivedError, AssetPathConflictError))
        check = Session(engine)
        try:
            project = check.get(Project, project_id)
            rows = list(check.scalars(select(Asset).where(Asset.project_id == project_id)))
            assert project is not None
            assert project.status == "active"
            assert rows == []
        finally:
            check.close()
    finally:
        if project_id is not None:
            _cleanup(engine, project_id)
        else:
            engine.dispose()


@pytest.mark.parametrize(
    "storage_path",
    [
        "assets/{workspace}/{project}/nul\x00.png",
        "assets/{workspace}/{project}/del\x7f.png",
        "assets/{workspace}/{project}/ctrl\x01.png",
        "",
    ],
)
def test_acceptance_control_and_empty_paths_are_rejected(
    client: TestClient,
    storage_path: str,
) -> None:
    project = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": "路径验收", "status": "active"},
    )
    assert project.status_code == 201, project.text
    body = project.json()
    path = storage_path.format(workspace=body["workspace_id"], project=body["id"])
    response = client.post(
        f"/api/v1/projects/{body['id']}/assets",
        json={
            "kind": "cover",
            "logical_name": uuid4().hex,
            "storage_path": path,
            "byte_size": 1,
            "format": "png",
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "asset_path_invalid"
    listed = client.get(f"/api/v1/projects/{body['id']}/assets")
    assert listed.json()["total"] == 0


def test_acceptance_symlink_loop_returns_path_error(client: TestClient, monkeypatch, tmp_path) -> None:
    project = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": "符号链接环", "status": "active"},
    )
    assert project.status_code == 201, project.text
    body = project.json()
    root = tmp_path / "storage"
    parent = root / "assets" / body["workspace_id"] / body["id"]
    parent.mkdir(parents=True)
    (parent / "loop-a").symlink_to("loop-b")
    (parent / "loop-b").symlink_to("loop-a")
    monkeypatch.setattr("app.services.assets.get_storage_root", lambda: root)
    response = client.post(
        f"/api/v1/projects/{body['id']}/assets",
        json={
            "kind": "cover",
            "logical_name": "loop",
            "storage_path": f"assets/{body['workspace_id']}/{body['id']}/loop-a/cover.png",
            "byte_size": 1,
            "format": "png",
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "asset_path_invalid"
    assert not (parent / "cover.png").exists()
    assert list(root.rglob("cover.png")) == []
