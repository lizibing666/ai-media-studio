"""Step execution service and API tests on an isolated PostgreSQL."""

import inspect
import threading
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
from app.schemas.workflow_step_run import (
    StepRunClaim,
    StepRunFail,
    StepRunRecover,
    StepRunRetry,
    StepRunSucceed,
)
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
    RecoveryMessageNotAllowedError,
    RecoveryNotConfirmedError,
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
    cancel_workflow_instance,
    claim_step_run,
    fail_step_run,
    get_execution,
    recover_step_run,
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
    started = run(engine, lambda session: start_step_run(session, workspace_id, run_id))
    return started.run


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


# --- 6D-4B cancel and manual recovery ---

_MANUAL_RECOVERY_MESSAGE = "manual recovery abandoned this running attempt"


def _cancel(engine, workspace_id, instance_id):
    return run(
        engine,
        lambda session: cancel_workflow_instance(session, workspace_id, instance_id),
    )


def _recover(engine, workspace_id, run_id, key, *, confirm=True):
    return run(
        engine,
        lambda session: recover_step_run(
            session,
            workspace_id,
            run_id,
            StepRunRecover(idempotency_key=key, confirm_not_running=confirm),
        ),
    )


def _running_parent(workflow_pg, titles=("一步",), key="running-key"):
    project, idea, definition, instance_id = _prepare(workflow_pg, titles=titles)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, key)
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    return project, idea, definition, instance_id, started


def test_cancel_draft_with_zero_active_attempts(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("草稿取消",))
    before = _instance(workflow_pg.engine, instance_id)
    assert before.status == "draft"
    assert before.started_at is None
    cancelled = _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    assert cancelled.status == "cancelled"
    assert cancelled.started_at is None
    assert cancelled.finished_at is not None
    assert _runs(workflow_pg.engine, instance_id) == []
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_cancel_running_with_zero_active_after_first_step_success(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("写作", "修改"))
    first = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "s1")
    _start(workflow_pg.engine, workflow_pg.workspace_id, first.id)
    _succeed(workflow_pg.engine, workflow_pg.workspace_id, first.id, "第一步")
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    assert _active_count(workflow_pg.engine, instance_id) == 0
    cancelled = _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    assert cancelled.status == "cancelled"
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["succeeded"]
    assert stored[0].error_code is None
    assert cancelled.finished_at is not None
    assert cancelled.started_at is not None
    assert cancelled.finished_at >= cancelled.started_at


def test_cancel_pending_and_running_attempts(workflow_pg) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("写作", "修改"))
    first = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "pending-cancel")
    assert first.status == "pending"
    cancelled = _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    assert cancelled.status == "cancelled"
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    assert stored[0].status == "cancelled"
    assert stored[0].error_code == "user_cancel"
    assert stored[0].started_at is None
    assert stored[0].finished_at is not None
    assert stored[0].duration_ms is None

    _project, _idea, _definition, instance_id, running = _running_parent(workflow_pg)
    cancelled = _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    stored = _runs(workflow_pg.engine, instance_id)
    assert stored[0].status == "cancelled"
    assert stored[0].error_code == "user_cancel"
    assert stored[0].started_at is not None
    assert stored[0].finished_at >= stored[0].started_at
    assert stored[0].duration_ms is not None
    assert cancelled.finished_at >= cancelled.started_at


