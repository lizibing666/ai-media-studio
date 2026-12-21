"""Step execution service and API tests on an isolated PostgreSQL."""

import time
from pathlib import Path
from threading import Barrier, Event, Thread
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import ArtifactVersion, WorkflowInstance, WorkflowStepRun
from app.schemas.artifact_version import ArtifactVersionCreate
from app.schemas.workflow_step_run import StepRunClaim, StepRunFail, StepRunRetry, StepRunSucceed
from app.services.artifact_versions import ArtifactChecksumError
from app.services.content_ideas import archive_content_idea
from app.services.projects import archive_project
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowInstanceNotFoundError,
    WorkflowProjectArchivedError,
    lock_project,
    workflow_write,
)
from app.services.workflow_step_runs import (
    IsolationLevelUnsupportedError,
    SerializationConflictError,
    StepRunActiveConflictError,
    StepRunActiveError,
    StepRunAttemptConflictError,
    StepRunConflictError,
    StepRunLockTimeoutError,
    StepRunMessageError,
    StepRunNotClaimableError,
    StepRunNotFoundError,
    StepRunNotReadyError,
    StepRunTransitionError,
    UncertainCommitError,
    UnknownConstraintError,
    WorkflowInstanceClosedError,
    claim_step_run,
    fail_step_run,
    get_execution,
    retry_step_run,
    start_step_run,
    succeed_step_run,
)
import app.services.workflow_step_runs as step_runs
from tests.workflow_factory import (
    add_definition,
    add_idea,
    add_instance,
    add_project,
    add_workspace,
    run,
    step,
)


def _prepare(workflow_pg, *, titles=("写作", "修改")):
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="执行项目")
    idea = add_idea(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        project.id,
        title="执行选题",
    )
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        title="执行模板",
        steps=[step(index + 1, f"step-{index + 1}", title) for index, title in enumerate(titles)],
        publish=True,
    )
    detail = add_instance(workflow_pg.engine, workflow_pg.workspace_id, idea.id, definition.id)
    return project, idea, definition, detail.instance.id


def _instance(engine, instance_id) -> WorkflowInstance:
    with Session(engine) as session:
        row = session.get(WorkflowInstance, instance_id)
        assert row is not None
        session.expunge(row)
        return row


def _runs(engine, instance_id) -> list[WorkflowStepRun]:
    with Session(engine) as session:
        rows = list(
            session.scalars(
                select(WorkflowStepRun)
                .where(WorkflowStepRun.workflow_instance_id == instance_id)
                .order_by(WorkflowStepRun.attempt_number.asc(), WorkflowStepRun.id.asc())
            ).all()
        )
        for row in rows:
            session.expunge(row)
        return rows


def _active_count(engine, instance_id) -> int:
    with Session(engine) as session:
        total = session.scalar(
            select(func.count())
            .select_from(WorkflowStepRun)
            .where(
                WorkflowStepRun.workflow_instance_id == instance_id,
                WorkflowStepRun.status.in_(("pending", "running")),
            )
        )
        return int(total or 0)


def _artifact_count(engine, instance_id) -> int:
    with Session(engine) as session:
        total = session.scalar(
            select(func.count())
            .select_from(ArtifactVersion)
            .where(ArtifactVersion.workflow_instance_id == instance_id)
        )
        return int(total or 0)


def _claim(engine, workspace_id, instance_id, key="claim-1", step_id=None):
    return run(
        engine,
        lambda session: claim_step_run(
            session,
            workspace_id,
            instance_id,
            StepRunClaim(idempotency_key=key, workflow_step_id=step_id),
        ),
    )


def _start(engine, workspace_id, run_id):
    return run(engine, lambda session: start_step_run(session, workspace_id, run_id))


def _succeed(engine, workspace_id, run_id, body: str | None = None):
    artifact = None
    if body is not None:
        artifact = ArtifactVersionCreate(
            artifact_type="script",
            artifact_key="step-result",
            title="节点结果",
            content_format="plain_text",
            body=body,
        )
    return run(
        engine,
        lambda session: succeed_step_run(
            session,
            workspace_id,
            run_id,
            StepRunSucceed(artifact=artifact),
        ),
    )


def _fail(engine, workspace_id, run_id, message="素材缺失"):
    return run(
        engine,
        lambda session: fail_step_run(
            session,
            workspace_id,
            run_id,
            StepRunFail(error_code="manual_fail", error_message=message),
        ),
    )


def test_claim_starts_only_the_first_step_and_records_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg)
    execution = run(
        workflow_pg.engine,
        lambda session: get_execution(session, workflow_pg.workspace_id, instance_id),
    )
    assert execution.instance.status == "draft"
    assert [item.step.position for item in execution.steps] == [1, 2]
    assert execution.current_step_id == execution.steps[0].step.id
    assert execution.progress_completed == 0

    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "first-key")
    assert claimed.attempt_number == 1
    assert claimed.idempotency_key == "first-key"
    assert claimed.status == "pending"
    assert claimed.trigger == "manual"
    assert claimed.workflow_step_id == execution.steps[0].step.id
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    assert _active_count(workflow_pg.engine, instance_id) == 1

    replay = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "first-key")
    assert replay.id == claimed.id
    assert len(_runs(workflow_pg.engine, instance_id)) == 1


def test_later_step_is_rejected_until_predecessors_succeed(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg)
    view = run(
        workflow_pg.engine,
        lambda session: get_execution(session, workflow_pg.workspace_id, instance_id),
    )
    second_id = view.steps[1].step.id
    with pytest.raises(StepRunNotReadyError):
        _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "skip", second_id)
    assert _runs(workflow_pg.engine, instance_id) == []
    assert _instance(workflow_pg.engine, instance_id).status == "draft"

    first = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "hold")
    with pytest.raises(StepRunNotReadyError):
        _claim(
            workflow_pg.engine,
            workflow_pg.workspace_id,
            instance_id,
            "skip-while-active",
            second_id,
        )
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert _runs(workflow_pg.engine, instance_id)[0].id == first.id


def test_failed_predecessor_cannot_be_skipped(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg)
    view = run(
        workflow_pg.engine,
        lambda session: get_execution(session, workflow_pg.workspace_id, instance_id),
    )
    first = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "fail-first")
    _start(workflow_pg.engine, workflow_pg.workspace_id, first.id)
    failed = _fail(workflow_pg.engine, workflow_pg.workspace_id, first.id, "前序失败")
    assert failed.status == "failed"
    assert failed.error_code == "manual_fail"
    assert failed.error_message == "前序失败"
    assert failed.finished_at is not None
    assert _instance(workflow_pg.engine, instance_id).status == "failed"

    with pytest.raises(StepRunNotReadyError):
        _claim(
            workflow_pg.engine,
            workflow_pg.workspace_id,
            instance_id,
            "skip-failed",
            view.steps[1].step.id,
        )
    with pytest.raises(StepRunNotClaimableError):
        _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "claim-failed-again")
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    assert stored[0].status == "failed"


def test_duplicate_claim_keeps_one_active_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("只做一步",))
    _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "once")
    with pytest.raises(StepRunActiveError):
        _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "twice")
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert len(_runs(workflow_pg.engine, instance_id)) == 1


