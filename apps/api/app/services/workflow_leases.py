"""Lease tokens, runtime settings, and audit rows for step execution."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import WorkflowStep, WorkflowStepRun, WorkflowStepRunLeaseEvent

LEASE_CLEAR = {
    "lease_token_hash": None,
    "lease_expires_at": None,
    "heartbeat_at": None,
    "deadline_at": None,
}

_MAX_MISSED_HEARTBEATS = 2


class LeaseConfigurationError(Exception):
    """Lease timing or the reaper switch cannot support lease mode."""


class LeaseRequiredError(Exception):
    pass


class LeaseNotRequiredError(Exception):
    pass


class LeaseLostError(Exception):
    pass


class LeaseExpiredError(Exception):
    pass


class DeadlineExceededError(Exception):
    pass


@dataclass(frozen=True)
class LeaseGrant:
    generation: int
    token: str
    expires_at: datetime
    deadline_at: datetime
    heartbeat_interval_seconds: int


@dataclass(frozen=True)
class LeaseProof:
    generation: int
    token: str


def hash_lease_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_lease_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_lease_token(token)


def token_matches(stored_hash: str | None, token: str) -> bool:
    if stored_hash is None:
        return False
    return hmac.compare_digest(stored_hash, hash_lease_token(token))


def lease_settings_error(settings: Settings | None = None) -> str | None:
    current = settings or get_settings()
    ttl = current.workflow_lease_ttl_seconds
    heartbeat = current.workflow_heartbeat_interval_seconds
    scan = current.workflow_reaper_interval_seconds
    margin = current.workflow_lease_margin_seconds
    limit = current.workflow_execution_limit_seconds
    if not 30 <= ttl <= 3600:
        return "lease ttl is outside 30..3600 seconds"
    if not 5 <= heartbeat <= 600:
        return "heartbeat interval is outside 5..600 seconds"
    if not 5 <= scan <= 300:
        return "reaper interval is outside 5..300 seconds"
    if not 1 <= margin <= 300:
        return "lease margin is outside 1..300 seconds"
    if not 60 <= limit <= 86400:
        return "execution limit is outside 60..86400 seconds"
    needed = (_MAX_MISSED_HEARTBEATS + 1) * heartbeat + scan + margin
    if ttl < needed:
        return "lease ttl is shorter than the heartbeat loss budget"
    if limit < ttl:
        return "execution limit is shorter than the lease ttl"
    return None


def require_lease_runtime(settings: Settings | None = None) -> None:
    """Refuse to issue leases unless the reaper can reclaim them."""

    current = settings or get_settings()
    if not current.workflow_lease_mode_enabled:
        return
    if not current.workflow_reaper_enabled:
        raise LeaseConfigurationError("lease mode requires the reaper")
    problem = lease_settings_error(current)
    if problem is not None:
        raise LeaseConfigurationError(problem)


def lease_required_for(step: WorkflowStep) -> bool:
    settings = get_settings()
    if not settings.workflow_lease_mode_enabled:
        return False
    if step.executor_kind not in {"agent", "system"}:
        return False
    require_lease_runtime(settings)
    return True


def record_lease_event(
    session: Session,
    run: WorkflowStepRun,
    *,
    event: str,
    actor: str,
    detail: dict | None = None,
) -> None:
    session.add(
        WorkflowStepRunLeaseEvent(
            workspace_id=run.workspace_id,
            workflow_step_run_id=run.id,
            lease_generation=run.lease_generation,
            event=event,
            actor=actor,
            detail=detail or {},
        )
    )
    session.flush()


def step_actor(session: Session, workspace_id: UUID, step_id: UUID) -> str:
    kind = session.scalar(
        select(WorkflowStep.executor_kind).where(
            WorkflowStep.id == step_id,
            WorkflowStep.workspace_id == workspace_id,
        )
    )
    if kind in {"manual", "agent", "system"}:
        return kind
    return "manual"


def database_now(session: Session) -> datetime:
    value = session.scalar(select(func.clock_timestamp()))
    if not isinstance(value, datetime):
        raise RuntimeError("database clock did not return a timestamp")
    return value