def test_repeat_cancel_is_idempotent(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, _running = _running_parent(workflow_pg)
    first = _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    second = _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    assert first.status == "cancelled"
    assert second.status == "cancelled"
    assert second.id == first.id
    assert len(_runs(workflow_pg.engine, instance_id)) == 1
    assert _runs(workflow_pg.engine, instance_id)[0].status == "cancelled"


def test_succeeded_and_failed_instances_cannot_cancel(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, running = _running_parent(workflow_pg)
    _succeed(workflow_pg.engine, workflow_pg.workspace_id, running.id, "完成")
    assert _instance(workflow_pg.engine, instance_id).status == "succeeded"
    with pytest.raises(WorkflowInstanceClosedError):
        _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    assert _instance(workflow_pg.engine, instance_id).status == "succeeded"

    _project, _idea, _definition, instance_id, running = _running_parent(workflow_pg, key="fail-cancel")
    _fail(workflow_pg.engine, workflow_pg.workspace_id, running.id)
    assert _instance(workflow_pg.engine, instance_id).status == "failed"
    with pytest.raises(WorkflowInstanceClosedError):
        _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    assert _instance(workflow_pg.engine, instance_id).status == "failed"
    assert _runs(workflow_pg.engine, instance_id)[0].status == "failed"


def test_cancel_and_succeed_race_one_terminal(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, running = _running_parent(workflow_pg)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "cancel",
                lambda session: cancel_workflow_instance(
                    session, workflow_pg.workspace_id, instance_id
                ),
            ),
            (
                "succeed",
                lambda session: succeed_step_run(
                    session,
                    workflow_pg.workspace_id,
                    running.id,
                    StepRunSucceed(
                        artifact=ArtifactVersionCreate(
                            artifact_type="script",
                            artifact_key="step-result",
                            title="竞态成功",
                            content_format="plain_text",
                            body="竞态成功",
                        )
                    ),
                ),
            ),
        ],
    )
    kinds = {name: kind for name, kind, _value in outcomes}
    assert sorted(kinds.values()) == ["WorkflowInstanceClosedError", "ok"] or sorted(
        kinds.values()
    ) == ["StepRunTransitionError", "ok"]
    instance = _instance(workflow_pg.engine, instance_id)
    assert instance.status in {"cancelled", "succeeded"}
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    if instance.status == "cancelled":
        assert stored[0].status == "cancelled"
        assert kinds["succeed"] != "ok"
    else:
        assert stored[0].status == "succeeded"
        assert kinds["cancel"] != "ok"


def test_cancel_fast_app_clock_keeps_finished_after_started(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, running = _running_parent(workflow_pg)
    future = run(
        workflow_pg.engine,
        lambda session: session.scalar(text("select clock_timestamp() + interval '2 hours'")),
    )
    run(
        workflow_pg.engine,
        lambda session: session.execute(
            text(
                """
                UPDATE workflow_step_runs
                SET started_at = :future
                WHERE id = :run_id
                """
            ),
            {"future": future, "run_id": running.id},
        ),
    )
    run(
        workflow_pg.engine,
        lambda session: session.execute(
            text(
                """
                UPDATE workflow_instances
                SET started_at = :future
                WHERE id = :instance_id
                """
            ),
            {"future": future, "instance_id": instance_id},
        ),
    )
    cancelled = _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    assert cancelled.status == "cancelled"
    assert cancelled.finished_at >= cancelled.started_at
    stored = _runs(workflow_pg.engine, instance_id)[0]
    assert stored.finished_at >= stored.started_at
    assert stored.duration_ms is not None and stored.duration_ms >= 0


def test_recover_creates_running_successor_with_fixed_message(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    created = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "recover-1")
    assert created.created is True
    assert created.run.status == "running"
    assert created.run.trigger == "retry"
    assert created.run.attempt_number == 2
    assert created.run.idempotency_key == "recover-1"
    assert created.run.started_at is not None
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["failed", "running"]
    assert stored[0].error_code == "manual_recovery"
    assert stored[0].error_message == _MANUAL_RECOVERY_MESSAGE
    assert stored[0].finished_at >= stored[0].started_at
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    assert _active_count(workflow_pg.engine, instance_id) == 1


def test_recover_same_key_replays_after_successor_leaves_running(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    created = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "recover-replay")
    _succeed(workflow_pg.engine, workflow_pg.workspace_id, created.run.id, "后继已成功")
    replayed = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "recover-replay")
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    assert replayed.run.status == "succeeded"
    assert len(_runs(workflow_pg.engine, instance_id)) == 2


def test_recover_parent_key_conflicts(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(
        workflow_pg, key="parent-recover-key"
    )
    with pytest.raises(StepRunConflictError):
        _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "parent-recover-key")
    assert [row.status for row in _runs(workflow_pg.engine, instance_id)] == ["running"]


def test_recover_second_key_rejects_after_first_succeeds(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    first = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "r1")
    assert first.created is True
    with pytest.raises(StepRunTransitionError):
        _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "r2")
    assert [row.idempotency_key for row in _runs(workflow_pg.engine, instance_id)] == [
        parent.idempotency_key,
        "r1",
    ]