def test_two_sessions_cannot_claim_the_same_step(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("并发",))
    barrier = Barrier(2)
    outcomes: list[tuple[str, str]] = []

    def worker(key: str) -> None:
        def _action(session: Session):
            barrier.wait(timeout=5)
            return claim_step_run(
                session,
                workflow_pg.workspace_id,
                instance_id,
                StepRunClaim(idempotency_key=key),
            )

        try:
            claimed = run(workflow_pg.engine, _action)
            outcomes.append(("ok", str(claimed.id)))
        except (StepRunActiveError, StepRunConflictError) as exc:
            outcomes.append(("conflict", type(exc).__name__))

    threads = [Thread(target=worker, args=(f"race-{index}",)) for index in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert all(not thread.is_alive() for thread in threads)
    assert sorted(kind for kind, _value in outcomes) == ["conflict", "ok"]
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert len(_runs(workflow_pg.engine, instance_id)) == 1


def test_retry_allocates_the_next_attempt_and_rejects_the_old_key(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("重试",))
    first = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "attempt-key")
    _start(workflow_pg.engine, workflow_pg.workspace_id, first.id)
    _fail(workflow_pg.engine, workflow_pg.workspace_id, first.id)
    with pytest.raises(StepRunConflictError):
        run(
            workflow_pg.engine,
            lambda session: retry_step_run(
                session,
                workflow_pg.workspace_id,
                first.id,
                StepRunRetry(idempotency_key="attempt-key"),
            ),
        )
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    second = run(
        workflow_pg.engine,
        lambda session: retry_step_run(
            session,
            workflow_pg.workspace_id,
            first.id,
            StepRunRetry(idempotency_key="retry-key"),
        ),
    )
    assert second.created is True
    assert second.run.attempt_number == 2
    assert second.run.idempotency_key == "retry-key"
    assert second.run.trigger == "retry"
    assert second.run.status == "pending"
    assert second.run.id != first.id
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.attempt_number for row in stored] == [1, 2]
    assert stored[0].status == "failed"


def test_success_failure_and_instance_aggregation(workflow_pg) -> None:
    _project, _idea, definition, instance_id = _prepare(workflow_pg)
    view = run(
        workflow_pg.engine,
        lambda session: get_execution(session, workflow_pg.workspace_id, instance_id),
    )
    first = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "s1")
    running = _start(workflow_pg.engine, workflow_pg.workspace_id, first.id)
    assert running.status == "running"
    assert running.started_at is not None
    done = _succeed(workflow_pg.engine, workflow_pg.workspace_id, first.id, "第一稿")
    assert done.status == "succeeded"
    assert done.finished_at is not None
    assert done.duration_ms is not None
    assert done.duration_ms >= 0
    instance = _instance(workflow_pg.engine, instance_id)
    assert instance.status == "running"
    assert instance.finished_at is None

    with Session(workflow_pg.engine) as session:
        artifact = session.scalar(
            select(ArtifactVersion).where(ArtifactVersion.producing_step_run_id == done.id)
        )
        assert artifact is not None
        assert artifact.version == 1
        assert artifact.parent_version_id is None
        assert artifact.body == "第一稿"
        assert artifact.status == "draft"

    with pytest.raises(StepRunTransitionError):
        _succeed(workflow_pg.engine, workflow_pg.workspace_id, first.id, "不能再改")
    assert _artifact_count(workflow_pg.engine, instance_id) == 1

    second = _claim(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        instance_id,
        "s2",
        view.steps[1].step.id,
    )
    _start(workflow_pg.engine, workflow_pg.workspace_id, second.id)
    failed = _fail(workflow_pg.engine, workflow_pg.workspace_id, second.id, "第二步失败")
    assert failed.status == "failed"
    assert failed.error_message == "第二步失败"
    assert _instance(workflow_pg.engine, instance_id).status == "failed"

    retried = run(
        workflow_pg.engine,
        lambda session: retry_step_run(
            session,
            workflow_pg.workspace_id,
            failed.id,
            StepRunRetry(idempotency_key="s2-retry"),
        ),
    )
    assert retried.created is True
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    with pytest.raises(StepRunTransitionError):
        _fail(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "旧尝试不能覆盖")
    latest = [
        row
        for row in _runs(workflow_pg.engine, instance_id)
        if row.workflow_step_id == failed.workflow_step_id
    ]
    assert [row.attempt_number for row in latest] == [1, 2]
    assert latest[1].id == retried.run.id
    assert latest[1].status == "pending"
    assert latest[0].status == "failed"
    assert latest[0].error_message == "第二步失败"

    _start(workflow_pg.engine, workflow_pg.workspace_id, retried.run.id)
    with pytest.raises(StepRunTransitionError):
        _succeed(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "旧成功")
    finished = _succeed(workflow_pg.engine, workflow_pg.workspace_id, retried.run.id, "第二稿")
    assert finished.attempt_number == 2
    assert _instance(workflow_pg.engine, instance_id).status == "succeeded"
    execution = run(
        workflow_pg.engine,
        lambda session: get_execution(session, workflow_pg.workspace_id, instance_id),
    )
    assert execution.progress_completed == 2
    assert execution.progress_total == 2
    assert execution.current_step_id is None
    assert execution.definition.id == definition.id
    assert [item.latest_status for item in execution.steps] == ["succeeded", "succeeded"]
    assert [attempt.run.attempt_number for attempt in execution.steps[1].attempts] == [1, 2]
    assert execution.steps[1].attempts[0].run.status == "failed"
    assert execution.steps[1].attempts[1].result is not None
    assert execution.steps[1].attempts[1].result.body == "第二稿"
    with Session(workflow_pg.engine) as session:
        versions = list(
            session.scalars(
                select(ArtifactVersion)
                .where(ArtifactVersion.workflow_instance_id == instance_id)
                .order_by(ArtifactVersion.version.asc())
            ).all()
        )
    assert [row.version for row in versions] == [1, 2]
    assert versions[1].parent_version_id == versions[0].id
    with pytest.raises(WorkflowInstanceClosedError):
        _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "after-success")


def test_archived_project_and_idea_reject_execution_writes(workflow_pg) -> None:
    project, idea, _definition, instance_id = _prepare(workflow_pg, titles=("归档",))
    run(workflow_pg.engine, lambda session: archive_project(session, workflow_pg.workspace_id, project.id))
    with pytest.raises(WorkflowProjectArchivedError):
        _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "archived-project")
    assert _runs(workflow_pg.engine, instance_id) == []

    project, idea, _definition, instance_id = _prepare(workflow_pg, titles=("选题归档",))
    run(
        workflow_pg.engine,
        lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id),
    )
    with pytest.raises(WorkflowIdeaArchivedError):
        _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "archived-idea")
    project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("完成后归档",))
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "before-archive")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    run(workflow_pg.engine, lambda session: archive_project(session, workflow_pg.workspace_id, project.id))
    with pytest.raises(WorkflowProjectArchivedError):
        _succeed(workflow_pg.engine, workflow_pg.workspace_id, claimed.id, "不能写入")
    assert _runs(workflow_pg.engine, instance_id)[0].status == "running"


