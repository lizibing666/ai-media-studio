"""Archive locks use separate sessions. Rows created here are deleted afterward."""

from datetime import UTC, datetime
from threading import Barrier, Thread
from uuid import UUID, uuid4

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.db.session import create_db_engine
from app.models import Asset, Project, TaskExecution, VideoTask, Workspace
from app.services.projects import archive_project, lock_project
from app.services.video_tasks import archive_task, lock_task


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _workspace_id(session: Session) -> UUID:
    workspace_id = session.scalar(select(Workspace.id).where(Workspace.slug == "local"))
    assert workspace_id is not None
    return workspace_id


def _cleanup(engine: object, project_id: UUID) -> None:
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


def _call(engine: object, fn) -> None:
    session = Session(engine)
    try:
        with session.begin():
            session.connection().execute(text("SET LOCAL lock_timeout = '3s'"))
            fn(session)
    finally:
        session.close()


def test_project_archive_rechecks_status_after_project_lock() -> None:
    engine = create_db_engine()
    setup = Session(engine)
    workspace_id = _workspace_id(setup)
    project = Project(
        workspace_id=workspace_id,
        slug=_slug("proj"),
        title="原标题",
        status="active",
    )
    setup.add(project)
    setup.commit()
    project_id = project.id
    setup.close()
    observed: dict[str, object] = {}
    try:
        def writer(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                locked = lock_project(session, workspace_id, project_id)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))
                locked.status = "archived"
                locked.title = "对方先归档"
                session.flush()
                observed["updated_at"] = locked.updated_at

            _call(engine, body)

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_project(session, workspace_id, project_id))

        errors = _run_together(writer, archiver)
        assert errors == [None, None]
        check = Session(engine)
        try:
            stored = check.get(Project, project_id)
            assert stored is not None
            assert stored.status == "archived"
            assert stored.title == "对方先归档"
            assert stored.updated_at == observed["updated_at"]
        finally:
            check.close()
    finally:
        _cleanup(engine, project_id)


def test_project_archive_follows_project_then_task_lock() -> None:
    engine = create_db_engine()
    setup = Session(engine)
    workspace_id = _workspace_id(setup)
    project = Project(
        workspace_id=workspace_id,
        slug=_slug("proj"),
        title="锁顺序",
        status="active",
    )
    setup.add(project)
    setup.flush()
    task = VideoTask(
        workspace_id=workspace_id,
        project_id=project.id,
        title="原任务",
        assignee_role="media",
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    setup.add(task)
    setup.commit()
    project_id = project.id
    task_id = task.id
    setup.close()
    try:
        def writer(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                locked_project = lock_project(session, workspace_id, project_id)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))
                locked_task = lock_task(session, workspace_id, task_id)
                locked_project.summary = "并发写入"
                locked_task.title = "任务仍在"

            _call(engine, body)

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_project(session, workspace_id, project_id))

        errors = _run_together(writer, archiver)
        assert errors == [None, None]
        check = Session(engine)
        try:
            stored_project = check.get(Project, project_id)
            stored_task = check.get(VideoTask, task_id)
            assert stored_project is not None
            assert stored_task is not None
            assert stored_project.status == "archived"
            assert stored_project.summary == "并发写入"
            assert stored_task.title == "任务仍在"
            assert stored_task.status == "draft"
        finally:
            check.close()
    finally:
        _cleanup(engine, project_id)


def test_task_archive_locks_project_before_task_and_keeps_children() -> None:
    engine = create_db_engine()
    setup = Session(engine)
    workspace_id = _workspace_id(setup)
    project = Project(
        workspace_id=workspace_id,
        slug=_slug("task"),
        title="任务归档",
        status="active",
    )
    setup.add(project)
    setup.flush()
    task = VideoTask(
        workspace_id=workspace_id,
        project_id=project.id,
        title="原任务",
        assignee_role="writer",
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    setup.add(task)
    setup.flush()
    execution = TaskExecution(
        workspace_id=workspace_id,
        video_task_id=task.id,
        attempt_number=1,
        status="pending",
        trigger="manual",
    )
    asset = Asset(
        workspace_id=workspace_id,
        project_id=project.id,
        video_task_id=task.id,
        kind="material",
        logical_name="master",
        version=1,
        storage_path=f"projects/{uuid4().hex}.txt",
        byte_size=8,
        format="txt",
        origin="manual",
    )
    setup.add(execution)
    setup.add(asset)
    setup.commit()
    project_id = project.id
    task_id = task.id
    execution_id = execution.id
    asset_id = asset.id
    storage_path = asset.storage_path
    setup.close()
    try:
        def writer(barrier: Barrier) -> None:
            def body(session: Session) -> None:
                lock_project(session, workspace_id, project_id)
                barrier.wait(timeout=5)
                session.connection().execute(text("SELECT pg_sleep(0.4)"))
                locked_task = lock_task(session, workspace_id, task_id)
                locked_task.title = "锁顺序已写入"

            _call(engine, body)

        def archiver(barrier: Barrier) -> None:
            barrier.wait(timeout=5)
            _call(engine, lambda session: archive_task(session, workspace_id, task_id))

        errors = _run_together(writer, archiver)
        assert errors == [None, None]
        check = Session(engine)
        try:
            stored_task = check.get(VideoTask, task_id)
            stored_execution = check.get(TaskExecution, execution_id)
            stored_asset = check.get(Asset, asset_id)
            assert stored_task is not None
            assert stored_execution is not None
            assert stored_asset is not None
            assert stored_task.status == "cancelled"
            assert stored_task.title == "锁顺序已写入"
            assert stored_execution.status == "pending"
            assert stored_execution.video_task_id == task_id
            assert stored_asset.video_task_id == task_id
            assert stored_asset.storage_path == storage_path
            assert stored_asset.status == "active"
            assert stored_asset.byte_size == 8
        finally:
            check.close()
    finally:
        _cleanup(engine, project_id)
