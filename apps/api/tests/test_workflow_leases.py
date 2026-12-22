"""Lease, fencing, heartbeat, and reclaim tests on isolated PostgreSQL."""

from datetime import UTC, datetime, timedelta
from threading import Barrier, Thread
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session

from app.api.v1.workflow_reaper import read_reaper_status
from app.core.config import Settings
from app.models import ArtifactVersion, WorkflowStepRun, WorkflowStepRunLeaseEvent
from app.schemas.artifact_version import ArtifactVersionCreate
from app.schemas.workflow_step_run import StepRunClaim, StepRunFail, StepRunSucceed
from app.services.content_ideas import archive_content_idea
from app.services.projects import archive_project
from app.services.workflow_leases import (
    DeadlineExceededError,
    LeaseExpiredError,
    LeaseLostError,
    LeaseProof,
    LeaseRequiredError,
    lease_settings_error,
)
from app.services.workflow_locks import WorkflowProjectArchivedError
from app.services.workflow_reaper import WorkflowReaper, start_reaper
from app.services.workflow_step_runs import (
    StepRunActiveError,
    StepRunTransitionError,
    WorkflowInstanceClosedError,
    cancel_workflow_instance,
    claim_step_run,
    fail_step_run,
    heartbeat_step_run,
    reclaim_expired_run,
    recover_step_run,
    start_step_run,
    succeed_step_run,
)
from app.schemas.workflow_step_run import StepRunRecover
from tests.workflow_factory import add_definition, add_idea, add_instance, add_project, run, step


def _enable_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKFLOW_LEASE_MODE_ENABLED", "true")
    monkeypatch.setenv("WORKFLOW_REAPER_ENABLED", "true")
    monkeypatch.setattr("app.services.workflow_leases.get_settings", lambda: Settings())
    monkeypatch.setattr("app.services.workflow_step_runs.get_settings", lambda: Settings())


def _agent_instance(workflow_pg):
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="租约项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="租约选题")
    agent_step = step(1, "agent-step", "自动步骤")
    agent_step["executor_kind"] = "agent"
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        title="租约模板",
        steps=[agent_step],
        publish=True,
    )
    detail = add_instance(workflow_pg.engine, workflow_pg.workspace_id, idea.id, definition.id)
    return project, idea, detail.instance.id


def _claim(engine, workspace_id, instance_id, key):
    return run(
        engine,
        lambda session: claim_step_run(
            session, workspace_id, instance_id, StepRunClaim(idempotency_key=key)
        ),
    )


def _start(engine, workspace_id, run_id):
    return run(engine, lambda session: start_step_run(session, workspace_id, run_id))


def _proof(started) -> LeaseProof:
    assert started.lease is not None
    return LeaseProof(generation=started.lease.generation, token=started.lease.token)