def test_workspace_isolation(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("隔离",))
    other = add_workspace(workflow_pg.engine)
    with pytest.raises(WorkflowInstanceNotFoundError):
        _claim(workflow_pg.engine, other.id, instance_id, "other-workspace")
    assert _runs(workflow_pg.engine, instance_id) == []
    other_project = add_project(workflow_pg.engine, other.id, title="外部项目")
    other_idea = add_idea(workflow_pg.engine, other.id, other_project.id, title="外部选题")
    other_definition = add_definition(
        workflow_pg.engine,
        other.id,
        steps=[step(1, "outside", "外部")],
        publish=True,
    )
    other_detail = add_instance(workflow_pg.engine, other.id, other_idea.id, other_definition.id)
    with pytest.raises(WorkflowInstanceNotFoundError):
        run(
            workflow_pg.engine,
            lambda session: get_execution(
                session,
                workflow_pg.workspace_id,
                other_detail.instance.id,
            ),
        )


def test_secret_failure_message_does_not_change_the_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("保密",))
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "secret")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    with pytest.raises(StepRunMessageError):
        _fail(workflow_pg.engine, workflow_pg.workspace_id, claimed.id, "api_key leaked")
    stored = _runs(workflow_pg.engine, instance_id)[0]
    assert stored.status == "running"
    assert stored.error_message is None


def test_checksum_failure_rolls_back_the_step_update(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("回滚",))
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "rollback")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    payload = StepRunSucceed(
        artifact=ArtifactVersionCreate(
            artifact_type="script",
            artifact_key="step-result",
            title="坏校验",
            content_format="plain_text",
            body="正文",
            content_sha256="0" * 64,
        )
    )
    with pytest.raises(ArtifactChecksumError):
        run(
            workflow_pg.engine,
            lambda session: succeed_step_run(
                session,
                workflow_pg.workspace_id,
                claimed.id,
                payload,
            ),
        )
    stored = _runs(workflow_pg.engine, instance_id)[0]
    assert stored.status == "running"
    assert stored.finished_at is None
    assert _artifact_count(workflow_pg.engine, instance_id) == 0
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    source = (Path(__file__).parents[1] / "app" / "services" / "workflow_step_runs.py").read_text(
        encoding="utf-8"
    )
    assert "ArtifactVersion(" not in source


def test_execution_api_uses_real_rows(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    project, idea, definition, instance_id = _prepare(workflow_pg)
    listed = workflow_client.get("/api/v1/workflow-instances")
    assert listed.status_code == 200, listed.text
    found = [item for item in listed.json()["items"] if item["id"] == str(instance_id)]
    assert found[0]["project_title"] == project.title
    assert found[0]["idea_title"] == idea.title
    assert found[0]["definition_version"] == definition.version
    assert found[0]["status"] == "draft"

    detail = workflow_client.get(f"/api/v1/workflow-instances/{instance_id}/execution")
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["current_step_id"] == body["steps"][0]["id"]
    assert body["steps"][0]["phase"] == "claim"
    assert body["steps"][1]["phase"] == "waiting"

    rejected = workflow_client.get(
        f"/api/v1/workflow-instances/{instance_id}/execution",
        params={"workspace_id": str(uuid4())},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "workspace_id_not_allowed"

    missing = workflow_client.get(f"/api/v1/workflow-instances/{uuid4()}/execution")
    assert missing.status_code == 404

    body_workspace = workflow_client.post(
        f"/api/v1/workflow-instances/{instance_id}/step-runs",
        json={"idempotency_key": "api-1", "workspace_id": str(uuid4())},
    )
    assert body_workspace.status_code == 422

    claimed = workflow_client.post(
        f"/api/v1/workflow-instances/{instance_id}/step-runs",
        json={"idempotency_key": "api-1", "workflow_step_id": body["steps"][0]["id"]},
    )
    assert claimed.status_code == 201, claimed.text
    run_id = claimed.json()["id"]
    assert claimed.json()["attempt_number"] == 1
    conflict = workflow_client.post(
        f"/api/v1/workflow-instances/{instance_id}/step-runs",
        json={"idempotency_key": "api-2", "workflow_step_id": body["steps"][0]["id"]},
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "workflow_step_run_conflict"
    skipped = workflow_client.post(
        f"/api/v1/workflow-instances/{instance_id}/step-runs",
        json={"idempotency_key": "api-3", "workflow_step_id": body["steps"][1]["id"]},
    )
    assert skipped.status_code == 422
    assert skipped.json()["detail"]["code"] == "workflow_step_not_ready"

    started = workflow_client.post(f"/api/v1/workflow-step-runs/{run_id}/start", json={})
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "running"
    failed = workflow_client.post(
        f"/api/v1/workflow-step-runs/{run_id}/fail",
        json={"error_code": "manual_fail", "error_message": "接口失败"},
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["error_message"] == "接口失败"
    again = workflow_client.post(
        f"/api/v1/workflow-step-runs/{run_id}/succeed",
        json={"artifact": None},
    )
    assert again.status_code == 422
    refreshed = workflow_client.get(f"/api/v1/workflow-instances/{instance_id}/execution")
    assert refreshed.json()["instance_status"] == "failed"
    assert refreshed.json()["steps"][0]["attempts"][0]["error_message"] == "接口失败"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def _failed_parent(workflow_pg, titles=("一步",)):
    project, idea, definition, instance_id = _prepare(workflow_pg, titles=titles)
    failed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "parent-key")
    _start(workflow_pg.engine, workflow_pg.workspace_id, failed.id)
    failed = _fail(workflow_pg.engine, workflow_pg.workspace_id, failed.id)
    return project, idea, definition, instance_id, failed


def _retry(engine, workspace_id, run_id, key):
    return run(
        engine,
        lambda session: retry_step_run(
            session,
            workspace_id,
            run_id,
            StepRunRetry(idempotency_key=key),
        ),
    )


def _set_instance(engine, instance_id, **values):
    def action(session):
        row = session.get(WorkflowInstance, instance_id)
        assert row is not None
        for name, value in values.items():
            setattr(row, name, value)

    run(engine, action)


def _race(engine, actions):
    barrier = Barrier(len(actions))
    outcomes: list[tuple[str, str, object]] = []

    def worker(name, action):
        def _action(session):
            barrier.wait(timeout=8)
            return action(session)

        try:
            outcomes.append((name, "ok", run(engine, _action)))
        except Exception as exc:
            outcomes.append((name, type(exc).__name__, None))

    threads = [Thread(target=worker, args=item) for item in actions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert all(not thread.is_alive() for thread in threads)
    return outcomes


def _serialization_error() -> OperationalError:
    return OperationalError(
        "COMMIT",
        {},
        psycopg.errors.SerializationFailure("could not serialize access"),
    )


def _uncertain_error() -> OperationalError:
    return OperationalError("COMMIT", {}, Exception("server closed the connection"))


def _install_flush_insert(session, statement: str, params: dict):
    fired = {"done": False}

    def collide(sess, _flush_context, _instances):
        if fired["done"]:
            return
        pending = [obj for obj in sess.new if isinstance(obj, WorkflowStepRun)]
        if not pending:
            return
        fired["done"] = True
        sess.execute(text(statement), params)

    event.listen(session, "before_flush", collide)
    return collide


_FAILED_INSERT = """
INSERT INTO workflow_step_runs (
    workspace_id, workflow_instance_id, workflow_definition_id, workflow_step_id,
    attempt_number, idempotency_key, status, trigger,
    started_at, finished_at, duration_ms
) VALUES (
    :workspace_id, :instance_id, :definition_id, :step_id,
    :attempt_number, :key, 'failed', 'retry',
    now(), now(), 0
)
"""

_PENDING_INSERT = """
INSERT INTO workflow_step_runs (
    workspace_id, workflow_instance_id, workflow_definition_id, workflow_step_id,
    attempt_number, idempotency_key, status, trigger
) VALUES (
    :workspace_id, :instance_id, :definition_id, :step_id,
    :attempt_number, :key, 'pending', 'retry'
)
"""


def _run_params(failed, *, attempt_number: int, key: str) -> dict:
    return {
        "workspace_id": failed.workspace_id,
        "instance_id": failed.workflow_instance_id,
        "definition_id": failed.workflow_definition_id,
        "step_id": failed.workflow_step_id,
        "attempt_number": attempt_number,
        "key": key,
    }


def test_isolated_postgres_is_read_committed(workflow_pg) -> None:
    assert "PostgreSQL 16.16" in workflow_pg.version
    with Session(workflow_pg.engine) as session:
        level = session.scalar(text("SHOW transaction_isolation"))
    assert level == "read committed"


def test_same_key_replays_without_a_second_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "replay-key")
    replayed = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "replay-key")
    assert created.created is True
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    assert replayed.run.attempt_number == 2
    assert len(_runs(workflow_pg.engine, instance_id)) == 2
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_same_key_two_sessions_create_one_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "left",
                lambda session: retry_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunRetry(idempotency_key="shared-key"),
                ),
            ),
            (
                "right",
                lambda session: retry_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunRetry(idempotency_key="shared-key"),
                ),
            ),
        ],
    )
    assert sorted(kind for _name, kind, _value in outcomes) == ["ok", "ok"]
    ids = {str(value.run.id) for _name, _kind, value in outcomes}
    assert len(ids) == 1
    created = sorted(value.created for _name, _kind, value in outcomes)
    assert created == [False, True]
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.attempt_number for row in stored] == [1, 2]
    assert stored[1].idempotency_key == "shared-key"
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_different_keys_do_not_replay_each_other(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "k2",
                lambda session: retry_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunRetry(idempotency_key="key-two"),
                ),
            ),
            (
                "k3",
                lambda session: retry_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunRetry(idempotency_key="key-three"),
                ),
            ),
        ],
    )
    kinds = sorted(kind for _name, kind, _value in outcomes)
    assert kinds == ["StepRunTransitionError", "ok"]
    winner = next(value for _name, kind, value in outcomes if kind == "ok")
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.attempt_number for row in stored] == [1, 2]
    assert stored[1].id == winner.run.id
    assert stored[1].idempotency_key in {"key-two", "key-three"}
    assert _active_count(workflow_pg.engine, instance_id) == 1


