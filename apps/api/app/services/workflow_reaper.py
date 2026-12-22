"""In-process lease reaper. Disabled unless configuration explicitly enables it."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.orm import sessionmaker

from app.bootstrap.local_workspace import find_local_workspace
from app.core.config import Settings, get_settings
from app.services.workflow_leases import lease_settings_error
from app.services.workflow_step_runs import (
    StepRunLockTimeoutError,
    reclaim_expired_run,
)

logger = logging.getLogger(__name__)

ADVISORY_LOCK_KEY = 805202605
_BATCH = 50
RoundOutcome = Literal["success", "no_candidates", "partial_failure", "total_failure", "round_error"]


@dataclass(frozen=True)
class _BatchResult:
    candidates: int = 0
    reclaimed: int = 0
    failed: int = 0


@dataclass
class ReaperStatus:
    state: str = "disabled"
    started_at: datetime | None = None
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    last_reclaimed_count: int = 0
    last_candidate_count: int = 0
    last_failed_count: int = 0
    last_round_outcome: RoundOutcome | None = None
    lock_busy_count: int = 0
    alert: bool = False


@dataclass
class WorkflowReaper:
    engine: Engine
    session_factory: sessionmaker | None = None
    settings: Settings = field(default_factory=get_settings)
    status: ReaperStatus = field(default_factory=ReaperStatus)
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _deferred: set[UUID] = field(default_factory=set)

    def start(self) -> None:
        problem = lease_settings_error(self.settings)
        if problem is not None:
            self.status.state = "config_invalid"
            self.status.last_error = problem
            logger.error("workflow reaper not started: %s", problem)
            return
        self.status.state = "running"
        self.status.started_at = datetime.now(UTC)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="workflow-reaper", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.status.state = "stopping"
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=self.settings.workflow_reaper_interval_seconds + 5)
        self._thread = None
        self.status.state = "disabled"

    def snapshot(self) -> ReaperStatus:
        self._refresh_alert()
        return self.status

    def run_once(self) -> int:
        """Reclaim one batch. Used by the loop and by tests."""

        self.status.last_attempt_at = datetime.now(UTC)
        connection = None
        acquired = False
        try:
            connection = self.engine.connect().execution_options(isolation_level="AUTOCOMMIT")
            acquired = bool(
                connection.execute(
                    text("SELECT pg_try_advisory_lock(:key)"),
                    {"key": ADVISORY_LOCK_KEY},
                ).scalar()
            )
            if not acquired:
                self.status.lock_busy_count += 1
                return 0
            batch = self._reclaim_batch()
            self.status.last_candidate_count = batch.candidates
            self.status.last_reclaimed_count = batch.reclaimed
            self.status.last_failed_count = batch.failed
            self.status.last_error = "candidate_reclaim_failed" if batch.failed else None
            if not batch.candidates:
                self.status.last_round_outcome = "no_candidates"
            elif batch.failed == batch.candidates:
                self.status.last_round_outcome = "total_failure"
            elif batch.failed:
                self.status.last_round_outcome = "partial_failure"
            else:
                self.status.last_round_outcome = "success"
            if self.status.last_round_outcome != "total_failure":
                self.status.last_success_at = datetime.now(UTC)
            return batch.reclaimed
        except Exception as exc:
            self.status.last_candidate_count = 0
            self.status.last_reclaimed_count = 0
            self.status.last_failed_count = 0
            self.status.last_round_outcome = "round_error"
            self.status.last_error = type(exc).__name__
            logger.exception("workflow reaper round failed")
            raise
        finally:
            if connection is not None:
                if acquired:
                    self._unlock(connection)
                connection.close()

    def _loop(self) -> None:
        interval = self.settings.workflow_reaper_interval_seconds
        while not self._stop.wait(interval):
            try:
                self.run_once()
            except Exception:
                continue

    def _unlock(self, connection) -> None:
        try:
            released = connection.execute(
                text("SELECT pg_advisory_unlock(:key)"),
                {"key": ADVISORY_LOCK_KEY},
            ).scalar()
        except Exception:
            connection.invalidate()
            return
        if not released:
            connection.invalidate()

    def _reclaim_batch(self) -> _BatchResult:
        factory = self.session_factory or sessionmaker(self.engine)
        session = factory()
        try:
            workspace = find_local_workspace(session)
            if workspace is None:
                session.rollback()
                return _BatchResult()
            workspace_id = workspace.id
            deferred = tuple(self._deferred)
            rows = session.execute(
                text(
                    """
                    SELECT id
                    FROM workflow_step_runs
                    WHERE workspace_id = :workspace_id
                      AND status = 'running'
                      AND lease_required
                      AND (
                        lease_expires_at <= clock_timestamp()
                        OR deadline_at <= clock_timestamp()
                      )
                      AND (CARDINALITY(CAST(:deferred AS uuid[])) = 0 OR id <> ALL(CAST(:deferred AS uuid[])))
                    ORDER BY LEAST(lease_expires_at, deadline_at), id
                    LIMIT :batch
                    """
                ),
                {
                    "workspace_id": workspace_id,
                    "deferred": list(deferred),
                    "batch": _BATCH,
                },
            ).all()
            session.rollback()
        finally:
            session.close()
        reclaimed = failed = 0
        next_deferred: set[UUID] = set()
        for (run_id,) in rows:
            try:
                with factory() as candidate:
                    outcome = reclaim_expired_run(candidate, workspace_id, run_id)
                if outcome == "reclaimed":
                    reclaimed += 1
            except StepRunLockTimeoutError:
                failed += 1
                next_deferred.add(run_id)
                logger.info("workflow reaper lock timeout run_id=%s", run_id)
            except Exception:
                failed += 1
                logger.exception("workflow reaper candidate failed run_id=%s", run_id)
        self._deferred = next_deferred
        return _BatchResult(candidates=len(rows), reclaimed=reclaimed, failed=failed)

    def _refresh_alert(self) -> None:
        if self.status.state != "running":
            self.status.alert = False
            return
        if self.status.last_round_outcome == "total_failure":
            self.status.alert = True
            return
        if self.status.started_at is None:
            self.status.alert = False
            return
        interval = self.settings.workflow_reaper_interval_seconds
        now = datetime.now(UTC)
        if (now - self.status.started_at).total_seconds() < interval * 3:
            self.status.alert = False
            return
        last = self.status.last_success_at or self.status.started_at
        self.status.alert = (now - last).total_seconds() > interval * 3


_reaper: WorkflowReaper | None = None


def current_reaper() -> WorkflowReaper | None:
    return _reaper


def start_reaper(engine: Engine, settings: Settings | None = None) -> WorkflowReaper | None:
    global _reaper
    current = settings or get_settings()
    if current.workflow_lease_mode_enabled and (
        not current.workflow_reaper_enabled or lease_settings_error(current) is not None
    ):
        raise RuntimeError("lease mode requires a valid enabled reaper")
    if not current.workflow_reaper_enabled:
        return None
    reaper = WorkflowReaper(engine=engine, settings=current)
    reaper.start()
    _reaper = reaper
    return reaper


def stop_reaper() -> None:
    global _reaper
    if _reaper is not None:
        _reaper.stop()
        _reaper = None