def _expire(engine, run_id) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE workflow_step_runs
                SET lease_expires_at = clock_timestamp() - interval '1 second'
                WHERE id = :id
                """
            ),
            {"id": run_id},
        )


def _events(engine, run_id) -> list[str]:
    with Session(engine) as session:
        rows = session.scalars(
            select(WorkflowStepRunLeaseEvent.event)
            .where(WorkflowStepRunLeaseEvent.workflow_step_run_id == run_id)
            .order_by(WorkflowStepRunLeaseEvent.occurred_at.asc())
        ).all()
        return list(rows)


def test_lease_formula_rejects_short_ttl() -> None:
    settings = Settings(
        workflow_lease_ttl_seconds=90,
        workflow_heartbeat_interval_seconds=30,
        workflow_reaper_interval_seconds=15,
        workflow_lease_margin_seconds=10,
    )
    assert lease_settings_error(settings) is not None
    assert lease_settings_error(Settings()) is None


def test_manual_console_path_stays_unleased(workflow_pg) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="人工项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="人工选题")
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "manual-step", "人工")],
        publish=True,
    )
    instance = add_instance(workflow_pg.engine, workflow_pg.workspace_id, idea.id, definition.id)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance.instance.id, "manual-key")
    assert claimed.lease_required is False
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    assert started.lease is None
    assert started.run.lease_generation == 0
    run(
        workflow_pg.engine,
        lambda session: succeed_step_run(
            session, workflow_pg.workspace_id, claimed.id, StepRunSucceed()
        ),
    )


def test_lease_start_heartbeat_and_fenced_success(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "lease-key")
    assert claimed.lease_required is True
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    proof = _proof(started)
    before = started.run.lease_expires_at
    renewed = run(
        workflow_pg.engine,
        lambda session: heartbeat_step_run(session, workflow_pg.workspace_id, claimed.id, proof),
    )
    assert renewed.lease_expires_at is not None and before is not None
    assert renewed.lease_expires_at >= before
    assert renewed.deadline_at is not None
    assert renewed.lease_expires_at <= renewed.deadline_at
    with pytest.raises(LeaseRequiredError):
        run(
            workflow_pg.engine,
            lambda session: succeed_step_run(
                session, workflow_pg.workspace_id, claimed.id, StepRunSucceed()
            ),
        )
    with pytest.raises(LeaseLostError):
        run(
            workflow_pg.engine,
            lambda session: succeed_step_run(
                session,
                workflow_pg.workspace_id,
                claimed.id,
                StepRunSucceed(),
                LeaseProof(generation=proof.generation, token="wrong-token"),
            ),
        )
    finished = run(
        workflow_pg.engine,
        lambda session: succeed_step_run(
            session,
            workflow_pg.workspace_id,
            claimed.id,
            StepRunSucceed(),
            proof,
        ),
    )
    assert finished.status == "succeeded"
    assert finished.lease_token_hash is None
    assert finished.lease_expires_at is None
    assert finished.deadline_at is None
    assert finished.lease_generation == 1
    assert _events(workflow_pg.engine, claimed.id) == ["issued", "released"]
    with pytest.raises(WorkflowInstanceClosedError):
        run(
            workflow_pg.engine,
            lambda session: succeed_step_run(
                session,
                workflow_pg.workspace_id,
                claimed.id,
                StepRunSucceed(),
                proof,
            ),
        )


def test_expired_lease_rejects_late_writes_and_reclaims(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "expire-key")
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    proof = _proof(started)
    _expire(workflow_pg.engine, claimed.id)
    with pytest.raises(LeaseExpiredError):
        run(
            workflow_pg.engine,
            lambda session: heartbeat_step_run(session, workflow_pg.workspace_id, claimed.id, proof),
        )
    with pytest.raises(LeaseExpiredError):
        run(
            workflow_pg.engine,
            lambda session: fail_step_run(
                session,
                workflow_pg.workspace_id,
                claimed.id,
                StepRunFail(error_code="late", error_message="迟到失败"),
                proof,
            ),
        )
    outcome = run(
        workflow_pg.engine,
        lambda session: reclaim_expired_run(session, workflow_pg.workspace_id, claimed.id),
    )
    assert outcome == "reclaimed"
    with Session(workflow_pg.engine) as session:
        row = session.get(WorkflowStepRun, claimed.id)
        assert row is not None
        assert row.status == "failed"
        assert row.error_code == "worker_lost"
        assert row.lease_token_hash is None
    assert "expired" in _events(workflow_pg.engine, claimed.id)
    again = run(
        workflow_pg.engine,
        lambda session: reclaim_expired_run(session, workflow_pg.workspace_id, claimed.id),
    )
    assert again == "skipped"


def test_deadline_blocks_success_while_lease_is_live(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "deadline-key")
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    proof = _proof(started)
    with workflow_pg.engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE workflow_step_runs
                SET deadline_at = clock_timestamp() - interval '1 second',
                    lease_expires_at = clock_timestamp() - interval '2 seconds'
                WHERE id = :id
                """
            ),
            {"id": claimed.id},
        )
    with pytest.raises(DeadlineExceededError):
        run(
            workflow_pg.engine,
            lambda session: succeed_step_run(
                session,
                workflow_pg.workspace_id,
                claimed.id,
                StepRunSucceed(),
                proof,
            ),
        )
    outcome = run(
        workflow_pg.engine,
        lambda session: reclaim_expired_run(session, workflow_pg.workspace_id, claimed.id),
    )
    assert outcome == "reclaimed"
    with Session(workflow_pg.engine) as session:
        row = session.get(WorkflowStepRun, claimed.id)
        assert row is not None
        assert row.error_code == "execution_timeout"


def test_archived_project_lease_can_be_reclaimed(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "archive-key")
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    proof = _proof(started)
    run(
        workflow_pg.engine,
        lambda session: archive_project(session, workflow_pg.workspace_id, project.id),
    )
    with pytest.raises(WorkflowProjectArchivedError):
        run(
            workflow_pg.engine,
            lambda session: heartbeat_step_run(session, workflow_pg.workspace_id, claimed.id, proof),
        )
    _expire(workflow_pg.engine, claimed.id)
    outcome = run(
        workflow_pg.engine,
        lambda session: reclaim_expired_run(session, workflow_pg.workspace_id, claimed.id),
    )
    assert outcome == "reclaimed"