def test_failed_instance_retry_reopens_the_instance(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    assert _instance(workflow_pg.engine, instance_id).status == "failed"
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "reopen-key")
    assert created.created is True
    assert created.run.status == "pending"
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    assert _instance(workflow_pg.engine, instance_id).finished_at is None
    assert _active_count(workflow_pg.engine, instance_id) == 1


def test_running_instance_retry_keeps_the_instance_running(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    _set_instance(workflow_pg.engine, instance_id, status="running", finished_at=None)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "still-running")
    assert created.created is True
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    assert _active_count(workflow_pg.engine, instance_id) == 1


def test_succeeded_instance_replays_and_rejects_a_new_key(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "done-key")
    _start(workflow_pg.engine, workflow_pg.workspace_id, created.run.id)
    _succeed(workflow_pg.engine, workflow_pg.workspace_id, created.run.id, "完成")
    assert _instance(workflow_pg.engine, instance_id).status == "succeeded"
    replayed = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "done-key")
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    with pytest.raises(WorkflowInstanceClosedError):
        _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "after-success")
    assert len(_runs(workflow_pg.engine, instance_id)) == 2
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_cancelled_instance_replays_and_rejects_a_new_key(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "cancel-key")

    def cancel(session):
        row = session.get(WorkflowInstance, instance_id)
        assert row is not None and row.started_at is not None
        row.status = "cancelled"
        row.finished_at = row.started_at

    run(workflow_pg.engine, cancel)
    replayed = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "cancel-key")
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    with pytest.raises(WorkflowInstanceClosedError):
        _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "after-cancel")
    assert len(_runs(workflow_pg.engine, instance_id)) == 2
    assert _instance(workflow_pg.engine, instance_id).status == "cancelled"


def test_draft_instance_cannot_be_opened_by_retry(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    _set_instance(
        workflow_pg.engine,
        instance_id,
        status="draft",
        started_at=None,
        finished_at=None,
    )
    with pytest.raises(StepRunTransitionError):
        _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "draft-key")
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "draft"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_archived_project_replays_and_rejects_a_new_key(workflow_pg) -> None:
    project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "archive-key")
    run(
        workflow_pg.engine,
        lambda session: archive_project(session, workflow_pg.workspace_id, project.id),
    )
    replayed = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "archive-key")
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    with pytest.raises(WorkflowProjectArchivedError):
        _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "archive-new")
    assert len(_runs(workflow_pg.engine, instance_id)) == 2


def test_skip_key_is_not_a_direct_successor(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)

    def insert(session):
        session.execute(
            text(_FAILED_INSERT),
            _run_params(failed, attempt_number=failed.attempt_number + 2, key="skip-key"),
        )

    run(workflow_pg.engine, insert)
    with pytest.raises(StepRunConflictError):
        _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "skip-key")
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.attempt_number for row in stored] == [1, 3]
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_idempotency_unique_conflict_replays_from_a_new_transaction(workflow_pg, monkeypatch) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "same-key")

    def settle(session):
        session.execute(
            text(
                """
                UPDATE workflow_step_runs
                SET status = 'failed', started_at = now(), finished_at = now(), duration_ms = 0
                WHERE id = :run_id
                """
            ),
            {"run_id": created.run.id},
        )

    run(workflow_pg.engine, settle)
    calls = {"n": 0}
    real_find = step_runs._find_attempt_by_key
    real_latest = step_runs._latest_map

    def hidden(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] <= 2:
            return None
        return real_find(*args, **kwargs)

    def only_parent(runs):
        return real_latest([row for row in runs if row.id == failed.id])

    monkeypatch.setattr(step_runs, "_find_attempt_by_key", hidden)
    monkeypatch.setattr(step_runs, "_latest_map", only_parent)

    def action(session):
        fired = {"done": False}

        def collide(sess, _flush_context, _instances):
            if fired["done"]:
                return
            pending = [obj for obj in sess.new if isinstance(obj, WorkflowStepRun)]
            if not pending:
                return
            fired["done"] = True
            pending[0].attempt_number = failed.attempt_number + 9

        event.listen(session, "before_flush", collide)
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="same-key"),
            )
        finally:
            if event.contains(session, "before_flush", collide):
                event.remove(session, "before_flush", collide)

    replayed = run(workflow_pg.engine, action)
    assert calls["n"] >= 3
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.attempt_number for row in stored] == [1, 2]
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_parent_key_constraint_is_not_an_idempotent_success(workflow_pg, monkeypatch) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    calls = {"n": 0}
    real = step_runs._find_attempt_by_key

    def hidden(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] <= 2:
            return None
        return real(*args, **kwargs)

    monkeypatch.setattr(step_runs, "_find_attempt_by_key", hidden)
    with pytest.raises(StepRunConflictError):
        _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "parent-key")
    assert calls["n"] >= 3
    assert len(_runs(workflow_pg.engine, instance_id)) == 1