def test_recover_two_sessions_same_key_one_row(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    outcomes = _race(
        workflow_pg.engine,
        [
            (
                "left",
                lambda session: recover_step_run(
                    session,
                    workflow_pg.workspace_id,
                    parent.id,
                    StepRunRecover(idempotency_key="shared-recover", confirm_not_running=True),
                ),
            ),
            (
                "right",
                lambda session: recover_step_run(
                    session,
                    workflow_pg.workspace_id,
                    parent.id,
                    StepRunRecover(idempotency_key="shared-recover", confirm_not_running=True),
                ),
            ),
        ],
    )
    assert sorted(kind for _name, kind, _value in outcomes) == ["ok", "ok"]
    ids = {str(value.run.id) for _name, _kind, value in outcomes}
    assert len(ids) == 1
    assert sorted(value.created for _name, _kind, value in outcomes) == [False, True]
    assert [row.status for row in _runs(workflow_pg.engine, instance_id)] == ["failed", "running"]


def test_recover_insert_failure_leaves_parent_running(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)

    def action(session):
        fired = {"done": False}

        def collide(sess, _flush_context, _instances):
            if fired["done"]:
                return
            pending = [obj for obj in sess.new if isinstance(obj, WorkflowStepRun)]
            if not pending:
                return
            fired["done"] = True
            raise RuntimeError("insert failed")

        event.listen(session, "before_flush", collide)
        try:
            return recover_step_run(
                session,
                workflow_pg.workspace_id,
                parent.id,
                StepRunRecover(idempotency_key="boom-recover", confirm_not_running=True),
            )
        finally:
            if event.contains(session, "before_flush", collide):
                event.remove(session, "before_flush", collide)

    with pytest.raises(RuntimeError, match="insert failed"):
        run(workflow_pg.engine, action)
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    assert stored[0].status == "running"
    assert stored[0].id == parent.id
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_late_old_success_after_recover_is_rejected(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    created = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "late-after-recover")
    with pytest.raises(StepRunTransitionError):
        _succeed(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "迟到旧成功")
    _succeed(workflow_pg.engine, workflow_pg.workspace_id, created.run.id, "新成功")
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["failed", "succeeded"]
    assert stored[0].error_code == "manual_recovery"
    assert _artifact_count(workflow_pg.engine, instance_id) == 1


def test_recover_after_cancel_rejects_new_key_replays_existing(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    created = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "then-cancel")
    _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    replayed = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "then-cancel")
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    assert replayed.run.status == "cancelled"
    with pytest.raises(WorkflowInstanceClosedError):
        _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "another-after-cancel")
    assert len(_runs(workflow_pg.engine, instance_id)) == 2


