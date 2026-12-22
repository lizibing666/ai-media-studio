"""Read-only reaper status. The health check stays a liveness response."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.services.workflow_reaper import RoundOutcome, current_reaper

router = APIRouter(tags=["workflow-reaper"])


class ReaperStatusResponse(BaseModel):
    state: str
    started_at: datetime | None
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    last_reclaimed_count: int
    last_candidate_count: int
    last_failed_count: int
    last_round_outcome: RoundOutcome | None
    lock_busy_count: int
    alert: bool


@router.get("/workflow-reaper", response_model=ReaperStatusResponse)
def read_reaper_status() -> ReaperStatusResponse:
    reaper = current_reaper()
    if reaper is None:
        return ReaperStatusResponse(
            state="disabled",
            started_at=None,
            last_attempt_at=None,
            last_success_at=None,
            last_error=None,
            last_reclaimed_count=0,
            last_candidate_count=0,
            last_failed_count=0,
            last_round_outcome=None,
            lock_busy_count=0,
            alert=False,
        )
    status = reaper.snapshot()
    return ReaperStatusResponse(
        state=status.state,
        started_at=status.started_at,
        last_attempt_at=status.last_attempt_at,
        last_success_at=status.last_success_at,
        last_error=status.last_error,
        last_reclaimed_count=status.last_reclaimed_count,
        last_candidate_count=status.last_candidate_count,
        last_failed_count=status.last_failed_count,
        last_round_outcome=status.last_round_outcome,
        lock_busy_count=status.lock_busy_count,
        alert=status.alert,
    )
