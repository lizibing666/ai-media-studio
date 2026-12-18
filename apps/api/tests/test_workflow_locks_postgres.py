"""Workflow locks against a throwaway PostgreSQL 16.16 container.

The container is started only for this module. It does not mount a data
volume, does not read the studio database URL, and does not connect to the
studio database on port 5432.
"""

from __future__ import annotations

import socket
import subprocess
import threading
import time
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.db.base import Base
from app.models import (
    ContentIdea,
    Project,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStep,
    WorkflowStepRun,
    Workspace,
)
from app.services.workflow_locks import (
    WorkflowLockOrderError,
    WorkflowTransactionError,
    lock_content_idea,
    lock_instance_chain,
    lock_project,
    lock_step_runs,
    lock_workflow_definition,
    workflow_write,
)

WORKSPACE_ID = UUID("01000000-0000-0000-0000-000000000001")
PROJECT_A = UUID("10000000-0000-0000-0000-000000000001")
PROJECT_B = UUID("10000000-0000-0000-0000-000000000002")
IDEA_A = UUID("20000000-0000-0000-0000-000000000001")
IDEA_B = UUID("20000000-0000-0000-0000-000000000002")
DEFINITION_ID = UUID("30000000-0000-0000-0000-000000000001")
INSTANCE_LOW = UUID("40000000-0000-0000-0000-000000000001")
INSTANCE_MID = UUID("40000000-0000-0000-0000-000000000002")
INSTANCE_HIGH = UUID("40000000-0000-0000-0000-000000000003")
STEP_LOW = UUID("50000000-0000-0000-0000-000000000001")
STEP_MID = UUID("50000000-0000-0000-0000-000000000002")
STEP_HIGH = UUID("50000000-0000-0000-0000-000000000003")
RUN_LOW = UUID("60000000-0000-0000-0000-000000000001")
RUN_MID = UUID("60000000-0000-0000-0000-000000000002")
RUN_HIGH = UUID("60000000-0000-0000-0000-000000000003")
_STATE_KEY = "workflow_lock_state"
_IMAGE = "postgres:16.16-alpine3.25"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    if port == 5432:
        raise RuntimeError("refusing the studio database port")
    return port


def _docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        check=False,
        capture_output=True,
        text=True,
    )


def _wait_ready(engine, deadline: float) -> str:
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with engine.connect() as connection:
                version = connection.execute(text("select version()")).scalar_one()
            if "PostgreSQL 16.16" not in version:
                raise RuntimeError(version)
            return version
        except Exception as exc:
            last = exc
            time.sleep(0.25)
    raise RuntimeError(f"throwaway postgres did not become ready: {last}")