def test_attempt_unique_conflict_is_not_replayed(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)

    def action(session):
        collide = _install_flush_insert(
            session,
            _FAILED_INSERT,
            _run_params(failed, attempt_number=failed.attempt_number + 1, key="attempt-other"),
        )
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="attempt-new"),
            )
        finally:
            if event.contains(session, "before_flush", collide):
                event.remove(session, "before_flush", collide)

    with pytest.raises(StepRunAttemptConflictError):
        run(workflow_pg.engine, action)
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "failed"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_active_unique_conflict_is_not_replayed(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)

    def action(session):
        collide = _install_flush_insert(
            session,
            _PENDING_INSERT,
            _run_params(failed, attempt_number=failed.attempt_number + 2, key="active-other"),
        )
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="active-new"),
            )
        finally:
            if event.contains(session, "before_flush", collide):
                event.remove(session, "before_flush", collide)

    with pytest.raises(StepRunActiveConflictError):
        run(workflow_pg.engine, action)
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_missing_constraint_name_is_not_replayed(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)

    class _Nameless(Exception):
        sqlstate = "23505"
        diag = None

    def action(session):
        original = session.flush

        def flush(*args, **kwargs):
            pending = [obj for obj in session.new if isinstance(obj, WorkflowStepRun)]
            original(*args, **kwargs)
            if pending:
                raise IntegrityError("INSERT", {}, _Nameless())

        session.flush = flush
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="nameless-key"),
            )
        finally:
            session.flush = original

    with pytest.raises(UnknownConstraintError):
        run(workflow_pg.engine, action)
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_serialization_failure_retries_once(workflow_pg) -> None:
    assert getattr(_serialization_error().orig, "sqlstate", None) == "40001"
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    calls = {"n": 0}

    def action(session):
        real = session.commit

        def commit():
            calls["n"] += 1
            if calls["n"] == 1:
                raise _serialization_error()
            return real()

        session.commit = commit
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="serialize-once"),
            )
        finally:
            session.commit = real

    created = run(workflow_pg.engine, action)
    assert calls["n"] == 3
    assert created.created is True
    assert len(_runs(workflow_pg.engine, instance_id)) == 2
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_second_serialization_failure_is_a_conflict(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    calls = {"n": 0}

    def action(session):
        real = session.commit

        def commit():
            calls["n"] += 1
            raise _serialization_error()

        session.commit = commit
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="serialize-twice"),
            )
        finally:
            session.commit = real

    with pytest.raises(SerializationConflictError):
        run(workflow_pg.engine, action)
    assert calls["n"] == 2
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _active_count(workflow_pg.engine, instance_id) == 0
    assert _instance(workflow_pg.engine, instance_id).status == "failed"


def test_uncertain_commit_does_not_replay(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    calls = {"n": 0}

    def action(session):
        real = session.commit

        def commit():
            calls["n"] += 1
            raise _uncertain_error()

        session.commit = commit
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="uncertain-key"),
            )
        finally:
            session.commit = real

    with pytest.raises(UncertainCommitError):
        run(workflow_pg.engine, action)
    assert calls["n"] == 1
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "failed"


def test_rollback_failure_does_not_replay(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    calls = {"n": 0}

    def action(session):
        real_commit = session.commit
        real_rollback = session.rollback

        def commit():
            calls["n"] += 1
            raise _serialization_error()

        def rollback():
            raise OperationalError("ROLLBACK", {}, Exception("rollback failed"))

        session.commit = commit
        session.rollback = rollback
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="rollback-failed"),
            )
        finally:
            session.commit = real_commit
            session.rollback = real_rollback

    with pytest.raises(UncertainCommitError):
        run(workflow_pg.engine, action)
    assert calls["n"] == 1
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "failed"


def test_unsupported_isolation_writes_nothing(workflow_pg, monkeypatch) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    monkeypatch.setattr(step_runs, "_read_isolation", lambda _session: "serializable")
    with pytest.raises(IsolationLevelUnsupportedError):
        _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "wrong-isolation")
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "failed"


def test_instance_reopen_failure_leaves_no_orphan_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)

    def action(session):
        fired = {"done": False}

        def collide(sess, _flush_context, _instances):
            if fired["done"]:
                return
            pending = [obj for obj in sess.new if isinstance(obj, WorkflowStepRun)]
            if not pending:
                return
            fired["done"] = True
            sess.execute(
                text(
                    """
                    UPDATE workflow_instances
                    SET status = 'running', finished_at = NULL
                    WHERE id = :instance_id
                    """
                ),
                {"instance_id": instance_id},
            )

        event.listen(session, "before_flush", collide)
        try:
            return retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="orphan-key"),
            )
        finally:
            if event.contains(session, "before_flush", collide):
                event.remove(session, "before_flush", collide)

    with pytest.raises(StepRunTransitionError):
        run(workflow_pg.engine, action)
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "failed"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_late_old_success_does_not_overwrite_the_new_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "late-success")
    _start(workflow_pg.engine, workflow_pg.workspace_id, created.run.id)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "old",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="旧成功",
                            content_format="plain_text",
                            body="旧成功",
                        )
                    ),
                ),
            ),
            (
                "new",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    created.run.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="新成功",
                            content_format="plain_text",
                            body="新成功",
                        )
                    ),
                ),
            ),
        ],
    )
    kinds = {name: kind for name, kind, _value in outcomes}
    assert kinds["new"] == "ok"
    assert kinds["old"] in {"StepRunTransitionError", "WorkflowInstanceClosedError"}
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["failed", "succeeded"]
    assert stored[0].error_message == "素材缺失"
    assert _artifact_count(workflow_pg.engine, instance_id) == 1
    with Session(workflow_pg.engine) as session:
        artifact = session.scalar(
            select(ArtifactVersion).where(ArtifactVersion.workflow_instance_id == instance_id)
        )
        assert artifact is not None
        assert artifact.producing_step_run_id == created.run.id
        assert artifact.body == "新成功"
    assert _instance(workflow_pg.engine, instance_id).status == "succeeded"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_late_old_failure_does_not_overwrite_the_new_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "late-failure")
    _start(workflow_pg.engine, workflow_pg.workspace_id, created.run.id)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "old",
                lambda session: fail_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunFail(error_code="manual_fail", error_message="迟到失败"),
                ),
            ),
            (
                "new",
                lambda session: fail_step_run(
                    session,
                    workflow_pg.workspace_id,
                    created.run.id,
                    StepRunFail(error_code="manual_fail", error_message="新失败"),
                ),
            ),
        ],
    )
    assert {name: kind for name, kind, _value in outcomes} == {
        "old": "StepRunTransitionError",
        "new": "ok",
    }
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["failed", "failed"]
    assert stored[0].error_message == "素材缺失"
    assert stored[1].error_message == "新失败"
    assert _artifact_count(workflow_pg.engine, instance_id) == 0
    assert _instance(workflow_pg.engine, instance_id).status == "failed"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_late_old_success_does_not_replace_a_new_failure(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "old-success-new-fail")
    _start(workflow_pg.engine, workflow_pg.workspace_id, created.run.id)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "old",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="旧成功",
                            content_format="plain_text",
                            body="旧成功",
                        )
                    ),
                ),
            ),
            (
                "new",
                lambda session: fail_step_run(
                    session,
                    workflow_pg.workspace_id,
                    created.run.id,
                    StepRunFail(error_code="manual_fail", error_message="新失败"),
                ),
            ),
        ],
    )
    kinds = {name: kind for name, kind, _value in outcomes}
    assert kinds["old"] == "StepRunTransitionError"
    assert kinds["new"] == "ok"
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["failed", "failed"]
    assert stored[0].error_message == "素材缺失"
    assert stored[1].error_message == "新失败"
    assert _artifact_count(workflow_pg.engine, instance_id) == 0
    assert _instance(workflow_pg.engine, instance_id).status == "failed"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_late_old_failure_does_not_replace_a_new_success(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "old-fail-new-success")
    _start(workflow_pg.engine, workflow_pg.workspace_id, created.run.id)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "old",
                lambda session: fail_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunFail(error_code="manual_fail", error_message="迟到失败"),
                ),
            ),
            (
                "new",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    created.run.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="新成功",
                            content_format="plain_text",
                            body="新成功",
                        )
                    ),
                ),
            ),
        ],
    )
    kinds = {name: kind for name, kind, _value in outcomes}
    assert kinds["new"] == "ok"
    assert kinds["old"] in {"StepRunTransitionError", "WorkflowInstanceClosedError"}
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["failed", "succeeded"]
    assert stored[0].error_message == "素材缺失"
    with Session(workflow_pg.engine) as session:
        artifact = session.scalar(
            select(ArtifactVersion).where(ArtifactVersion.workflow_instance_id == instance_id)
        )
        assert artifact is not None
        assert artifact.producing_step_run_id == created.run.id
        assert artifact.body == "新成功"
    assert _instance(workflow_pg.engine, instance_id).status == "succeeded"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_running_parent_and_retry_stay_consistent(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("并发收尾",))
    running = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "still-going")
    _start(workflow_pg.engine, workflow_pg.workspace_id, running.id)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "finish",
                lambda session: fail_step_run(
                    session,
                    workflow_pg.workspace_id,
                    running.id,
                    StepRunFail(error_code="manual_fail", error_message="先失败"),
                ),
            ),
            (
                "retry",
                lambda session: retry_step_run(
                    session,
                    workflow_pg.workspace_id,
                    running.id,
                    StepRunRetry(idempotency_key="after-running"),
                ),
            ),
        ],
    )
    kinds = {name: kind for name, kind, _value in outcomes}
    assert kinds["finish"] == "ok"
    stored = _runs(workflow_pg.engine, instance_id)
    if kinds["retry"] == "ok":
        assert [row.status for row in stored] == ["failed", "pending"]
        assert stored[1].idempotency_key == "after-running"
        assert _instance(workflow_pg.engine, instance_id).status == "running"
        assert _active_count(workflow_pg.engine, instance_id) == 1
    else:
        assert kinds["retry"] == "StepRunTransitionError"
        assert [row.status for row in stored] == ["failed"]
        assert _instance(workflow_pg.engine, instance_id).status == "failed"
        assert _active_count(workflow_pg.engine, instance_id) == 0