def test_cancel_and_recover_clear_lease_and_issue_a_new_token(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "recover-key")
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    old = _proof(started)
    recovered = run(
        workflow_pg.engine,
        lambda session: recover_step_run(
            session,
            workflow_pg.workspace_id,
            claimed.id,
            StepRunRecover(idempotency_key="recover-next", confirm_not_running=True),
        ),
    )
    assert recovered.created is True
    assert recovered.lease is not None
    assert recovered.lease.token != old.token
    with Session(workflow_pg.engine) as session:
        previous = session.get(WorkflowStepRun, claimed.id)
        assert previous is not None
        assert previous.status == "failed"
        assert previous.lease_token_hash is None
        assert previous.lease_generation == 1
    assert _events(workflow_pg.engine, claimed.id) == ["issued", "released"]
    assert _events(workflow_pg.engine, recovered.run.id) == ["issued"]
    with pytest.raises(StepRunTransitionError):
        run(
            workflow_pg.engine,
            lambda session: succeed_step_run(
                session,
                workflow_pg.workspace_id,
                claimed.id,
                StepRunSucceed(),
                old,
            ),
        )
    run(
        workflow_pg.engine,
        lambda session: cancel_workflow_instance(session, workflow_pg.workspace_id, instance_id),
    )
    with Session(workflow_pg.engine) as session:
        current = session.get(WorkflowStepRun, recovered.run.id)
        assert current is not None
        assert current.status == "cancelled"
        assert current.lease_token_hash is None
        assert current.deadline_at is None
    assert _events(workflow_pg.engine, recovered.run.id) == ["issued", "released"]