def test_cancel_route_and_recover_route(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg, key="http-parent")
    recovered = workflow_client.post(
        f"/api/v1/workflow-step-runs/{parent.id}/recover",
        json={"idempotency_key": "http-recover", "confirm_not_running": True},
    )
    assert recovered.status_code == 201, recovered.text
    body = recovered.json()
    assert body["status"] == "running"
    assert body["attempt_number"] == 2
    replayed = workflow_client.post(
        f"/api/v1/workflow-step-runs/{parent.id}/recover",
        json={"idempotency_key": "http-recover", "confirm_not_running": True},
    )
    assert replayed.status_code == 200
    assert replayed.json()["id"] == body["id"]

    denied = workflow_client.post(
        f"/api/v1/workflow-step-runs/{parent.id}/recover",
        json={"idempotency_key": "x", "confirm_not_running": False},
    )
    assert denied.status_code == 422
    assert denied.json()["detail"]["code"] == "recovery_not_confirmed"

    message = workflow_client.post(
        f"/api/v1/workflow-step-runs/{parent.id}/recover",
        json={
            "idempotency_key": "x",
            "confirm_not_running": True,
            "error_message": "client text",
        },
    )
    assert message.status_code == 422
    assert message.json()["detail"]["code"] == "recovery_message_not_allowed"
    assert _runs(workflow_pg.engine, instance_id)[0].error_message == _MANUAL_RECOVERY_MESSAGE

    cancelled = workflow_client.post(f"/api/v1/workflow-instances/{instance_id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    again = workflow_client.post(f"/api/v1/workflow-instances/{instance_id}/cancel")
    assert again.status_code == 200
    assert again.json()["status"] == "cancelled"
    assert again.json()["id"] == cancelled.json()["id"]


def test_recover_and_cancel_error_codes() -> None:
    from app.api.v1.workflow_step_runs import _map_write

    assert _map_write(RecoveryNotConfirmedError()).detail["code"] == "recovery_not_confirmed"
    assert _map_write(RecoveryMessageNotAllowedError()).detail["code"] == "recovery_message_not_allowed"
    assert _map_write(WorkflowInstanceClosedError()).detail["code"] == "workflow_instance_closed"


def test_cancel_and_recover_respect_workspace_and_archive(workflow_pg) -> None:
    project, idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    foreign = add_workspace(workflow_pg.engine, name=f"foreign-{uuid4().hex[:8]}")
    with pytest.raises(WorkflowInstanceNotFoundError):
        _cancel(workflow_pg.engine, foreign.id, instance_id)
    with pytest.raises(StepRunNotFoundError):
        _recover(workflow_pg.engine, foreign.id, parent.id, "foreign-key")
    assert _instance(workflow_pg.engine, instance_id).status == "running"

    run(
        workflow_pg.engine,
        lambda session: archive_project(session, workflow_pg.workspace_id, project.id),
    )
    with pytest.raises(WorkflowProjectArchivedError):
        _cancel(workflow_pg.engine, workflow_pg.workspace_id, instance_id)
    with pytest.raises(WorkflowProjectArchivedError):
        _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "archive-key")
    assert _runs(workflow_pg.engine, instance_id)[0].status == "running"

    project, idea, _definition, instance_id, parent = _running_parent(
        workflow_pg, key="idea-archive-parent"
    )
    created = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "idea-archive-key")
    run(
        workflow_pg.engine,
        lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id),
    )
    replayed = _recover(
        workflow_pg.engine, workflow_pg.workspace_id, parent.id, "idea-archive-key"
    )
    assert replayed.created is False
    assert replayed.run.id == created.run.id
    with pytest.raises(WorkflowIdeaArchivedError):
        _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "idea-archive-new")


# --- 6D-4B remediation: P2-01 .. P2-04 and P3-01 ---


def _ordered(engine, monkeypatch, first, second, *, hold_seconds=0.4):
    """Run ``first`` until it holds the execution locks, then start ``second``.

    ``second`` blocks on the same row locks while ``first`` is paused, so the
    order of commits is fixed and both transactions really overlap.
    """

    original = step_runs._lock_execution
    holding = Event()
    release = Event()
    owner: dict[str, int] = {}

    def wrapped(session, workspace_id, instance_id):
        result = original(session, workspace_id, instance_id)
        if threading.get_ident() == owner.get("first"):
            holding.set()
            assert release.wait(10)
        return result

    monkeypatch.setattr(step_runs, "_lock_execution", wrapped)
    outcomes: dict[str, tuple[str, object]] = {}

    def go(name, action):
        if name == "first":
            owner["first"] = threading.get_ident()
        try:
            outcomes[name] = ("ok", run(engine, action))
        except Exception as exc:
            outcomes[name] = (type(exc).__name__, exc)

    left = Thread(target=go, args=("first", first))
    left.start()
    assert holding.wait(10)
    right = Thread(target=go, args=("second", second))
    right.start()
    time.sleep(hold_seconds)
    assert right.is_alive(), "second operation should be waiting on the row locks"
    release.set()
    left.join(20)
    right.join(20)
    assert not left.is_alive() and not right.is_alive()
    monkeypatch.setattr(step_runs, "_lock_execution", original)
    return outcomes


def _recover_action(workspace_id, run_id, key):
    return lambda session: recover_step_run(
        session,
        workspace_id,
        run_id,
        StepRunRecover(idempotency_key=key, confirm_not_running=True),
    )


def _cancel_action(workspace_id, instance_id):
    return lambda session: cancel_workflow_instance(session, workspace_id, instance_id)


