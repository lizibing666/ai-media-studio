"""Manual step claims, starts, results, cancel, recover, and execution reads.

Steps advance in ``position`` order. Lease reclaim lives in this module and the
reaper. This module does not call a model. Cancel closes a draft or running instance.
Manual recovery abandons one running attempt and opens the next with a new key.
A manual retry still replays the direct successor for an existing key, and
otherwise inserts the next attempt only when the latest row is the failed parent.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import NoReturn
from uuid import UUID

from sqlalchemy import BigInteger, case, cast, func, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import (
    ArtifactVersion,
    ContentIdea,
    Project,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStep,
    WorkflowStepRun,
)
from app.schemas.workflow_step_run import (
    StepRunClaim,
    StepRunFail,
    StepRunRecover,
    StepRunRetry,
    StepRunSucceed,
)
from app.core.config import get_settings
from app.services.artifact_versions import create_artifact_version
from app.services.workflow_definitions import list_workflow_steps
from app.services.workflow_leases import (
    LEASE_CLEAR,
    DeadlineExceededError,
    LeaseExpiredError,
    LeaseGrant,
    LeaseLostError,
    LeaseNotRequiredError,
    LeaseProof,
    LeaseRequiredError,
    database_now,
    lease_required_for,
    new_lease_token,
    record_lease_event,
    step_actor,
    token_matches,
)
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowInstanceNotFoundError,
    WorkflowProjectArchivedError,
    lock_content_idea,
    lock_content_idea_for_cleanup,
    lock_instance_chain,
    lock_instance_chain_for_cleanup,
    lock_project,
    lock_project_for_cleanup,
    lock_step_runs,
    lock_workflow_definition,
    lock_workflow_instance,
    workflow_write,
)

_ACTIVE = frozenset({"pending", "running"})
_TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
_CLOSED_INSTANCE = frozenset({"succeeded", "cancelled"})
_RECOVER_CLOSED_INSTANCE = frozenset({"succeeded", "failed", "cancelled"})
_CANCELABLE_INSTANCE = frozenset({"draft", "running"})
_LOCK_TIMEOUT = "55P03"
_ACTIVE_INDEX = "uq_workflow_step_runs_one_active"
_ATTEMPT_CONSTRAINT = "uq_workflow_step_runs_attempt"
_IDEMPOTENCY_CONSTRAINT = "uq_workflow_step_runs_idempotency"
_SECRET = re.compile(r"(?i)(api[_-]?key|secret|bearer\s+|sk-|begin )")
_MANUAL_RECOVERY_MESSAGE = "manual recovery abandoned this running attempt"
_USER_CANCEL = "user_cancel"
_MANUAL_RECOVERY = "manual_recovery"
_WORKER_LOST = "worker_lost"
_EXECUTION_TIMEOUT = "execution_timeout"
_WORKER_LOST_MESSAGE = "lease expired before the executor reported a result"
_EXECUTION_TIMEOUT_MESSAGE = "execution exceeded its deadline"


class StepRunNotFoundError(Exception):
    pass


class StepRunNotClaimableError(Exception):
    pass


class StepRunNotReadyError(Exception):
    pass


class StepRunActiveError(Exception):
    pass


class StepRunTransitionError(Exception):
    pass


class StepRunMessageError(Exception):
    pass


class StepRunConflictError(Exception):
    pass


class WorkflowInstanceClosedError(Exception):
    pass


class RecoveryNotConfirmedError(Exception):
    pass


class RecoveryMessageNotAllowedError(Exception):
    pass


class StepRunLockTimeoutError(Exception):
    pass


class StepRunAttemptConflictError(Exception):
    pass


class StepRunActiveConflictError(Exception):
    pass


class SerializationConflictError(Exception):
    pass


class UncertainCommitError(Exception):
    pass


class IsolationLevelUnsupportedError(Exception):
    pass


class UnknownConstraintError(Exception):
    pass


class IdempotencyConflict(Exception):
    """Idempotency unique violation. Callers read it back in a new transaction."""


class _SerializationFailure(Exception):
    pass


class _ReplayAfterRollback(Exception):
    def __init__(self, run_id: UUID) -> None:
        self.run_id = run_id


@dataclass(frozen=True)
class RetryResult:
    run: WorkflowStepRun
    created: bool


@dataclass(frozen=True)
class RecoverResult:
    run: WorkflowStepRun
    created: bool
    lease: LeaseGrant | None = None


@dataclass(frozen=True)
class StartResult:
    run: WorkflowStepRun
    lease: LeaseGrant | None


@dataclass(frozen=True)
class AttemptRecord:
    run: WorkflowStepRun
    result: ArtifactVersion | None


@dataclass(frozen=True)
class StepExecution:
    step: WorkflowStep
    phase: str
    latest_status: str | None
    attempts: list[AttemptRecord]


@dataclass(frozen=True)
class ExecutionView:
    instance: WorkflowInstance
    project_title: str
    idea_title: str
    definition: WorkflowDefinition
    progress_completed: int
    progress_total: int
    current_step_id: UUID | None
    steps: list[StepExecution]


@dataclass(frozen=True)
class WorkspaceInstanceRow:
    instance: WorkflowInstance
    project_title: str
    idea_title: str
    definition: WorkflowDefinition


def _sqlstate(exc: BaseException) -> str | None:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        origin = getattr(current, "orig", None)
        if isinstance(origin, BaseException):
            state = getattr(origin, "sqlstate", None)
            if isinstance(state, str):
                return state
            current = origin
            continue
        state = getattr(current, "sqlstate", None)
        if isinstance(state, str):
            return state
        current = current.__cause__ or current.__context__
    return None


def _constraint_name(exc: IntegrityError) -> str | None:
    origin = getattr(exc, "orig", None)
    diag = getattr(origin, "diag", None)
    name = getattr(diag, "constraint_name", None)
    if isinstance(name, str) and name:
        return name
    text = str(origin or "")
    for candidate in (_ACTIVE_INDEX, _ATTEMPT_CONSTRAINT, _IDEMPOTENCY_CONSTRAINT):
        if candidate in text:
            return candidate
    return None


def _write(session: Session, action):
    try:
        with workflow_write(session):
            try:
                return action()
            except IntegrityError as exc:
                if _constraint_name(exc) in {
                    _ACTIVE_INDEX,
                    _ATTEMPT_CONSTRAINT,
                    _IDEMPOTENCY_CONSTRAINT,
                }:
                    raise StepRunConflictError from exc
                raise
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise StepRunLockTimeoutError from exc
        raise


def _runs(session: Session, workspace_id: UUID, instance_id: UUID) -> list[WorkflowStepRun]:
    return list(
        session.scalars(
            select(WorkflowStepRun)
            .where(
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.workflow_instance_id == instance_id,
            )
            .order_by(WorkflowStepRun.workflow_step_id.asc(), WorkflowStepRun.attempt_number.asc())
        ).all()
    )


def _latest_map(runs: list[WorkflowStepRun]) -> dict[UUID, WorkflowStepRun]:
    latest: dict[UUID, WorkflowStepRun] = {}
    for run in runs:
        current = latest.get(run.workflow_step_id)
        if current is None or run.attempt_number >= current.attempt_number:
            latest[run.workflow_step_id] = run
    return latest


def _open_step(
    steps: list[WorkflowStep],
    latest: dict[UUID, WorkflowStepRun],
) -> WorkflowStep | None:
    for step in steps:
        run = latest.get(step.id)
        if run is None or run.status != "succeeded":
            return step
    return None


def _lock_execution(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> tuple[Project, ContentIdea, WorkflowDefinition, WorkflowInstance, list[WorkflowStep]]:
    found = session.execute(
        select(
            WorkflowInstance.project_id,
            WorkflowInstance.content_idea_id,
            WorkflowInstance.workflow_definition_id,
        ).where(
            WorkflowInstance.id == instance_id,
            WorkflowInstance.workspace_id == workspace_id,
        )
    ).first()
    if found is None:
        raise WorkflowInstanceNotFoundError
    project = lock_project(session, workspace_id, found.project_id)
    idea = lock_content_idea(session, workspace_id, project.id, found.content_idea_id)
    definition = lock_workflow_definition(
        session,
        workspace_id,
        found.workflow_definition_id,
    )
    project, idea, instance = lock_instance_chain(session, workspace_id, instance_id)
    if (
        instance.project_id != project.id
        or instance.content_idea_id != idea.id
        or instance.workflow_definition_id != definition.id
    ):
        raise WorkflowInstanceNotFoundError
    steps = list_workflow_steps(session, workspace_id, definition.id)
    run_ids = list(
        session.scalars(
            select(WorkflowStepRun.id)
            .where(
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.workflow_instance_id == instance.id,
            )
            .order_by(WorkflowStepRun.id.asc())
        ).all()
    )
    if run_ids:
        lock_step_runs(session, workspace_id, instance.id, run_ids)
    return project, idea, definition, instance, steps


def _lock_execution_for_cleanup(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> tuple[Project, ContentIdea, WorkflowDefinition, WorkflowInstance, list[WorkflowStep]]:
    """Same lock order as execution, but archived projects and ideas stay locked."""

    found = session.execute(
        select(
            WorkflowInstance.project_id,
            WorkflowInstance.content_idea_id,
            WorkflowInstance.workflow_definition_id,
        ).where(
            WorkflowInstance.id == instance_id,
            WorkflowInstance.workspace_id == workspace_id,
        )
    ).first()
    if found is None:
        raise WorkflowInstanceNotFoundError
    project = lock_project_for_cleanup(session, workspace_id, found.project_id)
    idea = lock_content_idea_for_cleanup(
        session,
        workspace_id,
        project.id,
        found.content_idea_id,
    )
    definition = lock_workflow_definition(
        session,
        workspace_id,
        found.workflow_definition_id,
    )
    project, idea, instance = lock_instance_chain_for_cleanup(
        session, workspace_id, instance_id
    )
    if (
        instance.project_id != project.id
        or instance.content_idea_id != idea.id
        or instance.workflow_definition_id != definition.id
    ):
        raise WorkflowInstanceNotFoundError
    steps = list_workflow_steps(session, workspace_id, definition.id)
    run_ids = list(
        session.scalars(
            select(WorkflowStepRun.id)
            .where(
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.workflow_instance_id == instance.id,
            )
            .order_by(WorkflowStepRun.id.asc())
        ).all()
    )
    if run_ids:
        lock_step_runs(session, workspace_id, instance.id, run_ids)
    return project, idea, definition, instance, steps


def _duration_ms(started: datetime, finished: datetime) -> int:
    millis = int((finished - started).total_seconds() * 1000)
    return max(millis, 0)


def _mark_instance_running(session: Session, instance: WorkflowInstance, when: datetime) -> None:
    if instance.status != "draft":
        return
    result = session.execute(
        update(WorkflowInstance)
        .where(
            WorkflowInstance.id == instance.id,
            WorkflowInstance.status == "draft",
        )
        .values(status="running", started_at=when, updated_at=func.now())
    )
    if result.rowcount != 1:
        raise WorkflowInstanceClosedError
    session.refresh(instance)


def _aggregate_at_db_clock(
    session: Session,
    instance: WorkflowInstance,
    steps: list[WorkflowStep],
) -> None:
    finished = case(
        (WorkflowInstance.started_at.is_(None), func.clock_timestamp()),
        else_=func.greatest(func.clock_timestamp(), WorkflowInstance.started_at),
    )
    if instance.status in _CLOSED_INSTANCE:
        return
    latest = _latest_map(_runs(session, instance.workspace_id, instance.id))
    if any(run.status in _ACTIVE for run in latest.values()):
        return
    if any(run.status == "failed" for run in latest.values()):
        if instance.status != "running":
            return
        result = session.execute(
            update(WorkflowInstance)
            .where(
                WorkflowInstance.id == instance.id,
                WorkflowInstance.status == "running",
            )
            .values(status="failed", finished_at=finished, updated_at=func.now())
        )
        if result.rowcount == 1:
            session.refresh(instance)
        return
    if steps and all(
        (found := latest.get(step.id)) is not None and found.status == "succeeded" for step in steps
    ):
        if instance.status != "running":
            return
        result = session.execute(
            update(WorkflowInstance)
            .where(
                WorkflowInstance.id == instance.id,
                WorkflowInstance.status == "running",
            )
            .values(status="succeeded", finished_at=finished, updated_at=func.now())
        )
        if result.rowcount == 1:
            session.refresh(instance)


def _aggregate(
    session: Session,
    instance: WorkflowInstance,
    steps: list[WorkflowStep],
    when: datetime,
) -> None:
    if instance.status in _CLOSED_INSTANCE:
        return
    latest = _latest_map(_runs(session, instance.workspace_id, instance.id))
    if any(run.status in _ACTIVE for run in latest.values()):
        return
    if any(run.status == "failed" for run in latest.values()):
        if instance.status != "running":
            return
        result = session.execute(
            update(WorkflowInstance)
            .where(
                WorkflowInstance.id == instance.id,
                WorkflowInstance.status == "running",
            )
            .values(status="failed", finished_at=when, updated_at=func.now())
        )
        if result.rowcount == 1:
            session.refresh(instance)
        return
    if steps and all(
        (found := latest.get(step.id)) is not None and found.status == "succeeded" for step in steps
    ):
        if instance.status != "running":
            return
        result = session.execute(
            update(WorkflowInstance)
            .where(
                WorkflowInstance.id == instance.id,
                WorkflowInstance.status == "running",
            )
            .values(status="succeeded", finished_at=when, updated_at=func.now())
        )
        if result.rowcount == 1:
            session.refresh(instance)


def _reject_secret(message: str) -> None:
    if _SECRET.search(message):
        raise StepRunMessageError


def claim_step_run(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    payload: StepRunClaim,
) -> WorkflowStepRun:
    def _action() -> WorkflowStepRun:
        _project, _idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        latest = _latest_map(_runs(session, workspace_id, instance.id))
        current = _open_step(steps, latest)
        if current is None:
            raise StepRunNotClaimableError
        if payload.workflow_step_id is not None and payload.workflow_step_id != current.id:
            raise StepRunNotReadyError
        existing = latest.get(current.id)
        if existing is not None and existing.status in _ACTIVE:
            if existing.idempotency_key == payload.idempotency_key:
                return existing
            raise StepRunActiveError
        if existing is not None and existing.status in {"failed", "cancelled", "succeeded"}:
            raise StepRunNotClaimableError
        when = datetime.now(UTC)
        run = WorkflowStepRun(
            workspace_id=workspace_id,
            workflow_instance_id=instance.id,
            workflow_definition_id=instance.workflow_definition_id,
            workflow_step_id=current.id,
            attempt_number=1 if existing is None else existing.attempt_number + 1,
            idempotency_key=payload.idempotency_key,
            status="pending",
            trigger="manual",
            lease_required=lease_required_for(current),
        )
        session.add(run)
        session.flush()
        _mark_instance_running(session, instance, when)
        return run

    return _write(session, _action)


def start_step_run(session: Session, workspace_id: UUID, run_id: UUID) -> StartResult:
    """Start a pending attempt and commit before returning a lease token."""

    _require_read_committed(session)
    instance_id = _instance_id(session, workspace_id, run_id)
    token: str | None = None
    token_hash: str | None = None

    def _action() -> tuple[WorkflowStepRun, LeaseGrant | None]:
        nonlocal token, token_hash
        _project, _idea, _definition, instance, _steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        if not run.lease_required:
            when = datetime.now(UTC)
            result = session.execute(
                update(WorkflowStepRun)
                .where(
                    WorkflowStepRun.id == run.id,
                    WorkflowStepRun.workspace_id == workspace_id,
                    WorkflowStepRun.status == "pending",
                )
                .values(status="running", started_at=when, updated_at=func.now())
            )
            if result.rowcount != 1:
                raise StepRunTransitionError
            session.refresh(run)
            return run, None
        token, token_hash = new_lease_token()
        settings = get_settings()
        started = database_now(session)
        deadline = started + timedelta(seconds=settings.workflow_execution_limit_seconds)
        lease_span = min(
            settings.workflow_lease_ttl_seconds,
            settings.workflow_execution_limit_seconds,
        )
        result = session.execute(
            update(WorkflowStepRun)
            .where(
                WorkflowStepRun.id == run.id,
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.status == "pending",
                WorkflowStepRun.lease_required.is_(True),
                WorkflowStepRun.lease_generation == 0,
            )
            .values(
                status="running",
                started_at=started,
                lease_generation=WorkflowStepRun.lease_generation + 1,
                lease_token_hash=token_hash,
                heartbeat_at=started,
                deadline_at=deadline,
                lease_expires_at=started + timedelta(seconds=lease_span),
                updated_at=func.now(),
            )
        )
        if result.rowcount != 1:
            raise StepRunTransitionError
        session.refresh(run)
        record_lease_event(
            session,
            run,
            event="issued",
            actor=step_actor(session, workspace_id, run.workflow_step_id),
            detail={"instance_id": str(instance.id)},
        )
        if run.lease_expires_at is None or run.deadline_at is None:
            raise StepRunTransitionError
        return run, LeaseGrant(
            generation=run.lease_generation,
            token=token,
            expires_at=run.lease_expires_at,
            deadline_at=run.deadline_at,
            heartbeat_interval_seconds=settings.workflow_heartbeat_interval_seconds,
        )

    try:
        _write(session, _action)
    except OperationalError as exc:
        if _sqlstate(exc) == "40001":
            if not _rollback_confirmed(session):
                raise UncertainCommitError from exc
            raise SerializationConflictError from exc
        raise
    try:
        _commit_write(session)
    except _SerializationFailure:
        if not _rollback_confirmed(session):
            raise UncertainCommitError from None
        raise SerializationConflictError from None
    run = _reload_after_commit(session, workspace_id, run_id)
    if token is None or run.lease_expires_at is None or run.deadline_at is None:
        return StartResult(run, None)
    settings = get_settings()
    return StartResult(
        run,
        LeaseGrant(
            generation=run.lease_generation,
            token=token,
            expires_at=run.lease_expires_at,
            deadline_at=run.deadline_at,
            heartbeat_interval_seconds=settings.workflow_heartbeat_interval_seconds,
        ),
    )


def _lease_write_guard(run: WorkflowStepRun, lease: LeaseProof | None) -> None:
    if not run.lease_required:
        return
    if lease is None:
        raise LeaseRequiredError
    if lease.generation != run.lease_generation or not token_matches(run.lease_token_hash, lease.token):
        raise LeaseLostError


def _lease_conditions(run: WorkflowStepRun, lease: LeaseProof | None):
    conditions = [
        WorkflowStepRun.id == run.id,
        WorkflowStepRun.status == "running",
    ]
    if run.lease_required:
        if lease is None:
            raise LeaseRequiredError
        conditions.extend(
            [
                WorkflowStepRun.lease_required.is_(True),
                WorkflowStepRun.lease_generation == lease.generation,
                WorkflowStepRun.lease_token_hash == hash_for(lease),
                WorkflowStepRun.lease_expires_at > func.clock_timestamp(),
                WorkflowStepRun.deadline_at > func.clock_timestamp(),
            ]
        )
    return conditions


def hash_for(lease: LeaseProof) -> str:
    from app.services.workflow_leases import hash_lease_token

    return hash_lease_token(lease.token)


def _raise_lease_write_miss(session: Session, run: WorkflowStepRun, lease: LeaseProof | None) -> None:
    session.refresh(run)
    if run.status != "running":
        raise StepRunTransitionError
    if run.lease_required:
        if lease is None:
            raise LeaseRequiredError
        if lease.generation != run.lease_generation or not token_matches(run.lease_token_hash, lease.token):
            raise LeaseLostError
        now = database_now(session)
        if run.deadline_at is not None and run.deadline_at <= now:
            raise DeadlineExceededError
        if run.lease_expires_at is not None and run.lease_expires_at <= now:
            raise LeaseExpiredError
    raise LeaseLostError


def succeed_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    payload: StepRunSucceed,
    lease: LeaseProof | None = None,
) -> WorkflowStepRun:
    instance_id = _instance_id(session, workspace_id, run_id)

    def _action() -> WorkflowStepRun:
        project, idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        if run.status != "running" or run.started_at is None:
            raise StepRunTransitionError
        _lease_write_guard(run, lease)
        finished = _finish_at_expr(WorkflowStepRun.started_at) if run.lease_required else None
        when = datetime.now(UTC)
        if when < run.started_at:
            when = run.started_at
        values = {
            "status": "succeeded",
            "updated_at": func.now(),
            **LEASE_CLEAR,
        }
        if run.lease_required:
            values["finished_at"] = finished
            values["duration_ms"] = _duration_ms_expr(WorkflowStepRun.started_at, finished)
        else:
            values["finished_at"] = when
            values["duration_ms"] = _duration_ms(run.started_at, when)
        result = session.execute(
            update(WorkflowStepRun)
            .where(*_lease_conditions(run, lease), WorkflowStepRun.workspace_id == workspace_id)
            .values(**values)
        )
        if result.rowcount != 1:
            _raise_lease_write_miss(session, run, lease)
        session.refresh(run)
        if run.lease_required and run.lease_generation >= 1:
            record_lease_event(
                session,
                run,
                event="released",
                actor=step_actor(session, workspace_id, run.workflow_step_id),
                detail={"instance_id": str(instance.id)},
            )
        if payload.artifact is not None:
            create_artifact_version(
                session,
                workspace_id,
                project_id=project.id,
                content_idea_id=idea.id,
                workflow_instance_id=instance.id,
                producing_step_run_id=run.id,
                payload=payload.artifact,
            )
        _aggregate(session, instance, steps, when if not run.lease_required else run.finished_at or when)
        return run

    return _write(session, _action)


def fail_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    payload: StepRunFail,
    lease: LeaseProof | None = None,
) -> WorkflowStepRun:
    _reject_secret(payload.error_message)
    instance_id = _instance_id(session, workspace_id, run_id)

    def _action() -> WorkflowStepRun:
        _project, _idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        if run.status != "running" or run.started_at is None:
            raise StepRunTransitionError
        _lease_write_guard(run, lease)
        when = datetime.now(UTC)
        if when < run.started_at:
            when = run.started_at
        finished = _finish_at_expr(WorkflowStepRun.started_at)
        values = {
            "status": "failed",
            "error_code": payload.error_code,
            "error_message": payload.error_message,
            "updated_at": func.now(),
            **LEASE_CLEAR,
        }
        if run.lease_required:
            values["finished_at"] = finished
            values["duration_ms"] = _duration_ms_expr(WorkflowStepRun.started_at, finished)
        else:
            values["finished_at"] = when
            values["duration_ms"] = _duration_ms(run.started_at, when)
        result = session.execute(
            update(WorkflowStepRun)
            .where(*_lease_conditions(run, lease), WorkflowStepRun.workspace_id == workspace_id)
            .values(**values)
        )
        if result.rowcount != 1:
            _raise_lease_write_miss(session, run, lease)
        session.refresh(run)
        if run.lease_required and run.lease_generation >= 1:
            record_lease_event(
                session,
                run,
                event="released",
                actor=step_actor(session, workspace_id, run.workflow_step_id),
                detail={"instance_id": str(instance.id)},
            )
        _aggregate(session, instance, steps, when if not run.lease_required else run.finished_at or when)
        return run

    return _write(session, _action)


def _diagnostic_constraint(exc: IntegrityError) -> str | None:
    """Trust only the driver diagnostic. A missing name is not an idempotent hit."""

    origin = getattr(exc, "orig", None)
    diag = getattr(origin, "diag", None)
    name = getattr(diag, "constraint_name", None)
    if isinstance(name, str) and name:
        return name
    return None


def _raise_retry_integrity(exc: IntegrityError) -> NoReturn:
    if _sqlstate(exc) != "23505":
        raise UnknownConstraintError from exc
    name = _diagnostic_constraint(exc)
    if name == _IDEMPOTENCY_CONSTRAINT:
        raise IdempotencyConflict from exc
    if name == _ATTEMPT_CONSTRAINT:
        raise StepRunAttemptConflictError from exc
    if name == _ACTIVE_INDEX:
        raise StepRunActiveConflictError from exc
    raise UnknownConstraintError from exc


def _rollback_confirmed(session: Session) -> bool:
    try:
        if session.in_transaction():
            session.rollback()
        return not session.in_transaction()
    except Exception:
        return False


def _commit_write(session: Session) -> None:
    try:
        session.commit()
    except OperationalError as exc:
        if _sqlstate(exc) == "40001":
            raise _SerializationFailure from exc
        raise UncertainCommitError from exc
    except Exception as exc:
        raise UncertainCommitError from exc


def _end_read(session: Session) -> None:
    """End a read-only transaction. A failed commit never starts a write."""

    try:
        session.commit()
    except Exception as exc:
        _rollback_confirmed(session)
        raise UncertainCommitError from exc


def _commit_read(session: Session, row: WorkflowStepRun) -> WorkflowStepRun:
    """Commit the read, then load the row again in a transaction that is closed.

    The loaded values are copied before the second commit. Returning the row
    with an open read would leave ``get_db()`` holding a new transaction.
    """

    run_id = row.id
    workspace_id = row.workspace_id
    _end_read(session)
    fresh = _load_run(session, workspace_id, run_id)
    session.expunge(fresh)
    _end_read(session)
    return fresh


def _read_isolation(session: Session) -> str:
    value = session.scalar(text("SHOW transaction_isolation"))
    return str(value or "").strip()


def _require_read_committed(session: Session) -> None:
    if not session.in_transaction():
        session.begin()
    if _read_isolation(session) != "read committed":
        raise IsolationLevelUnsupportedError


def _load_run(session: Session, workspace_id: UUID, run_id: UUID) -> WorkflowStepRun:
    row = session.scalar(
        select(WorkflowStepRun).where(
            WorkflowStepRun.id == run_id,
            WorkflowStepRun.workspace_id == workspace_id,
        )
    )
    if row is None:
        raise StepRunNotFoundError
    return row


def _find_attempt_by_key(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    step_id: UUID,
    key: str,
) -> WorkflowStepRun | None:
    return session.scalar(
        select(WorkflowStepRun).where(
            WorkflowStepRun.workspace_id == workspace_id,
            WorkflowStepRun.workflow_instance_id == instance_id,
            WorkflowStepRun.workflow_step_id == step_id,
            WorkflowStepRun.idempotency_key == key,
        )
    )


def _matches_successor(row: WorkflowStepRun, parent: WorkflowStepRun, key: str) -> bool:
    return (
        row.id != parent.id
        and row.workspace_id == parent.workspace_id
        and row.workflow_instance_id == parent.workflow_instance_id
        and row.workflow_step_id == parent.workflow_step_id
        and row.attempt_number == parent.attempt_number + 1
        and row.trigger == "retry"
        and row.idempotency_key == key
    )


def _reopen_failed_instance(session: Session, instance: WorkflowInstance) -> None:
    if instance.status != "failed":
        return
    result = session.execute(
        update(WorkflowInstance)
        .where(
            WorkflowInstance.id == instance.id,
            WorkflowInstance.status == "failed",
            WorkflowInstance.started_at.is_not(None),
        )
        .values(status="running", finished_at=None, updated_at=func.now())
    )
    if result.rowcount != 1:
        raise StepRunTransitionError
    session.refresh(instance)


def _load_committed_replay(session: Session, workspace_id: UUID, run_id: UUID) -> RetryResult:
    if session.in_transaction() and not _rollback_confirmed(session):
        raise UncertainCommitError
    row = _load_run(session, workspace_id, run_id)
    return RetryResult(_commit_read(session, row), created=False)


def _read_back_idempotency(
    session: Session,
    workspace_id: UUID,
    parent_id: UUID,
    key: str,
) -> RetryResult:
    if session.in_transaction() and not _rollback_confirmed(session):
        raise UncertainCommitError
    parent = _load_run(session, workspace_id, parent_id)
    found = _find_attempt_by_key(
        session,
        workspace_id,
        parent.workflow_instance_id,
        parent.workflow_step_id,
        key,
    )
    if found is not None and _matches_successor(found, parent, key):
        return RetryResult(_commit_read(session, found), created=False)
    raise StepRunConflictError


def _retry_locked(
    session: Session,
    workspace_id: UUID,
    parent: WorkflowStepRun,
    key: str,
) -> RetryResult:
    try:
        _project, _idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, parent.workflow_instance_id
        )
    except (WorkflowProjectArchivedError, WorkflowIdeaArchivedError):
        found = _find_attempt_by_key(
            session,
            workspace_id,
            parent.workflow_instance_id,
            parent.workflow_step_id,
            key,
        )
        if found is not None and _matches_successor(found, parent, key):
            raise _ReplayAfterRollback(found.id)
        raise
    found = _find_attempt_by_key(
        session,
        workspace_id,
        parent.workflow_instance_id,
        parent.workflow_step_id,
        key,
    )
    if found is not None:
        if _matches_successor(found, parent, key):
            return RetryResult(found, created=False)
        raise StepRunConflictError
    if instance.status in _CLOSED_INSTANCE:
        raise WorkflowInstanceClosedError
    if instance.status == "draft":
        raise StepRunTransitionError
    run = _locked_run(session, workspace_id, instance.id, parent.id)
    latest = _latest_map(_runs(session, workspace_id, instance.id))
    current = latest.get(run.workflow_step_id)
    if current is None or current.id != run.id or current.status != "failed":
        raise StepRunTransitionError
    open_step = _open_step(steps, latest)
    if open_step is None or open_step.id != run.workflow_step_id:
        raise StepRunNotReadyError
    active_on_step = session.scalar(
        select(func.count())
        .select_from(WorkflowStepRun)
        .where(
            WorkflowStepRun.workspace_id == workspace_id,
            WorkflowStepRun.workflow_instance_id == instance.id,
            WorkflowStepRun.workflow_step_id == run.workflow_step_id,
            WorkflowStepRun.status.in_(tuple(_ACTIVE)),
        )
    )
    if active_on_step:
        raise StepRunTransitionError
    created = WorkflowStepRun(
        workspace_id=workspace_id,
        workflow_instance_id=instance.id,
        workflow_definition_id=instance.workflow_definition_id,
        workflow_step_id=run.workflow_step_id,
        attempt_number=run.attempt_number + 1,
        idempotency_key=key,
        status="pending",
        trigger="retry",
        lease_required=lease_required_for(open_step),
    )
    session.add(created)
    session.flush()
    _reopen_failed_instance(session, instance)
    return RetryResult(created, created=True)


def _retry_write_once(session: Session, workspace_id: UUID, run_id: UUID, key: str) -> RetryResult:
    _require_read_committed(session)
    parent = _load_run(session, workspace_id, run_id)
    try:
        with workflow_write(session):
            try:
                result = _retry_locked(session, workspace_id, parent, key)
            except IntegrityError as exc:
                _raise_retry_integrity(exc)
    except _ReplayAfterRollback as mark:
        return _load_committed_replay(session, workspace_id, mark.run_id)
    except OperationalError as exc:
        state = _sqlstate(exc)
        if state == _LOCK_TIMEOUT:
            raise StepRunLockTimeoutError from exc
        if state == "40001":
            raise _SerializationFailure from exc
        raise UncertainCommitError from exc
    run_id_created = result.run.id
    created = result.created
    _commit_write(session)
    return RetryResult(_reload_after_commit(session, workspace_id, run_id_created), created=created)


def _reload_after_commit(session: Session, workspace_id: UUID, run_id: UUID) -> WorkflowStepRun:
    """Load the committed row and close that read before the caller returns.

    The business write is already committed. A failed reload rolls the read
    back and raises, and it does not insert another attempt.
    """

    try:
        row = _load_run(session, workspace_id, run_id)
        session.expunge(row)
        _end_read(session)
    except UncertainCommitError:
        raise
    except Exception as exc:
        _rollback_confirmed(session)
        raise UncertainCommitError from exc
    return row


def retry_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    payload: StepRunRetry,
) -> RetryResult:
    """Replay a direct successor or insert the next manual attempt.

    The write and its commit finish before this function returns. A confirmed
    serialization failure retries that same key once. An uncertain commit does
    not. Only the idempotency unique constraint may be read back, and only in
    a transaction started after the failed one has rolled back.
    """

    parent = _load_run(session, workspace_id, run_id)
    key = payload.idempotency_key
    existing = _find_attempt_by_key(
        session,
        workspace_id,
        parent.workflow_instance_id,
        parent.workflow_step_id,
        key,
    )
    if existing is not None:
        if _matches_successor(existing, parent, key):
            return RetryResult(_commit_read(session, existing), created=False)
        raise StepRunConflictError
    serialized = False
    while True:
        try:
            return _retry_write_once(session, workspace_id, parent.id, key)
        except IdempotencyConflict:
            return _read_back_idempotency(session, workspace_id, parent.id, key)
        except _SerializationFailure:
            if not _rollback_confirmed(session):
                raise UncertainCommitError
            if serialized:
                raise SerializationConflictError
            serialized = True


def _finish_at_expr(started_column):
    """Database finish time that never precedes a stored started_at."""

    return case(
        (started_column.is_(None), func.clock_timestamp()),
        else_=func.greatest(func.clock_timestamp(), started_column),
    )


def _duration_ms_expr(started_column, finished_expr):
    return case(
        (started_column.is_(None), None),
        else_=cast(
            func.greatest(
                0,
                func.floor(func.extract("epoch", finished_expr - started_column) * 1000),
            ),
            BigInteger,
        ),
    )


def _reload_instance_after_commit(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> WorkflowInstance:
    """Load the committed instance and close that read before returning."""

    try:
        row = session.scalar(
            select(WorkflowInstance).where(
                WorkflowInstance.id == instance_id,
                WorkflowInstance.workspace_id == workspace_id,
            )
        )
        if row is None:
            raise WorkflowInstanceNotFoundError
        session.expunge(row)
        _end_read(session)
    except (UncertainCommitError, WorkflowInstanceNotFoundError):
        raise
    except Exception as exc:
        _rollback_confirmed(session)
        raise UncertainCommitError from exc
    return row


def cancel_workflow_instance(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> WorkflowInstance:
    """Cancel a draft or running instance and every active attempt.

    Already-cancelled instances return as a read. Succeeded and failed
    instances are rejected. Zero active attempts is allowed. The write is
    committed before this function returns, so the HTTP response never
    reports a cancel that the database did not keep.
    """

    _cancel_locked(session, workspace_id, instance_id)
    try:
        _commit_write(session)
    except _SerializationFailure:
        if not _rollback_confirmed(session):
            raise UncertainCommitError from None
        raise SerializationConflictError from None
    except UncertainCommitError:
        _rollback_confirmed(session)
        raise
    return _reload_instance_after_commit(session, workspace_id, instance_id)


def _cancel_locked(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> WorkflowInstance:
    def _action() -> WorkflowInstance:
        _project, _idea, _definition, instance, _steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status == "cancelled":
            return instance
        if instance.status not in _CANCELABLE_INSTANCE:
            raise WorkflowInstanceClosedError
        finished = _finish_at_expr(WorkflowStepRun.started_at)
        leased = list(
            session.scalars(
                select(WorkflowStepRun).where(
                    WorkflowStepRun.workspace_id == workspace_id,
                    WorkflowStepRun.workflow_instance_id == instance.id,
                    WorkflowStepRun.status == "running",
                    WorkflowStepRun.lease_required.is_(True),
                    WorkflowStepRun.lease_generation >= 1,
                )
            ).all()
        )
        session.execute(
            update(WorkflowStepRun)
            .where(
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.workflow_instance_id == instance.id,
                WorkflowStepRun.status.in_(tuple(_ACTIVE)),
            )
            .values(
                status="cancelled",
                finished_at=finished,
                duration_ms=_duration_ms_expr(WorkflowStepRun.started_at, finished),
                error_code=_USER_CANCEL,
                updated_at=func.now(),
                **LEASE_CLEAR,
            )
        )
        for row in leased:
            session.refresh(row)
            record_lease_event(
                session,
                row,
                event="released",
                actor=step_actor(session, workspace_id, row.workflow_step_id),
                detail={"instance_id": str(instance.id), "error_code": _USER_CANCEL},
            )
        instance_finished = _finish_at_expr(WorkflowInstance.started_at)
        result = session.execute(
            update(WorkflowInstance)
            .where(
                WorkflowInstance.id == instance.id,
                WorkflowInstance.workspace_id == workspace_id,
                WorkflowInstance.status.in_(tuple(_CANCELABLE_INSTANCE)),
            )
            .values(
                status="cancelled",
                finished_at=instance_finished,
                updated_at=func.now(),
            )
        )
        if result.rowcount != 1:
            raise WorkflowInstanceClosedError
        session.refresh(instance)
        return instance

    return _write(session, _action)


def _recover_locked(
    session: Session,
    workspace_id: UUID,
    parent: WorkflowStepRun,
    key: str,
) -> RecoverResult:
    try:
        _project, _idea, _definition, instance, steps = _lock_execution(
            session, workspace_id, parent.workflow_instance_id
        )
    except (WorkflowProjectArchivedError, WorkflowIdeaArchivedError):
        found = _find_attempt_by_key(
            session,
            workspace_id,
            parent.workflow_instance_id,
            parent.workflow_step_id,
            key,
        )
        if found is not None and _matches_successor(found, parent, key):
            raise _ReplayAfterRollback(found.id)
        raise
    found = _find_attempt_by_key(
        session,
        workspace_id,
        parent.workflow_instance_id,
        parent.workflow_step_id,
        key,
    )
    if found is not None:
        if _matches_successor(found, parent, key):
            return RecoverResult(found, created=False)
        raise StepRunConflictError
    if instance.status in _RECOVER_CLOSED_INSTANCE:
        raise WorkflowInstanceClosedError
    run = _locked_run(session, workspace_id, instance.id, parent.id)
    latest = _latest_map(_runs(session, workspace_id, instance.id))
    current = latest.get(run.workflow_step_id)
    if current is None or current.id != run.id or current.status != "running":
        raise StepRunTransitionError
    if run.started_at is None:
        raise StepRunTransitionError
    finished = _finish_at_expr(WorkflowStepRun.started_at)
    closed = session.execute(
        update(WorkflowStepRun)
        .where(
            WorkflowStepRun.id == run.id,
            WorkflowStepRun.workspace_id == workspace_id,
            WorkflowStepRun.status == "running",
        )
        .values(
            status="failed",
            finished_at=finished,
            duration_ms=_duration_ms_expr(WorkflowStepRun.started_at, finished),
            error_code=_MANUAL_RECOVERY,
            error_message=_MANUAL_RECOVERY_MESSAGE,
            updated_at=func.now(),
            **LEASE_CLEAR,
        )
    )
    if closed.rowcount != 1:
        raise StepRunTransitionError
    session.refresh(run)
    if run.lease_required and run.lease_generation >= 1:
        record_lease_event(
            session,
            run,
            event="released",
            actor=step_actor(session, workspace_id, run.workflow_step_id),
            detail={"instance_id": str(instance.id), "error_code": _MANUAL_RECOVERY},
        )
    step = next(item for item in steps if item.id == run.workflow_step_id)
    required = lease_required_for(step)
    token = None
    token_hash = None
    settings = get_settings()
    started = database_now(session)
    created = WorkflowStepRun(
        workspace_id=workspace_id,
        workflow_instance_id=instance.id,
        workflow_definition_id=instance.workflow_definition_id,
        workflow_step_id=run.workflow_step_id,
        attempt_number=run.attempt_number + 1,
        idempotency_key=key,
        status="running",
        trigger="retry",
        started_at=started,
        lease_required=required,
    )
    if required:
        token, token_hash = new_lease_token()
        created.lease_generation = 1
        created.lease_token_hash = token_hash
        created.heartbeat_at = started
        created.deadline_at = started + timedelta(seconds=settings.workflow_execution_limit_seconds)
        created.lease_expires_at = started + timedelta(
            seconds=min(
                settings.workflow_lease_ttl_seconds,
                settings.workflow_execution_limit_seconds,
            )
        )
    session.add(created)
    session.flush()
    grant = None
    if required and token is not None:
        session.refresh(created)
        record_lease_event(
            session,
            created,
            event="issued",
            actor=step_actor(session, workspace_id, created.workflow_step_id),
            detail={"instance_id": str(instance.id)},
        )
        if created.lease_expires_at is None or created.deadline_at is None:
            raise StepRunTransitionError
        grant = LeaseGrant(
            generation=created.lease_generation,
            token=token,
            expires_at=created.lease_expires_at,
            deadline_at=created.deadline_at,
            heartbeat_interval_seconds=settings.workflow_heartbeat_interval_seconds,
        )
    _aggregate(session, instance, steps, datetime.now(UTC))
    if instance.status != "running":
        raise StepRunTransitionError
    return RecoverResult(created, created=True, lease=grant)


def _recover_write_once(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    key: str,
) -> RecoverResult:
    _require_read_committed(session)
    parent = _load_run(session, workspace_id, run_id)
    try:
        with workflow_write(session):
            try:
                result = _recover_locked(session, workspace_id, parent, key)
            except IntegrityError as exc:
                _raise_retry_integrity(exc)
    except _ReplayAfterRollback as mark:
        replay = _load_committed_replay(session, workspace_id, mark.run_id)
        return RecoverResult(replay.run, created=False)
    except OperationalError as exc:
        state = _sqlstate(exc)
        if state == _LOCK_TIMEOUT:
            raise StepRunLockTimeoutError from exc
        if state == "40001":
            raise _SerializationFailure from exc
        raise UncertainCommitError from exc
    run_id_created = result.run.id
    created = result.created
    lease = result.lease
    _commit_write(session)
    reloaded = _reload_after_commit(session, workspace_id, run_id_created)
    if lease is not None and (
        reloaded.lease_expires_at is None or reloaded.deadline_at is None
    ):
        raise UncertainCommitError
    if lease is not None:
        lease = LeaseGrant(
            generation=reloaded.lease_generation,
            token=lease.token,
            expires_at=reloaded.lease_expires_at,
            deadline_at=reloaded.deadline_at,
            heartbeat_interval_seconds=lease.heartbeat_interval_seconds,
        )
    return RecoverResult(reloaded, created=created, lease=lease)


def recover_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    payload: StepRunRecover,
) -> RecoverResult:
    """Abandon a running attempt and open the next with a new idempotency key.

    Key adjudication happens before any state change. Same-key direct successors
    replay with HTTP 200 even after the successor leaves ``running``.
    """

    if payload.confirm_not_running is not True:
        raise RecoveryNotConfirmedError
    parent = _load_run(session, workspace_id, run_id)
    key = payload.idempotency_key
    existing = _find_attempt_by_key(
        session,
        workspace_id,
        parent.workflow_instance_id,
        parent.workflow_step_id,
        key,
    )
    if existing is not None:
        if _matches_successor(existing, parent, key):
            return RecoverResult(_commit_read(session, existing), created=False, lease=None)
        raise StepRunConflictError
    serialized = False
    while True:
        try:
            return _recover_write_once(session, workspace_id, parent.id, key)
        except IdempotencyConflict:
            replay = _read_back_idempotency(session, workspace_id, parent.id, key)
            return RecoverResult(replay.run, created=False)
        except _SerializationFailure:
            if not _rollback_confirmed(session):
                raise UncertainCommitError
            if serialized:
                raise SerializationConflictError
            serialized = True


def heartbeat_step_run(
    session: Session,
    workspace_id: UUID,
    run_id: UUID,
    lease: LeaseProof | None,
) -> WorkflowStepRun:
    """Renew a live lease. The write commits before this function returns."""

    _require_read_committed(session)
    instance_id = _instance_id(session, workspace_id, run_id)

    def _action() -> WorkflowStepRun:
        _project, _idea, _definition, instance, _steps = _lock_execution(
            session, workspace_id, instance_id
        )
        if instance.status in _CLOSED_INSTANCE:
            raise WorkflowInstanceClosedError
        run = _locked_run(session, workspace_id, instance.id, run_id)
        if run.status != "running":
            raise StepRunTransitionError
        if not run.lease_required:
            raise LeaseNotRequiredError
        _lease_write_guard(run, lease)
        settings = get_settings()
        renewed = func.least(
            func.clock_timestamp()
            + func.make_interval(0, 0, 0, 0, 0, 0, settings.workflow_lease_ttl_seconds),
            WorkflowStepRun.deadline_at,
        )
        result = session.execute(
            update(WorkflowStepRun)
            .where(*_lease_conditions(run, lease), WorkflowStepRun.workspace_id == workspace_id)
            .values(
                lease_expires_at=renewed,
                heartbeat_at=func.clock_timestamp(),
                updated_at=func.now(),
            )
        )
        if result.rowcount != 1:
            _raise_lease_write_miss(session, run, lease)
        session.refresh(run)
        return run

    try:
        _write(session, _action)
    except OperationalError as exc:
        if _sqlstate(exc) == "40001":
            if not _rollback_confirmed(session):
                raise UncertainCommitError from exc
            raise SerializationConflictError from exc
        raise
    try:
        _commit_write(session)
    except _SerializationFailure:
        if not _rollback_confirmed(session):
            raise UncertainCommitError from None
        raise SerializationConflictError from None
    return _reload_after_commit(session, workspace_id, run_id)


def reclaim_expired_run(session: Session, workspace_id: UUID, run_id: UUID) -> str:
    """Fail one expired lease. Returns reclaimed, skipped, or missing."""

    _require_read_committed(session)
    instance_id = session.scalar(
        select(WorkflowStepRun.workflow_instance_id).where(
            WorkflowStepRun.id == run_id,
            WorkflowStepRun.workspace_id == workspace_id,
        )
    )
    if instance_id is None:
        return "missing"

    def _action() -> str:
        _project, _idea, _definition, instance, steps = _lock_execution_for_cleanup(
            session, workspace_id, instance_id
        )
        run = _locked_run(session, workspace_id, instance.id, run_id)
        now = database_now(session)
        expired = run.lease_expires_at is not None and run.lease_expires_at <= now
        overdue = run.deadline_at is not None and run.deadline_at <= now
        if run.status != "running" or not run.lease_required or not (expired or overdue):
            return "skipped"
        finished = _finish_at_expr(WorkflowStepRun.started_at)
        reason = _EXECUTION_TIMEOUT if overdue else _WORKER_LOST
        message = _EXECUTION_TIMEOUT_MESSAGE if overdue else _WORKER_LOST_MESSAGE
        event = "deadline_exceeded" if overdue else "expired"
        previous_expiry = run.lease_expires_at
        previous_deadline = run.deadline_at
        generation = run.lease_generation
        result = session.execute(
            update(WorkflowStepRun)
            .where(
                WorkflowStepRun.id == run.id,
                WorkflowStepRun.workspace_id == workspace_id,
                WorkflowStepRun.status == "running",
                WorkflowStepRun.lease_required.is_(True),
                (WorkflowStepRun.lease_expires_at <= func.clock_timestamp())
                | (WorkflowStepRun.deadline_at <= func.clock_timestamp()),
            )
            .values(
                status="failed",
                finished_at=finished,
                duration_ms=_duration_ms_expr(WorkflowStepRun.started_at, finished),
                error_code=reason,
                error_message=message,
                updated_at=func.now(),
                **LEASE_CLEAR,
            )
        )
        if result.rowcount != 1:
            return "skipped"
        session.refresh(run)
        if instance.status == "running":
            _aggregate_at_db_clock(session, instance, steps)
        record_lease_event(
            session,
            run,
            event=event,
            actor="reaper",
            detail={
                "error_code": reason,
                "lease_expires_at": None if previous_expiry is None else previous_expiry.isoformat(),
                "deadline_at": None if previous_deadline is None else previous_deadline.isoformat(),
                "instance_id": str(instance.id),
            },
        )
        run.lease_generation = generation
        return "reclaimed"

    try:
        outcome = _write(session, _action)
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise StepRunLockTimeoutError from exc
        raise
    try:
        _commit_write(session)
    except _SerializationFailure:
        if not _rollback_confirmed(session):
            raise UncertainCommitError from None
        raise SerializationConflictError from None
    return outcome


def get_execution(session: Session, workspace_id: UUID, instance_id: UUID) -> ExecutionView:
    located = session.execute(
        select(WorkflowInstance, Project.title, ContentIdea.title, WorkflowDefinition)
        .join(
            Project,
            (Project.id == WorkflowInstance.project_id)
            & (Project.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            ContentIdea,
            (ContentIdea.id == WorkflowInstance.content_idea_id)
            & (ContentIdea.project_id == WorkflowInstance.project_id)
            & (ContentIdea.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            WorkflowDefinition,
            (WorkflowDefinition.id == WorkflowInstance.workflow_definition_id)
            & (WorkflowDefinition.workspace_id == WorkflowInstance.workspace_id),
        )
        .where(
            WorkflowInstance.id == instance_id,
            WorkflowInstance.workspace_id == workspace_id,
        )
    ).first()
    if located is None:
        raise WorkflowInstanceNotFoundError
    instance, project_title, idea_title, definition = located
    steps = list_workflow_steps(session, workspace_id, definition.id)
    runs = _runs(session, workspace_id, instance.id)
    artifacts = _results_by_run(session, workspace_id, [run.id for run in runs])
    latest = _latest_map(runs)
    current = None if instance.status in _CLOSED_INSTANCE else _open_step(steps, latest)
    grouped: dict[UUID, list[WorkflowStepRun]] = {}
    for run in runs:
        grouped.setdefault(run.workflow_step_id, []).append(run)
    views: list[StepExecution] = []
    completed = 0
    for step in steps:
        step_runs = grouped.get(step.id, [])
        latest_run = latest.get(step.id)
        if latest_run is not None and latest_run.status == "succeeded":
            completed += 1
        views.append(
            StepExecution(
                step=step,
                phase=_phase(instance.status, step.id, current, latest_run),
                latest_status=None if latest_run is None else latest_run.status,
                attempts=[
                    AttemptRecord(run=run, result=artifacts.get(run.id)) for run in step_runs
                ],
            )
        )
    return ExecutionView(
        instance=instance,
        project_title=project_title,
        idea_title=idea_title,
        definition=definition,
        progress_completed=completed,
        progress_total=len(steps),
        current_step_id=None if current is None else current.id,
        steps=views,
    )


def list_workspace_instances(
    session: Session,
    workspace_id: UUID,
    *,
    page: int,
    page_size: int,
    status: str | None,
) -> tuple[list[WorkspaceInstanceRow], int]:
    filters = [WorkflowInstance.workspace_id == workspace_id]
    if status is not None:
        filters.append(WorkflowInstance.status == status)
    total = session.scalar(
        select(func.count()).select_from(WorkflowInstance).where(*filters)
    ) or 0
    rows = session.execute(
        select(WorkflowInstance, Project.title, ContentIdea.title, WorkflowDefinition)
        .join(
            Project,
            (Project.id == WorkflowInstance.project_id)
            & (Project.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            ContentIdea,
            (ContentIdea.id == WorkflowInstance.content_idea_id)
            & (ContentIdea.workspace_id == WorkflowInstance.workspace_id),
        )
        .join(
            WorkflowDefinition,
            (WorkflowDefinition.id == WorkflowInstance.workflow_definition_id)
            & (WorkflowDefinition.workspace_id == WorkflowInstance.workspace_id),
        )
        .where(*filters)
        .order_by(WorkflowInstance.created_at.desc(), WorkflowInstance.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return [
        WorkspaceInstanceRow(
            instance=instance,
            project_title=project_title,
            idea_title=idea_title,
            definition=definition,
        )
        for instance, project_title, idea_title, definition in rows
    ], total


def _phase(
    instance_status: str,
    step_id: UUID,
    current: WorkflowStep | None,
    latest: WorkflowStepRun | None,
) -> str:
    if instance_status in _CLOSED_INSTANCE and (latest is None or latest.status == "succeeded"):
        return "closed" if latest is None else "done"
    if latest is not None and latest.status == "succeeded":
        return "done"
    if current is None or step_id != current.id:
        return "waiting"
    if latest is None:
        return "claim"
    if latest.status == "pending":
        return "start"
    if latest.status == "running":
        return "finish"
    if latest.status == "failed":
        return "blocked"
    return "waiting"


def _results_by_run(
    session: Session,
    workspace_id: UUID,
    run_ids: list[UUID],
) -> dict[UUID, ArtifactVersion]:
    if not run_ids:
        return {}
    rows = session.scalars(
        select(ArtifactVersion)
        .where(
            ArtifactVersion.workspace_id == workspace_id,
            ArtifactVersion.producing_step_run_id.in_(run_ids),
        )
        .order_by(ArtifactVersion.version.asc())
    ).all()
    found: dict[UUID, ArtifactVersion] = {}
    for row in rows:
        if row.producing_step_run_id is not None:
            found[row.producing_step_run_id] = row
    return found


def _instance_id(session: Session, workspace_id: UUID, run_id: UUID) -> UUID:
    instance_id = session.scalar(
        select(WorkflowStepRun.workflow_instance_id).where(
            WorkflowStepRun.id == run_id,
            WorkflowStepRun.workspace_id == workspace_id,
        )
    )
    if instance_id is None:
        raise StepRunNotFoundError
    return instance_id


def _locked_run(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    run_id: UUID,
) -> WorkflowStepRun:
    locked = lock_step_runs(session, workspace_id, instance_id, [run_id])
    if len(locked) != 1 or locked[0].id != run_id:
        raise StepRunNotFoundError
    return locked[0]
