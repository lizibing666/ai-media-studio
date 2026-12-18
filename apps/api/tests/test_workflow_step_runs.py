"""Step execution service and API tests on an isolated PostgreSQL."""

from pathlib import Path
from threading import Barrier, Thread
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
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
)
from app.services.workflow_step_runs import (
    StepRunActiveError,
    StepRunConflictError,
    StepRunMessageError,
    StepRunNotClaimableError,
    StepRunNotReadyError,
    StepRunTransitionError,
    WorkflowInstanceClosedError,
    claim_step_run,
    fail_step_run,
    get_execution,
    retry_step_run,
    start_step_run,
    succeed_step_run,
)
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
    assert second.attempt_number == 2
    assert second.idempotency_key == "retry-key"
    assert second.trigger == "retry"
    assert second.status == "pending"
    assert second.id != first.id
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
    assert _instance(workflow_pg.engine, instance_id).status == "running"
    with pytest.raises(StepRunTransitionError):
        _fail(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "旧尝试不能覆盖")
    latest = [
        row
        for row in _runs(workflow_pg.engine, instance_id)
        if row.workflow_step_id == failed.workflow_step_id
    ]
    assert [row.attempt_number for row in latest] == [1, 2]
    assert latest[1].id == retried.id
    assert latest[1].status == "pending"
    assert latest[0].status == "failed"
    assert latest[0].error_message == "第二步失败"

    _start(workflow_pg.engine, workflow_pg.workspace_id, retried.id)
    with pytest.raises(StepRunTransitionError):
        _succeed(workflow_pg.engine, workflow_pg.workspace_id, failed.id, "旧成功")
    finished = _succeed(workflow_pg.engine, workflow_pg.workspace_id, retried.id, "第二稿")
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