def test_recover_two_sessions_different_keys_only_one_creates(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    outcomes = _race(
        workflow_pg.engine,
        [
            ("k1", _recover_action(workflow_pg.workspace_id, parent.id, "race-k1")),
            ("k2", _recover_action(workflow_pg.workspace_id, parent.id, "race-k2")),
        ],
    )
    kinds = sorted(kind for _name, kind, _value in outcomes)
    assert kinds == ["StepRunTransitionError", "ok"]
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.attempt_number for row in stored] == [1, 2]
    assert [row.status for row in stored] == ["failed", "running"]
    winner = next(value for _name, kind, value in outcomes if kind == "ok")
    assert stored[1].id == winner.run.id
    assert stored[1].idempotency_key in {"race-k1", "race-k2"}
    assert _active_count(workflow_pg.engine, instance_id) == 1
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_recover_different_keys_ordered_second_is_rejected(workflow_pg, monkeypatch) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    outcomes = _ordered(
        workflow_pg.engine,
        monkeypatch,
        _recover_action(workflow_pg.workspace_id, parent.id, "ordered-k1"),
        _recover_action(workflow_pg.workspace_id, parent.id, "ordered-k2"),
    )
    assert outcomes["first"][0] == "ok"
    assert outcomes["first"][1].created is True
    assert outcomes["second"][0] == "StepRunTransitionError"
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.idempotency_key for row in stored] == [parent.idempotency_key, "ordered-k1"]
    assert _active_count(workflow_pg.engine, instance_id) == 1


def test_cancel_wins_lock_then_recover_is_rejected(workflow_pg, monkeypatch) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    outcomes = _ordered(
        workflow_pg.engine,
        monkeypatch,
        _cancel_action(workflow_pg.workspace_id, instance_id),
        _recover_action(workflow_pg.workspace_id, parent.id, "after-cancel"),
    )
    assert outcomes["first"][0] == "ok"
    assert outcomes["second"][0] == "WorkflowInstanceClosedError"
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    assert stored[0].status == "cancelled"
    assert stored[0].error_code == "user_cancel"
    assert _instance(workflow_pg.engine, instance_id).status == "cancelled"
    assert _active_count(workflow_pg.engine, instance_id) == 0


def test_recover_wins_lock_then_cancel_closes_new_attempt(workflow_pg, monkeypatch) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    outcomes = _ordered(
        workflow_pg.engine,
        monkeypatch,
        _recover_action(workflow_pg.workspace_id, parent.id, "before-cancel"),
        _cancel_action(workflow_pg.workspace_id, instance_id),
    )
    assert outcomes["first"][0] == "ok"
    assert outcomes["first"][1].created is True
    assert outcomes["second"][0] == "ok"
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["failed", "cancelled"]
    assert stored[0].error_code == "manual_recovery"
    assert stored[0].error_message == _MANUAL_RECOVERY_MESSAGE
    assert stored[1].error_code == "user_cancel"
    assert stored[1].idempotency_key == "before-cancel"
    assert _instance(workflow_pg.engine, instance_id).status == "cancelled"
    assert _active_count(workflow_pg.engine, instance_id) == 0
    replay = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "before-cancel")
    assert replay.created is False
    assert replay.run.id == stored[1].id


def test_two_cancels_race_one_terminal_no_new_attempt(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, _parent = _running_parent(workflow_pg)
    outcomes = _race(
        workflow_pg.engine,
        [
            ("a", _cancel_action(workflow_pg.workspace_id, instance_id)),
            ("b", _cancel_action(workflow_pg.workspace_id, instance_id)),
        ],
    )
    assert sorted(kind for _name, kind, _value in outcomes) == ["ok", "ok"]
    assert {value.status for _name, _kind, value in outcomes} == {"cancelled"}
    stored = _runs(workflow_pg.engine, instance_id)
    assert len(stored) == 1
    assert stored[0].status == "cancelled"
    assert _instance(workflow_pg.engine, instance_id).status == "cancelled"


def test_late_old_failure_after_recover_is_rejected(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    created = _recover(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "late-fail")
    with pytest.raises(StepRunTransitionError):
        _fail(workflow_pg.engine, workflow_pg.workspace_id, parent.id, "迟到旧失败")
    stored = _runs(workflow_pg.engine, instance_id)
    assert stored[0].status == "failed"
    assert stored[0].error_code == "manual_recovery"
    assert stored[0].error_message == _MANUAL_RECOVERY_MESSAGE
    assert stored[1].id == created.run.id
    assert stored[1].status == "running"
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_cancel_commits_before_returning(workflow_pg) -> None:
    _project, _idea, _definition, instance_id, _parent = _running_parent(workflow_pg)
    session = Session(workflow_pg.engine)
    try:
        cancelled = cancel_workflow_instance(session, workflow_pg.workspace_id, instance_id)
        assert cancelled.status == "cancelled"
        assert session.in_transaction() is False
        assert _instance(workflow_pg.engine, instance_id).status == "cancelled"
    finally:
        session.rollback()
        session.close()
    assert _instance(workflow_pg.engine, instance_id).status == "cancelled"


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (lambda: OperationalError("COMMIT", {}, Exception("server closed the connection")), UncertainCommitError),
        (_serialization_error, SerializationConflictError),
    ],
)
def test_cancel_commit_failure_keeps_rows_unchanged(workflow_pg, failure, expected) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg)
    session = Session(workflow_pg.engine)
    original = session.commit
    calls = {"count": 0}

    def broken_commit():
        calls["count"] += 1
        if calls["count"] == 1:
            raise failure()
        return original()

    session.commit = broken_commit
    try:
        with pytest.raises(expected):
            cancel_workflow_instance(session, workflow_pg.workspace_id, instance_id)
    finally:
        session.rollback()
        session.close()
    assert calls["count"] == 1
    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["running"]
    assert stored[0].id == parent.id
    assert stored[0].error_code is None
    assert _instance(workflow_pg.engine, instance_id).status == "running"