def test_reaper_advisory_lock_is_released_after_a_failed_round(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    reaper = WorkflowReaper(engine=workflow_pg.engine, settings=Settings())
    original = reaper._reclaim_batch

    def boom() -> int:
        raise RuntimeError("round failed")

    reaper._reclaim_batch = boom  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        reaper.run_once()
    reaper._reclaim_batch = original  # type: ignore[method-assign]
    assert reaper.run_once() == 0
    with workflow_pg.engine.connect() as connection:
        held = connection.execute(
            text("SELECT COUNT(*) FROM pg_locks WHERE locktype = 'advisory'")
        ).scalar_one()
    assert held == 0


def test_unexpired_lease_is_not_reclaimed(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "live-key")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    outcome = run(
        workflow_pg.engine,
        lambda session: reclaim_expired_run(session, workflow_pg.workspace_id, claimed.id),
    )
    assert outcome == "skipped"
    with Session(workflow_pg.engine) as session:
        row = session.get(WorkflowStepRun, claimed.id)
        assert row is not None
        assert row.status == "running"


def _artifact() -> ArtifactVersionCreate:
    return ArtifactVersionCreate(
        artifact_type="script",
        artifact_key="step-result",
        title="节点结果",
        content_format="plain_text",
        body="迟到成果",
    )


def test_two_workers_cannot_claim_or_start_the_same_lease_attempt(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    barrier = Barrier(2)
    claims: list[str] = []

    def claim_worker(key: str) -> None:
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
            claims.append(claimed.id)
        except StepRunActiveError:
            claims.append("conflict")

    threads = [Thread(target=claim_worker, args=(f"lease-race-{index}",)) for index in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert claims.count("conflict") == 1
    claimed_id = next(item for item in claims if item != "conflict")
    start_barrier = Barrier(2)
    starts: list[str] = []

    def start_worker() -> None:
        def _action(session: Session):
            start_barrier.wait(timeout=5)
            return start_step_run(session, workflow_pg.workspace_id, claimed_id)

        try:
            started = run(workflow_pg.engine, _action)
            starts.append("token" if started.lease is not None else "missing")
        except StepRunTransitionError:
            starts.append("conflict")

    starters = [Thread(target=start_worker) for _index in (1, 2)]
    for thread in starters:
        thread.start()
    for thread in starters:
        thread.join(timeout=15)
    assert sorted(starts) == ["conflict", "token"]
    with Session(workflow_pg.engine) as session:
        events = session.scalar(
            select(func.count())
            .select_from(WorkflowStepRunLeaseEvent)
            .where(WorkflowStepRunLeaseEvent.workflow_step_run_id == claimed_id)
        )
    assert events == 1


def test_late_success_cannot_write_an_artifact(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "late-success")
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    proof = _proof(started)
    _expire(workflow_pg.engine, claimed.id)
    with pytest.raises(LeaseExpiredError):
        run(
            workflow_pg.engine,
            lambda session: succeed_step_run(
                session,
                workflow_pg.workspace_id,
                claimed.id,
                StepRunSucceed(artifact=_artifact()),
                proof,
            ),
        )
    with Session(workflow_pg.engine) as session:
        count = session.scalar(
            select(func.count())
            .select_from(ArtifactVersion)
            .where(ArtifactVersion.producing_step_run_id == claimed.id)
        )
        row = session.get(WorkflowStepRun, claimed.id)
        assert row is not None
        assert row.status == "running"
    assert count == 0


def test_heartbeat_loses_to_reclaim_after_expiry(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "race-heartbeat")
    started = _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    proof = _proof(started)
    _expire(workflow_pg.engine, claimed.id)
    barrier = Barrier(2)
    outcomes: list[str] = []

    def beat() -> None:
        barrier.wait(timeout=5)
        try:
            run(
                workflow_pg.engine,
                lambda session: heartbeat_step_run(
                    session, workflow_pg.workspace_id, claimed.id, proof
                ),
            )
            outcomes.append("heartbeat")
        except (LeaseExpiredError, StepRunTransitionError):
            outcomes.append("heartbeat-rejected")

    def reap() -> None:
        barrier.wait(timeout=5)
        outcomes.append(
            run(
                workflow_pg.engine,
                lambda session: reclaim_expired_run(
                    session, workflow_pg.workspace_id, claimed.id
                ),
            )
        )

    threads = [Thread(target=beat), Thread(target=reap)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert "heartbeat" not in outcomes
    assert "reclaimed" in outcomes
    with Session(workflow_pg.engine) as session:
        row = session.get(WorkflowStepRun, claimed.id)
        assert row is not None
        assert row.status == "failed"
        assert row.lease_token_hash is None


def test_cancel_and_recover_race_with_reclaim(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, _idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "race-cancel")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    _expire(workflow_pg.engine, claimed.id)
    barrier = Barrier(2)

    def cancel() -> None:
        barrier.wait(timeout=5)
        try:
            run(
                workflow_pg.engine,
                lambda session: cancel_workflow_instance(
                    session, workflow_pg.workspace_id, instance_id
                ),
            )
        except WorkflowInstanceClosedError:
            return

    def reap() -> None:
        barrier.wait(timeout=5)
        run(
            workflow_pg.engine,
            lambda session: reclaim_expired_run(session, workflow_pg.workspace_id, claimed.id),
        )

    threads = [Thread(target=cancel), Thread(target=reap)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    with Session(workflow_pg.engine) as session:
        row = session.get(WorkflowStepRun, claimed.id)
        assert row is not None
        assert row.status in {"failed", "cancelled"}
        assert row.lease_token_hash is None
        assert row.deadline_at is None

    _project, _idea, recover_instance = _agent_instance(workflow_pg)
    recover_claimed = _claim(
        workflow_pg.engine, workflow_pg.workspace_id, recover_instance, "race-recover"
    )
    _start(workflow_pg.engine, workflow_pg.workspace_id, recover_claimed.id)
    _expire(workflow_pg.engine, recover_claimed.id)
    recover_barrier = Barrier(2)

    def recover() -> None:
        recover_barrier.wait(timeout=5)
        try:
            run(
                workflow_pg.engine,
                lambda session: recover_step_run(
                    session,
                    workflow_pg.workspace_id,
                    recover_claimed.id,
                    StepRunRecover(idempotency_key="race-recover-next", confirm_not_running=True),
                ),
            )
        except (StepRunTransitionError, WorkflowInstanceClosedError):
            return

    def reap_recover() -> None:
        recover_barrier.wait(timeout=5)
        run(
            workflow_pg.engine,
            lambda session: reclaim_expired_run(
                session, workflow_pg.workspace_id, recover_claimed.id
            ),
        )

    recover_threads = [Thread(target=recover), Thread(target=reap_recover)]
    for thread in recover_threads:
        thread.start()
    for thread in recover_threads:
        thread.join(timeout=15)
    with Session(workflow_pg.engine) as session:
        previous = session.get(WorkflowStepRun, recover_claimed.id)
        assert previous is not None
        assert previous.status == "failed"
        assert previous.lease_token_hash is None
        active = session.scalar(
            select(func.count())
            .select_from(WorkflowStepRun)
            .where(
                WorkflowStepRun.workflow_instance_id == recover_instance,
                WorkflowStepRun.status.in_(("pending", "running")),
            )
        )
    assert active in {0, 1}


def test_archived_idea_lease_can_be_reclaimed(workflow_pg, monkeypatch) -> None:
    _enable_lease(monkeypatch)
    _project, idea, instance_id = _agent_instance(workflow_pg)
    claimed = _claim(workflow_pg.engine, workflow_pg.workspace_id, instance_id, "archive-idea")
    _start(workflow_pg.engine, workflow_pg.workspace_id, claimed.id)
    run(
        workflow_pg.engine,
        lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id),
    )
    _expire(workflow_pg.engine, claimed.id)
    outcome = run(
        workflow_pg.engine,
        lambda session: reclaim_expired_run(session, workflow_pg.workspace_id, claimed.id),
    )
    assert outcome == "reclaimed"


def test_lease_mode_requires_an_enabled_reaper(workflow_pg) -> None:
    settings = Settings(workflow_lease_mode_enabled=True, workflow_reaper_enabled=False)
    with pytest.raises(RuntimeError, match="lease mode requires"):
        start_reaper(workflow_pg.engine, settings)


def test_reaper_records_a_database_disconnect(workflow_pg) -> None:
    engine = create_engine(
        "postgresql+psycopg://wf_b21@127.0.0.1:1/missing",
        connect_args={"connect_timeout": 1},
    )
    reaper = WorkflowReaper(engine=engine, settings=Settings(workflow_reaper_enabled=True))
    with pytest.raises(Exception):
        reaper.run_once()
    assert reaper.status.last_error is not None
    engine.dispose()


def test_reaper_skips_when_local_workspace_is_missing(workflow_pg, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.workflow_reaper.find_local_workspace",
        lambda _session: None,
    )
    reaper = WorkflowReaper(
        engine=workflow_pg.engine,
        settings=Settings(workflow_reaper_enabled=True),
    )
    assert reaper.run_once() == 0
    assert reaper.status.last_error is None


@pytest.mark.parametrize(
    ("outcomes", "expected_outcome", "expected_reclaimed", "expected_failed"),
    [
        pytest.param((False, False), "total_failure", 0, 2, id="total-failure"),
        pytest.param((False, True), "partial_failure", 1, 1, id="partial-failure"),
        pytest.param((), "no_candidates", 0, 0, id="no-candidates"),
        pytest.param((True, True), "success", 2, 0, id="success"),
    ],
)
def test_reaper_reports_candidate_round_outcome(
    monkeypatch, outcomes, expected_outcome, expected_reclaimed, expected_failed
) -> None:
    workspace_id = UUID(int=1)
    run_ids = [UUID(int=index + 2) for index in range(len(outcomes))]
    factory = MagicMock()
    scan = MagicMock()
    scan.execute.return_value.all.return_value = [(run_id,) for run_id in run_ids]
    candidates = [MagicMock() for _ in run_ids]
    factory.side_effect = [scan, *candidates]
    monkeypatch.setattr(
        "app.services.workflow_reaper.find_local_workspace",
        lambda _session: SimpleNamespace(id=workspace_id),
    )
    attempts = []

    def reclaim(session, workspace, run_id):
        assert workspace == workspace_id
        index = run_ids.index(run_id)
        assert session is candidates[index].__enter__.return_value
        attempts.append(run_id)
        if not outcomes[index]:
            raise RuntimeError("candidate failed")
        return "reclaimed"

    monkeypatch.setattr("app.services.workflow_reaper.reclaim_expired_run", reclaim)
    engine = MagicMock()
    connection = engine.connect.return_value.execution_options.return_value
    connection.execute.return_value.scalar.return_value = True
    reaper = WorkflowReaper(engine=engine, session_factory=factory, settings=Settings())
    earlier = datetime.now(UTC) - timedelta(seconds=1)
    reaper.status.state = "running"
    reaper.status.started_at = reaper.status.last_success_at = earlier
    monkeypatch.setattr("app.api.v1.workflow_reaper.current_reaper", lambda: reaper)

    assert reaper.run_once() == expected_reclaimed
    assert attempts == run_ids
    status = read_reaper_status()
    assert status.last_round_outcome == expected_outcome
    assert status.last_candidate_count == len(run_ids)
    assert status.last_reclaimed_count == expected_reclaimed
    assert status.last_failed_count == expected_failed
    assert status.last_error == ("candidate_reclaim_failed" if expected_failed else None)
    assert status.alert is (expected_outcome == "total_failure")
    if expected_outcome == "total_failure":
        assert status.last_success_at == earlier
    else:
        assert status.last_success_at is not None and status.last_success_at > earlier