def test_succeeding_parent_rejects_a_concurrent_retry(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("并发成功",))
    running = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "will-succeed")
    _start(workflow_pg.engine, workflow_pg.workspace_id, running.id)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "finish",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    running.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="完成",
                            content_format="plain_text",
                            body="完成",
                        )
                    ),
                ),
            ),
            (
                "retry",
                lambda session: retry_step_run(
                    session,
                    workflow_pg.workspace_id,
                    running.id,
                    StepRunRetry(idempotency_key="too-late"),
                ),
            ),
        ],
    )
    kinds = {name: kind for name, kind, _value in outcomes}
    assert kinds["finish"] == "ok"
    assert kinds["retry"] in {"StepRunTransitionError", "WorkflowInstanceClosedError"}
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    assert stored[0].status == "succeeded"
    assert _artifact_count(workflow_pg.engine, instance_id) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "succeeded"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_retry_lock_timeout_does_not_compensate(workflow_pg) -> None:
    project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    held = Event()
    release = Event()
    holder_error: list[BaseException] = []

    def hold() -> None:
        session = Session(workflow_pg.engine)
        try:
            session.begin()
            with workflow_write(session):
                lock_project(session, workflow_pg.workspace_id, project.id)
                held.set()
                assert release.wait(8)
            session.rollback()
        except BaseException as exc:
            holder_error.append(exc)
            held.set()
        finally:
            session.close()

    worker = Thread(target=hold)
    worker.start()
    assert held.wait(5)
    assert holder_error == []
    started = time.monotonic()
    try:
        with pytest.raises(StepRunLockTimeoutError):
            _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "while-locked")
        elapsed = time.monotonic() - started
    finally:
        release.set()
        worker.join(8)
    assert holder_error == []
    assert not worker.is_alive()
    assert 1.5 <= elapsed < 5
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_retry_from_another_workspace_is_not_found(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    other = add_workspace(workflow_pg.engine)
    with pytest.raises(StepRunNotFoundError):
        _retry(workflow_pg.engine, other.id, failed.id, "outside")
    assert len(_runs(workflow_pg.engine, instance_id)) == 1


def test_retry_route_distinguishes_create_replay_and_conflict(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = workflow_client.post(
        f"/api/v1/workflow-step-runs/{failed.id}/retry",
        json={"idempotency_key": "route-retry"},
    )
    assert created.status_code == 201, created.text
    replayed = workflow_client.post(
        f"/api/v1/workflow-step-runs/{failed.id}/retry",
        json={"idempotency_key": "route-retry"},
    )
    assert replayed.status_code == 200, replayed.text
    assert replayed.json()["id"] == created.json()["id"]
    parent_key = workflow_client.post(
        f"/api/v1/workflow-step-runs/{failed.id}/retry",
        json={"idempotency_key": "parent-key"},
    )
    assert parent_key.status_code == 409
    assert parent_key.json()["detail"]["code"] == "workflow_step_run_conflict"
    assert len(_runs(workflow_pg.engine, instance_id)) == 2
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_retry_error_codes_stay_distinct() -> None:
    from app.api.v1.workflow_step_runs import _map_write

    attempt = _map_write(StepRunAttemptConflictError())
    active = _map_write(StepRunActiveConflictError())
    missing = _map_write(UnknownConstraintError())
    serialization = _map_write(SerializationConflictError())
    uncertain = _map_write(UncertainCommitError())
    isolation = _map_write(IsolationLevelUnsupportedError())
    assert attempt.status_code == 409
    assert attempt.detail["code"] == "workflow_step_run_attempt_conflict"
    assert active.status_code == 409
    assert active.detail["code"] == "workflow_step_run_active_conflict"
    assert missing.status_code == 500
    assert missing.detail["code"] == "database_constraint"
    assert serialization.status_code == 409
    assert serialization.detail["code"] == "serialization_failure"
    assert uncertain.status_code == 500
    assert uncertain.detail["code"] == "uncertain_commit"
    assert isolation.status_code == 500
    assert isolation.detail["code"] == "isolation_level_unsupported"


def _call(engine, action):
    session = Session(engine)
    try:
        result = action(session)
        assert session.in_transaction() is False
        return result
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def test_retry_return_leaves_no_open_transaction(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    created = _call(
        workflow_pg.engine,
        lambda session: retry_step_run(
            session,
            workflow_pg.workspace_id,
            failed.id,
            StepRunRetry(idempotency_key="txn-key"),
        ),
    )
    assert created.created is True
    assert created.run.attempt_number == 2
    replayed = _call(
        workflow_pg.engine,
        lambda session: retry_step_run(
            session,
            workflow_pg.workspace_id,
            failed.id,
            StepRunRetry(idempotency_key="txn-key"),
        ),
    )
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    assert len(_runs(workflow_pg.engine, instance_id)) == 2

    session = Session(workflow_pg.engine)
    try:
        with pytest.raises(StepRunConflictError):
            retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="parent-key"),
            )
        session.rollback()
    finally:
        session.close()
    assert len(_runs(workflow_pg.engine, instance_id)) == 2

    _start(workflow_pg.engine, workflow_pg.workspace_id, created.run.id)
    _succeed(workflow_pg.engine, workflow_pg.workspace_id, created.run.id, "完成")
    session = Session(workflow_pg.engine)
    try:
        with pytest.raises(WorkflowInstanceClosedError):
            retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="after-close"),
            )
        session.rollback()
    finally:
        session.close()
    assert len(_runs(workflow_pg.engine, instance_id)) == 2