def test_cancel_route_commit_failure_is_not_200(
    workflow_client: TestClient,
    workflow_pg,
    monkeypatch,
) -> None:
    _project, _idea, _definition, instance_id, _parent = _running_parent(workflow_pg)

    def fail_commit(_session):
        raise UncertainCommitError

    monkeypatch.setattr(step_runs, "_commit_write", fail_commit)
    response = workflow_client.post(f"/api/v1/workflow-instances/{instance_id}/cancel")
    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "uncertain_commit"
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    assert [row.status for row in _runs(workflow_pg.engine, instance_id)] == ["running"]


def test_recover_route_runs_off_the_event_loop(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    from app.api.v1.workflow_step_runs import recover_step_run_route

    assert not inspect.iscoroutinefunction(recover_step_run_route)
    project, _idea, _definition, _instance_id, parent = _running_parent(workflow_pg)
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

    holder = Thread(target=hold)
    holder.start()
    assert held.wait(5)
    result: dict[str, object] = {}

    def post_recover() -> None:
        result["response"] = workflow_client.post(
            f"/api/v1/workflow-step-runs/{parent.id}/recover",
            json={"idempotency_key": "off-loop", "confirm_not_running": True},
        )

    poster = Thread(target=post_recover)
    poster.start()
    try:
        time.sleep(0.3)
        assert poster.is_alive(), "recover should be waiting on the project lock"
        started = time.monotonic()
        health = workflow_client.get("/api/v1/health")
        elapsed = time.monotonic() - started
        assert health.status_code == 200
        assert elapsed < 1.0
    finally:
        release.set()
        holder.join(8)
        poster.join(10)
    assert holder_error == []
    assert result["response"].status_code == 201, result["response"].text


def test_recover_route_body_validation(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg, key="body-parent")
    url = f"/api/v1/workflow-step-runs/{parent.id}/recover"

    missing_key = workflow_client.post(url, json={"confirm_not_running": True})
    assert missing_key.status_code == 422
    assert missing_key.json()["detail"][0]["loc"] == ["body", "idempotency_key"]
    assert missing_key.json()["detail"][0]["type"] == "missing"

    empty_key = workflow_client.post(url, json={"idempotency_key": "", "confirm_not_running": True})
    assert empty_key.status_code == 422
    assert empty_key.json()["detail"][0]["type"] == "string_too_short"

    long_key = workflow_client.post(
        url, json={"idempotency_key": "k" * 201, "confirm_not_running": True}
    )
    assert long_key.status_code == 422
    assert long_key.json()["detail"][0]["type"] == "string_too_long"

    number_key = workflow_client.post(url, json={"idempotency_key": 7, "confirm_not_running": True})
    assert number_key.status_code == 422
    assert number_key.json()["detail"][0]["loc"] == ["body", "idempotency_key"]

    for confirm in ({}, {"confirm_not_running": False}, {"confirm_not_running": "true"}, {"confirm_not_running": 1}):
        denied = workflow_client.post(url, json={"idempotency_key": "x", **confirm})
        assert denied.status_code == 422, confirm
        assert denied.json()["detail"]["code"] == "recovery_not_confirmed", confirm

    extra = workflow_client.post(
        url, json={"idempotency_key": "x", "confirm_not_running": True, "note": "n"}
    )
    assert extra.status_code == 422
    assert extra.json()["detail"]["code"] == "recovery_message_not_allowed"

    workspace = workflow_client.post(
        url,
        json={"idempotency_key": "x", "confirm_not_running": True, "workspace_id": str(uuid4())},
    )
    assert workspace.status_code == 422
    assert workspace.json()["detail"]["code"] == "workspace_id_not_allowed"

    bad_json = workflow_client.post(
        url, content=b"{not json", headers={"content-type": "application/json"}
    )
    assert bad_json.status_code == 422
    assert bad_json.json()["detail"][0]["type"] == "json_invalid"

    bad_utf8 = workflow_client.post(
        url,
        content=b'{"idempotency_key":"\xff\xfe","confirm_not_running":true}',
        headers={"content-type": "application/json"},
    )
    assert bad_utf8.status_code == 400
    assert bad_utf8.json()["detail"] == {
        "code": "invalid_body_encoding",
        "message": "Request body is not valid UTF-8.",
    }

    not_object = workflow_client.post(url, json=["idempotency_key"])
    assert not_object.status_code == 422

    stored = _runs(workflow_pg.engine, instance_id)
    assert [row.status for row in stored] == ["running"]
    assert stored[0].error_code is None


def test_cancel_and_recover_routes_negative_matrix(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    unknown = uuid4()
    missing_instance = workflow_client.post(f"/api/v1/workflow-instances/{unknown}/cancel")
    assert missing_instance.status_code == 404
    assert missing_instance.json()["detail"]["code"] == "workflow_instance_not_found"
    missing_run = workflow_client.post(
        f"/api/v1/workflow-step-runs/{unknown}/recover",
        json={"idempotency_key": "x", "confirm_not_running": True},
    )
    assert missing_run.status_code == 404
    assert missing_run.json()["detail"]["code"] == "workflow_step_run_not_found"

    foreign = add_workspace(workflow_pg.engine, name="外部工作室")
    foreign_project = add_project(workflow_pg.engine, foreign.id, title="外部项目")
    foreign_idea = add_idea(workflow_pg.engine, foreign.id, foreign_project.id, title="外部选题")
    foreign_definition = add_definition(
        workflow_pg.engine,
        foreign.id,
        title="外部模板",
        steps=[step(1, "step-1", "外部")],
        publish=True,
    )
    foreign_instance = add_instance(
        workflow_pg.engine, foreign.id, foreign_idea.id, foreign_definition.id
    ).instance.id
    foreign_run = _claim(workflow_pg.engine, foreign.id, foreign_instance, "foreign-run")
    _start(workflow_pg.engine, foreign.id, foreign_run.id)
    cross_cancel = workflow_client.post(f"/api/v1/workflow-instances/{foreign_instance}/cancel")
    assert cross_cancel.status_code == 404
    cross_recover = workflow_client.post(
        f"/api/v1/workflow-step-runs/{foreign_run.id}/recover",
        json={"idempotency_key": "cross", "confirm_not_running": True},
    )
    assert cross_recover.status_code == 404
    assert _instance(workflow_pg.engine, foreign_instance).status == "running"
    assert [row.status for row in _runs(workflow_pg.engine, foreign_instance)] == ["running"]

    _project, _idea, _definition, done_id, done_run = _running_parent(workflow_pg, key="done-run")
    _succeed(workflow_pg.engine, workflow_pg.workspace_id, done_run.id, "完成")
    done_cancel = workflow_client.post(f"/api/v1/workflow-instances/{done_id}/cancel")
    assert done_cancel.status_code == 422
    assert done_cancel.json()["detail"]["code"] == "workflow_instance_closed"
    done_recover = workflow_client.post(
        f"/api/v1/workflow-step-runs/{done_run.id}/recover",
        json={"idempotency_key": "done-new", "confirm_not_running": True},
    )
    assert done_recover.status_code == 422
    assert done_recover.json()["detail"]["code"] == "workflow_instance_closed"

    _project, _idea, _definition, failed_id, failed_run = _running_parent(workflow_pg, key="failed-run")
    _fail(workflow_pg.engine, workflow_pg.workspace_id, failed_run.id)
    failed_cancel = workflow_client.post(f"/api/v1/workflow-instances/{failed_id}/cancel")
    assert failed_cancel.status_code == 422
    assert failed_cancel.json()["detail"]["code"] == "workflow_instance_closed"
    failed_recover = workflow_client.post(
        f"/api/v1/workflow-step-runs/{failed_run.id}/recover",
        json={"idempotency_key": "failed-new", "confirm_not_running": True},
    )
    assert failed_recover.status_code == 422
    assert failed_recover.json()["detail"]["code"] == "workflow_instance_closed"

    project, _idea, _definition, archived_id, archived_run = _running_parent(
        workflow_pg, key="archived-run"
    )
    run(
        workflow_pg.engine,
        lambda session: archive_project(session, workflow_pg.workspace_id, project.id),
    )
    archived_cancel = workflow_client.post(f"/api/v1/workflow-instances/{archived_id}/cancel")
    assert archived_cancel.status_code == 422
    assert archived_cancel.json()["detail"]["code"] == "project_archived"
    archived_recover = workflow_client.post(
        f"/api/v1/workflow-step-runs/{archived_run.id}/recover",
        json={"idempotency_key": "archived-new", "confirm_not_running": True},
    )
    assert archived_recover.status_code == 422
    assert archived_recover.json()["detail"]["code"] == "project_archived"

    _project, idea, _definition, idea_id, idea_run = _running_parent(workflow_pg, key="idea-run")
    run(
        workflow_pg.engine,
        lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id),
    )
    idea_cancel = workflow_client.post(f"/api/v1/workflow-instances/{idea_id}/cancel")
    assert idea_cancel.status_code == 422
    assert idea_cancel.json()["detail"]["code"] == "content_idea_archived"
    assert _instance(workflow_pg.engine, idea_id).status == "running"
    assert [row.status for row in _runs(workflow_pg.engine, idea_run.workflow_instance_id)] == ["running"]


# --- OI-53: commit-conflict messages name the operation ---


def _always_serialization(monkeypatch) -> None:
    def fail_commit(_session):
        raise step_runs._SerializationFailure

    monkeypatch.setattr(step_runs, "_commit_write", fail_commit)


def test_cancel_serialization_conflict_message_names_cancel(
    workflow_client: TestClient,
    workflow_pg,
    monkeypatch,
) -> None:
    _project, _idea, _definition, instance_id, _parent = _running_parent(workflow_pg, key="oi53-cancel")
    _always_serialization(monkeypatch)
    response = workflow_client.post(f"/api/v1/workflow-instances/{instance_id}/cancel")
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "serialization_failure"
    assert detail["message"] == "The cancel could not be committed."
    assert "retry" not in detail["message"].lower()
    monkeypatch.undo()
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    assert [row.status for row in _runs(workflow_pg.engine, instance_id)] == ["running"]


def test_recover_serialization_conflict_message_names_recovery(
    workflow_client: TestClient,
    workflow_pg,
    monkeypatch,
) -> None:
    _project, _idea, _definition, instance_id, parent = _running_parent(workflow_pg, key="oi53-recover")
    _always_serialization(monkeypatch)
    response = workflow_client.post(
        f"/api/v1/workflow-step-runs/{parent.id}/recover",
        json={"idempotency_key": "oi53-recover-new", "confirm_not_running": True},
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "serialization_failure"
    assert detail["message"] == "The recovery could not be committed."
    monkeypatch.undo()
    assert [row.status for row in _runs(workflow_pg.engine, instance_id)] == ["running"]


def test_retry_serialization_conflict_message_is_unchanged(
    workflow_client: TestClient,
    workflow_pg,
    monkeypatch,
) -> None:
    _project, _idea, _definition, instance_id = _prepare(workflow_pg, titles=("重试文案",))
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "oi53-retry")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    _fail(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    _always_serialization(monkeypatch)
    response = workflow_client.post(
        f"/api/v1/workflow-step-runs/{claimed.id}/retry",
        json={"idempotency_key": "oi53-retry-2"},
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "serialization_failure"
    assert detail["message"] == "The retry could not be committed."