def _seed(engine) -> None:
    session = Session(engine)
    try:
        session.add(Workspace(id=WORKSPACE_ID, slug="lock-test", name="Lock Test", status="active"))
        session.flush()
        session.add_all(
            [
                Project(
                    id=PROJECT_A,
                    workspace_id=WORKSPACE_ID,
                    slug="alpha",
                    title="Alpha",
                    status="active",
                ),
                Project(
                    id=PROJECT_B,
                    workspace_id=WORKSPACE_ID,
                    slug="beta",
                    title="Beta",
                    status="active",
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                ContentIdea(
                    id=IDEA_A,
                    workspace_id=WORKSPACE_ID,
                    project_id=PROJECT_A,
                    title="Idea A",
                    status="active",
                ),
                ContentIdea(
                    id=IDEA_B,
                    workspace_id=WORKSPACE_ID,
                    project_id=PROJECT_A,
                    title="Idea B",
                    status="active",
                ),
            ]
        )
        session.flush()
        session.add(
            WorkflowDefinition(
                id=DEFINITION_ID,
                workspace_id=WORKSPACE_ID,
                slug="daily-note",
                version=1,
                title="Daily note",
                status="published",
            )
        )
        session.flush()
        session.add_all(
            [
                WorkflowStep(
                    id=step_id,
                    workspace_id=WORKSPACE_ID,
                    workflow_definition_id=DEFINITION_ID,
                    position=position,
                    step_key=step_key,
                    title=step_key,
                    role="writer",
                    executor_kind="manual",
                )
                for step_id, position, step_key in (
                    (STEP_LOW, 1, "draft"),
                    (STEP_MID, 2, "revise"),
                    (STEP_HIGH, 3, "finish"),
                )
            ]
        )
        session.flush()
        for instance_id in (INSTANCE_LOW, INSTANCE_MID, INSTANCE_HIGH):
            session.add(
                WorkflowInstance(
                    id=instance_id,
                    workspace_id=WORKSPACE_ID,
                    project_id=PROJECT_A,
                    content_idea_id=IDEA_A,
                    workflow_definition_id=DEFINITION_ID,
                    status="draft",
                )
            )
        session.flush()
        for run_id, step_id, key in (
            (RUN_LOW, STEP_LOW, "run-low"),
            (RUN_MID, STEP_MID, "run-mid"),
            (RUN_HIGH, STEP_HIGH, "run-high"),
        ):
            session.add(
                WorkflowStepRun(
                    id=run_id,
                    workspace_id=WORKSPACE_ID,
                    workflow_instance_id=INSTANCE_LOW,
                    workflow_definition_id=DEFINITION_ID,
                    workflow_step_id=step_id,
                    attempt_number=1,
                    idempotency_key=key,
                    status="pending",
                    trigger="manual",
                )
            )
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@pytest.fixture(scope="module")
def pg():
    port = _free_port()
    name = f"wf6d3b-r1-{port}"
    url = f"postgresql+psycopg://wf_lock@127.0.0.1:{port}/wf_lock"
    assert "5432" not in url
    started = _docker(
        "run",
        "--rm",
        "-d",
        "--name",
        name,
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "-e",
        "POSTGRES_USER=wf_lock",
        "-e",
        "POSTGRES_DB=wf_lock",
        "-p",
        f"127.0.0.1:{port}:5432",
        _IMAGE,
    )
    if started.returncode != 0:
        raise RuntimeError(started.stderr.strip() or started.stdout.strip())
    engine = create_engine(url, poolclass=NullPool)
    try:
        version = _wait_ready(engine, time.monotonic() + 40)
        Base.metadata.create_all(engine)
        _seed(engine)
        yield SimpleNamespace(engine=engine, url=url, version=version, container=name)
    finally:
        engine.dispose()
        _docker("rm", "-f", name)


def _session(pg) -> Session:
    return Session(pg.engine)


def _state(session: Session):
    return session.info.get(_STATE_KEY)


def _sqlstate(exc: BaseException) -> str | None:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        origin = getattr(current, "orig", None)
        state = getattr(origin, "sqlstate", None)
        if isinstance(state, str):
            return state
        current = current.__cause__ or current.__context__
    return None


def _database_scalar(engine, statement: str) -> int:
    with engine.connect() as connection:
        value = connection.execute(text(statement)).scalar_one()
    return int(value)


def test_throwaway_database_is_not_the_studio_database(pg) -> None:
    assert pg.url.startswith("postgresql+psycopg://wf_lock@127.0.0.1:")
    assert ":5432/" not in pg.url
    assert "PostgreSQL 16.16" in pg.version
    with pg.engine.connect() as connection:
        current = connection.execute(text("select current_database()")).scalar_one()
    assert current == "wf_lock"


def test_lock_state_survives_the_block_and_clears_on_commit(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
        state = _state(session)
        assert state is not None
        assert state.ids["project"] == PROJECT_A
        assert session.in_transaction() is True
        session.commit()
        assert _state(session) is None
        assert session.in_transaction() is False
        session.begin()
        with workflow_write(session):
            locked = lock_project(session, WORKSPACE_ID, PROJECT_B)
        assert locked.id == PROJECT_B
        assert _state(session).highest == 0
        session.rollback()
        assert _state(session) is None
    finally:
        session.close()


def test_rollback_and_the_next_transaction_do_not_keep_the_old_rank(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
            lock_content_idea(session, WORKSPACE_ID, PROJECT_A, IDEA_A)
            lock_workflow_definition(session, WORKSPACE_ID, DEFINITION_ID)
        assert _state(session).highest == 2
        session.rollback()
        assert _state(session) is None
        session.begin()
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
        assert _state(session).highest == 0
        assert tuple(_state(session).ids) == ("project",)
        session.rollback()
        assert _state(session) is None
    finally:
        session.close()


def test_exception_rolls_back_the_transaction_and_clears_state(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with pytest.raises(RuntimeError, match="failed write"):
            with workflow_write(session):
                lock_project(session, WORKSPACE_ID, PROJECT_A)
                raise RuntimeError("failed write")
        assert session.in_transaction() is False
        assert _state(session) is None
        session.begin()
        with workflow_write(session):
            lock_workflow_definition(session, WORKSPACE_ID, DEFINITION_ID)
        session.rollback()
        assert _state(session) is None
    finally:
        session.close()


def test_second_block_keeps_rank_and_rejects_the_other_project(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
        state = _state(session)
        with workflow_write(session):
            assert _state(session) is state
            lock_project(session, WORKSPACE_ID, PROJECT_A)
            with pytest.raises(WorkflowLockOrderError):
                lock_project(session, WORKSPACE_ID, PROJECT_B)
        assert session.in_transaction() is True
        assert _state(session) is state
        session.rollback()
        assert _state(session) is None
    finally:
        session.close()


def test_explicit_begin_autobegin_and_savepoint_follow_the_root_transaction(pg) -> None:
    session = _session(pg)
    try:
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
        assert session.in_transaction() is True
        session.commit()
        assert _state(session) is None

        session.begin()
        session.execute(text("select 1"))
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_B)
        session.commit()
        assert _state(session) is None

        session.begin()
        with pytest.raises(WorkflowTransactionError):
            with session.begin_nested():
                with workflow_write(session):
                    lock_project(session, WORKSPACE_ID, PROJECT_A)
        assert session.in_transaction() is True
        assert _state(session) is None
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
            try:
                with session.begin_nested():
                    session.execute(text("select 1"))
                    raise RuntimeError("savepoint")
            except RuntimeError:
                pass
            assert session.in_nested_transaction() is False
            assert _state(session).ids["project"] == PROJECT_A
            lock_project(session, WORKSPACE_ID, PROJECT_A)
        session.commit()
        assert _state(session) is None
    finally:
        session.close()


def test_legal_composition_and_parent_reentry(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
            lock_content_idea(session, WORKSPACE_ID, PROJECT_A, IDEA_A)
            lock_workflow_definition(session, WORKSPACE_ID, DEFINITION_ID)
            project, idea, instance = lock_instance_chain(session, WORKSPACE_ID, INSTANCE_LOW)
            assert (project.id, idea.id, instance.id) == (PROJECT_A, IDEA_A, INSTANCE_LOW)
            assert lock_project(session, WORKSPACE_ID, PROJECT_A).id == PROJECT_A
            assert lock_content_idea(session, WORKSPACE_ID, PROJECT_A, IDEA_A).id == IDEA_A
            runs = lock_step_runs(
                session,
                WORKSPACE_ID,
                INSTANCE_LOW,
                [RUN_HIGH, RUN_LOW, RUN_MID],
            )
            assert [run.id for run in runs] == [RUN_LOW, RUN_MID, RUN_HIGH]
            assert _state(session).highest == 4
        session.commit()
        assert _state(session) is None
    finally:
        session.close()


def test_definition_alone_cannot_lock_a_new_project_through_the_chain(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with pytest.raises(WorkflowLockOrderError):
            with workflow_write(session):
                lock_workflow_definition(session, WORKSPACE_ID, DEFINITION_ID)
                lock_instance_chain(session, WORKSPACE_ID, INSTANCE_LOW)
        assert session.in_transaction() is False
        assert _state(session) is None
    finally:
        session.close()


def test_higher_rank_rejects_a_different_lower_resource(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
            lock_content_idea(session, WORKSPACE_ID, PROJECT_A, IDEA_A)
            lock_workflow_definition(session, WORKSPACE_ID, DEFINITION_ID)
            with pytest.raises(WorkflowLockOrderError):
                lock_project(session, WORKSPACE_ID, PROJECT_B)
            with pytest.raises(WorkflowLockOrderError):
                lock_content_idea(session, WORKSPACE_ID, PROJECT_A, IDEA_B)
            assert _state(session).ids["project"] == PROJECT_A
            assert _state(session).ids["content_idea"] == IDEA_A
        session.rollback()
        assert _state(session) is None
    finally:
        session.close()


def test_instances_and_step_runs_keep_ascending_order(pg) -> None:
    session = _session(pg)
    try:
        session.begin()
        with workflow_write(session):
            lock_project(session, WORKSPACE_ID, PROJECT_A)
            lock_content_idea(session, WORKSPACE_ID, PROJECT_A, IDEA_A)
            first = lock_instance_chain(session, WORKSPACE_ID, INSTANCE_LOW)
            second = lock_instance_chain(session, WORKSPACE_ID, INSTANCE_HIGH)
            again = lock_instance_chain(session, WORKSPACE_ID, INSTANCE_LOW)
            assert first[2].id == INSTANCE_LOW
            assert second[2].id == INSTANCE_HIGH
            assert again[2].id == INSTANCE_LOW
            with pytest.raises(WorkflowLockOrderError):
                lock_instance_chain(session, WORKSPACE_ID, INSTANCE_MID)
            locked = lock_step_runs(session, WORKSPACE_ID, INSTANCE_LOW, [RUN_HIGH, RUN_LOW])
            assert [run.id for run in locked] == [RUN_LOW, RUN_HIGH]
            assert lock_step_runs(session, WORKSPACE_ID, INSTANCE_LOW, [RUN_HIGH])[0].id == RUN_HIGH
            with pytest.raises(WorkflowLockOrderError):
                lock_step_runs(session, WORKSPACE_ID, INSTANCE_LOW, [RUN_MID])
        session.rollback()
    finally:
        session.close()


def test_two_sessions_reject_opposite_locks_without_waiting(pg) -> None:
    barrier = threading.Barrier(2, timeout=5)
    results: list[BaseException | None] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def cross(first: UUID, second: UUID) -> None:
        session = _session(pg)
        started = time.monotonic()
        try:
            session.begin()
            with workflow_write(session):
                lock_project(session, WORKSPACE_ID, first)
                barrier.wait()
                lock_project(session, WORKSPACE_ID, second)
            with lock:
                results.append(None)
        except BaseException as exc:
            elapsed = time.monotonic() - started
            if elapsed >= 1:
                exc = RuntimeError(f"{type(exc).__name__} after {elapsed:.2f}s")
            with lock:
                errors.append(exc)
        finally:
            session.close()

    workers = [
        threading.Thread(target=cross, args=(PROJECT_A, PROJECT_B)),
        threading.Thread(target=cross, args=(PROJECT_B, PROJECT_A)),
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(8)
    assert [worker.is_alive() for worker in workers] == [False, False]
    assert results == []
    assert len(errors) == 2
    assert all(isinstance(error, WorkflowLockOrderError) for error in errors)


def test_two_sessions_reject_cross_block_opposite_locks_without_deadlock(pg) -> None:
    """Two transactions lock opposite projects across separate workflow_write blocks.

    The first review reproduced PostgreSQL 40P01 when leaving a block cleared
    the lock rank and the next block locked the other project. The barrier is
    after both blocks have exited, while both root transactions still hold
    their first row lock.
    """

    barrier = threading.Barrier(2, timeout=5)
    outcomes = [
        SimpleNamespace(
            first=PROJECT_A,
            second=PROJECT_B,
            pid=None,
            state_kept=False,
            error=None,
            elapsed=None,
            sqlstate=None,
            closed_clean=False,
        ),
        SimpleNamespace(
            first=PROJECT_B,
            second=PROJECT_A,
            pid=None,
            state_kept=False,
            error=None,
            elapsed=None,
            sqlstate=None,
            closed_clean=False,
        ),
    ]
    deadlocks_before = _database_scalar(
        pg.engine,
        "select deadlocks from pg_stat_database where datname = current_database()",
    )

    def cross(outcome) -> None:
        session = _session(pg)
        try:
            session.begin()
            with workflow_write(session):
                lock_project(session, WORKSPACE_ID, outcome.first)
            root = session.get_transaction()
            state = _state(session)
            outcome.pid = session.scalar(text("select pg_backend_pid()"))
            outcome.state_kept = bool(
                state is not None
                and root is not None
                and session.in_transaction()
                and state.transaction_id == id(root)
                and state.ids.get("project") == outcome.first
                and state.highest == 0
            )
            barrier.wait()
            started = time.monotonic()
            try:
                with workflow_write(session):
                    lock_project(session, WORKSPACE_ID, outcome.second)
            except BaseException as exc:
                outcome.error = exc
                outcome.elapsed = time.monotonic() - started
                outcome.sqlstate = _sqlstate(exc)
            else:
                outcome.error = AssertionError("reverse lock was accepted")
                outcome.elapsed = time.monotonic() - started
        except BaseException as exc:
            if outcome.error is None:
                outcome.error = exc
            try:
                barrier.abort()
            except threading.BrokenBarrierError:
                pass
        finally:
            try:
                if session.in_transaction():
                    session.rollback()
            finally:
                outcome.closed_clean = (
                    session.in_transaction() is False and _state(session) is None
                )
                session.close()

    workers = [threading.Thread(target=cross, args=(outcome,)) for outcome in outcomes]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(8)

    deadlocks_after = _database_scalar(
        pg.engine,
        "select deadlocks from pg_stat_database where datname = current_database()",
    )
    open_transactions = _database_scalar(
        pg.engine,
        """
        select count(*) from pg_stat_activity
        where datname = current_database()
          and pid <> pg_backend_pid()
          and xact_start is not null
        """,
    )
    assert [worker.is_alive() for worker in workers] == [False, False]
    assert [outcome.state_kept for outcome in outcomes] == [True, True]
    pids = [outcome.pid for outcome in outcomes]
    assert all(isinstance(pid, int) for pid in pids)
    assert pids[0] != pids[1]
    assert all(isinstance(outcome.error, WorkflowLockOrderError) for outcome in outcomes)
    assert all(outcome.sqlstate is None for outcome in outcomes)
    assert all(outcome.elapsed is not None and outcome.elapsed < 1 for outcome in outcomes)
    assert [outcome.closed_clean for outcome in outcomes] == [True, True]
    assert deadlocks_before == deadlocks_after
    assert open_transactions == 0


def test_second_session_waits_until_lock_timeout(pg) -> None:
    held = threading.Event()
    release = threading.Event()
    holder_error: list[BaseException] = []

    def hold() -> None:
        session = _session(pg)
        try:
            session.begin()
            with workflow_write(session):
                lock_project(session, WORKSPACE_ID, PROJECT_A)
                held.set()
                assert release.wait(8)
            session.rollback()
        except BaseException as exc:
            holder_error.append(exc)
            held.set()
        finally:
            session.close()

    worker = threading.Thread(target=hold)
    worker.start()
    assert held.wait(5)
    assert holder_error == []
    waiter = _session(pg)
    started = time.monotonic()
    try:
        waiter.begin()
        with pytest.raises(OperationalError) as rejected:
            with workflow_write(waiter):
                lock_project(waiter, WORKSPACE_ID, PROJECT_A)
        elapsed = time.monotonic() - started
        assert getattr(rejected.value.orig, "sqlstate", None) == "55P03"
        assert 1.5 <= elapsed < 4.5
        assert waiter.in_transaction() is False
        assert _state(waiter) is None
    finally:
        release.set()
        waiter.close()
        worker.join(8)
    assert holder_error == []
    assert worker.is_alive() is False