def test_retry_lock_timeout_and_rollback_leave_no_open_transaction(workflow_pg) -> None:
    project, _idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
    held = Event()
    release = Event()

    def hold() -> None:
        session = Session(workflow_pg.engine)
        try:
            session.begin()
            with workflow_write(session):
                lock_project(session, workflow_pg.workspace_id, project.id)
                held.set()
                assert release.wait(8)
            session.rollback()
        finally:
            session.close()

    worker = Thread(target=hold)
    worker.start()
    assert held.wait(5)
    session = Session(workflow_pg.engine)
    try:
        with pytest.raises(StepRunLockTimeoutError):
            retry_step_run(
                session,
                workflow_pg.workspace_id,
                failed.id,
                StepRunRetry(idempotency_key="txn-lock"),
            )
        assert session.in_transaction() is False
    finally:
        release.set()
        worker.join(8)
        session.close()
    assert len(_runs(workflow_pg.engine, instance_id)) == 1

    def action(session):
        fired = {"done": False}

        def collide(sess, _flush_context, _instances):
            if fired["done"]:
                return
            pending = [obj for obj in sess.new if isinstance(obj, WorkflowStepRun)]
            if not pending:
                return
            fired["done"] = True
            sess.execute(
                text(
                    """
                    UPDATE workflow_instances
                    SET status = 'running', finished_at = NULL
                    WHERE id = :instance_id
                    """
                ),
                {"instance_id": instance_id},
            )

        event.listen(session, "before_flush", collide)
        try:
            with pytest.raises(StepRunTransitionError):
                retry_step_run(
                    session,
                    workflow_pg.workspace_id,
                    failed.id,
                    StepRunRetry(idempotency_key="txn-rollback"),
                )
            assert session.in_transaction() is False
        finally:
            if event.contains(session, "before_flush", collide):
                event.remove(session, "before_flush", collide)

    session = Session(workflow_pg.engine)
    try:
        action(session)
    finally:
        session.close()
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "failed"


def test_claim_lock_timeout_rolls_back(workflow_pg) -> None:
    project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("领取超时",))
    held = Event()
    release = Event()
    holder_error: list[BaseException] = []

    def hold() -> None:
        session = Session(workflow_pg.engine)
        try:
            session.begin()
            with workflow_write(session):
                lock_project(session, workflow_pg.workspace_id, project.id)
                held.set()
                assert release.wait(8)
            session.rollback()
        except BaseException as exc:
            holder_error.append(exc)
            held.set()
        finally:
            session.close()

    worker = Thread(target=hold)
    worker.start()
    assert held.wait(5)
    assert holder_error == []
    started = time.monotonic()
    try:
        with pytest.raises(StepRunLockTimeoutError):
            _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "claim-locked")
        elapsed = time.monotonic() - started
    finally:
        release.set()
        worker.join(8)
    assert holder_error == []
    assert not worker.is_alive()
    assert 1.5 <= elapsed < 5
    assert _runs(workflow_pg.engine, instance_id) == []
    assert _instance(workflow_pg.engine, instance_id).status == "draft"


def test_same_key_two_sessions_claim_one_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("同键领取",))
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "left",
                lambda session: claim_step_run(
                    session,
                    workflow_pg.workspace_id,
                    instance_id,
                    StepRunClaim(idempotency_key="same-claim"),
                ),
            ),
            (
                "right",
                lambda session: claim_step_run(
                    session,
                    workflow_pg.workspace_id,
                    instance_id,
                    StepRunClaim(idempotency_key="same-claim"),
                ),
            ),
        ],
    )
    kinds = sorted(kind for _name, kind, _value in outcomes)
    assert kinds[0] in {"ok", "StepRunConflictError"}
    assert "ok" in kinds
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    assert stored[0].idempotency_key == "same-claim"
    winners = [value for _name, kind, value in outcomes if kind == "ok"]
    assert {row.id for row in winners} == {stored[0].id}
    assert _active_count(workflow_pg.engine, instance_id) == 1


def test_aggregate_failure_after_artifact_insert_rolls_back(workflow_pg, monkeypatch) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("汇总失败",))
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "agg")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)

    def boom(*_args, **_kwargs):
        raise RuntimeError("aggregate failed")

    monkeypatch.setattr(step_runs, "_aggregate", boom)
    with pytest.raises(RuntimeError, match="aggregate failed"):
        _succeed(workflow_pg.engine, workflow_pg.workspace_id, claimed.id, "不应留下")
    stored = _runs(workflow_pg.engine, instance_id)
    assert stored[0].status == "running"
    assert stored[0].finished_at is None
    assert _artifact_count(workflow_pg.engine, instance_id) == 0
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_claim_instance_update_failure_leaves_no_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("领取回滚",))

    def action(session):
        fired = {"done": False}

        def collide(sess, _flush_context, _instances):
            if fired["done"]:
                return
            pending = [obj for obj in sess.new if isinstance(obj, WorkflowStepRun)]
            if not pending:
                return
            fired["done"] = True
            sess.execute(
                text(
                    """
                    UPDATE workflow_instances
                    SET status = 'running', started_at = now()
                    WHERE id = :instance_id
                    """
                ),
                {"instance_id": instance_id},
            )

        event.listen(session, "before_flush", collide)
        try:
            return claim_step_run(
                session,
                workflow_pg.workspace_id,
                instance_id,
                StepRunClaim(idempotency_key="claim-orphan"),
            )
        finally:
            if event.contains(session, "before_flush", collide):
                event.remove(session, "before_flush", collide)

    with pytest.raises(WorkflowInstanceClosedError):
        run(workflow_pg.engine, action)
    assert _runs(workflow_pg.engine, instance_id) == []
    assert _instance(workflow_pg.engine, instance_id).status == "draft"
    assert _instance(workflow_pg.engine, instance_id).started_at is None


def test_archived_and_foreign_writes_do_not_change_rows(workflow_pg) -> None:
    for archive in ("project", "idea"):
        project, idea, _definition, instance_id = _prepare(workflow_pg, titles=("归档矩阵",))
        claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, f"{archive}-claim")
        if archive == "project":
            run(
                workflow_pg.engine,
                lambda session, project_id=project.id: archive_project(
                    session, workflow_pg.workspace_id, project_id
                ),
            )
            expected = WorkflowProjectArchivedError
        else:
            run(
                workflow_pg.engine,
                lambda session, idea_id=idea.id: archive_content_idea(
                    session, workflow_pg.workspace_id, idea_id
                ),
            )
            expected = WorkflowIdeaArchivedError
        with pytest.raises(expected):
            _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
        assert _runs(workflow_pg.engine, instance_id)[0].status == "pending"
        _set_pending_running = claimed.id
        run(
            workflow_pg.engine,
            lambda session, run_id=_set_pending_running: session.execute(
                text(
                    """
                    UPDATE workflow_step_runs
                    SET status = 'running', started_at = now()
                    WHERE id = :run_id
                    """
                ),
                {"run_id": run_id},
            ),
        )
        with pytest.raises(expected):
            _succeed(workflow_pg.engine, workflow_pg.workspace_id, claimed.id, "归档后成功")
        with pytest.raises(expected):
            _fail(workflow_pg.engine, workflow_pg.workspace_id, claimed.id, "归档后失败")
        assert _runs(workflow_pg.engine, instance_id)[0].status == "running"
        assert _artifact_count(workflow_pg.engine, instance_id) == 0

        project, idea, _definition, instance_id, failed = _failed_parent(workflow_pg)
        if archive == "project":
            run(
                workflow_pg.engine,
                lambda session, project_id=project.id: archive_project(
                    session, workflow_pg.workspace_id, project_id
                ),
            )
        else:
            run(
                workflow_pg.engine,
                lambda session, idea_id=idea.id: archive_content_idea(
                    session, workflow_pg.workspace_id, idea_id
                ),
            )
        with pytest.raises(expected):
            _retry(workflow_pg.engine, workflow_pg.workspace_id, failed.id, f"{archive}-retry")
        assert len(_runs(workflow_pg.engine, instance_id)) == 1
        assert _runs(workflow_pg.engine, instance_id)[0].status == "failed"

    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("跨区",))
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "foreign")
    other = add_workspace(workflow_pg.engine)
    with pytest.raises(StepRunNotFoundError):
        _start(workflow_pg.engine, other.id, claimed.id)
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    with pytest.raises(StepRunNotFoundError):
        _succeed(workflow_pg.engine, other.id, claimed.id, "外区")
    with pytest.raises(StepRunNotFoundError):
        _fail(workflow_pg.engine, other.id, claimed.id, "外区")
    assert _runs(workflow_pg.engine, instance_id)[0].status == "running"
    _fail(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    with pytest.raises(StepRunNotFoundError):
        _retry(workflow_pg.engine, other.id, claimed.id, "foreign-retry")
    assert len(_runs(workflow_pg.engine, instance_id)) == 1


def test_two_instances_on_one_idea_keep_a_version_chain(workflow_pg) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="双实例")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="双实例选题")
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        title="双实例模板",
        steps=[step(1, "only", "一步")],
        publish=True,
    )
    first = add_instance(workflow_pg.engine, workflow_pg.workspace_id, idea.id, definition.id)
    second = add_instance(workflow_pg.engine, workflow_pg.workspace_id, idea.id, definition.id)
    run_a = _claim(workflow_pg.engine, workflow_pg.workspace_id, first.instance.id, "inst-a")
    run_b = _claim(workflow_pg.engine, workflow_pg.workspace_id, second.instance.id, "inst-b")
    _start(workflow_pg.engine, workflow_pg.workspace_id, run_a.id)
    _start(workflow_pg.engine, workflow_pg.workspace_id, run_b.id)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "a",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    run_a.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="甲",
                            content_format="plain_text",
                            body="甲",
                        )
                    ),
                ),
            ),
            (
                "b",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    run_b.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="乙",
                            content_format="plain_text",
                            body="乙",
                        )
                    ),
                ),
            ),
        ],
    )
    assert sorted(kind for _name, kind, _value in outcomes) == ["ok", "ok"]
    with Session(workflow_pg.engine) as session:
        versions = list(
            session.scalars(
                select(ArtifactVersion)
                .where(ArtifactVersion.content_idea_id == idea.id)
                .order_by(ArtifactVersion.version.asc())
            ).all()
        )
    assert [row.version for row in versions] == [1, 2]
    assert versions[0].parent_version_id is None
    assert versions[1].parent_version_id == versions[0].id
    assert {versions[0].body, versions[1].body} == {"甲", "乙"}
    assert _instance(workflow_pg.engine, first.instance.id).status == "succeeded"
    assert _instance(workflow_pg.engine, second.instance.id).status == "succeeded"


def test_conflict_messages_are_distinct(
    workflow_client: TestClient,
    workflow_pg,
    monkeypatch,
) -> None:
    from app.api.v1.workflow_step_runs import _map_write
    from app.services.artifact_versions import ArtifactVersionConflictError

    active = _map_write(StepRunActiveError())
    key = _map_write(StepRunConflictError())
    artifact = _map_write(ArtifactVersionConflictError())
    assert active.detail["message"] != key.detail["message"]
    assert artifact.detail["code"] == "artifact_version_conflict"
    assert artifact.detail["message"] != active.detail["message"]

    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("冲突文案",))
    claimed = workflow_client.post(
        f"/api/v1/workflow-instances/{instance_id}/step-runs",
        json={"idempotency_key": "msg-1"},
    )
    assert claimed.status_code == 201
    busy = workflow_client.post(
        f"/api/v1/workflow-instances/{instance_id}/step-runs",
        json={"idempotency_key": "msg-2"},
    )
    assert busy.status_code == 409
    assert busy.json()["detail"]["code"] == "workflow_step_run_conflict"
    assert busy.json()["detail"]["message"] == "This step already has an active attempt."

    _project, _idea, _definition, _instance_id, failed = _failed_parent(workflow_pg)
    old = workflow_client.post(
        f"/api/v1/workflow-step-runs/{failed.id}/retry",
        json={"idempotency_key": "parent-key"},
    )
    assert old.status_code == 409
    assert old.json()["detail"]["code"] == "workflow_step_run_conflict"
    assert old.json()["detail"]["message"] != busy.json()["detail"]["message"]

    _project, _idea, _definition, fresh_id = _prepare(workflow_pg, titles=("成果冲突",))
    fresh = _claim(workflow_pg.engine, workflow_pg.workspace_id, fresh_id, "artifact-run")
    _start(workflow_pg.engine, workflow_pg.workspace_id, fresh.id)

    def conflict(*_args, **_kwargs):
        raise ArtifactVersionConflictError

    monkeypatch.setattr(step_runs, "create_artifact_version", conflict)
    rejected = workflow_client.post(
        f"/api/v1/workflow-step-runs/{fresh.id}/succeed",
        json={
            "artifact": {
                "artifact_type": "script",
                "artifact_key": "step-result",
                "title": "冲突",
                "content_format": "plain_text",
                "body": "冲突",
            }
        },
    )
    assert rejected.status_code == 409
    assert rejected.json()["detail"]["code"] == "artifact_version_conflict"
    assert _runs(workflow_pg.engine, fresh_id)[0].status == "running"
    assert _artifact_count(workflow_pg.engine, fresh_id) == 0
