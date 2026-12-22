"""Manual workflow step execution routes."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import get_local_workspace
from app.db.session import get_db
from app.models import Workspace
from app.schemas.artifact_version import ArtifactVersionResponse
from app.schemas.workflow_instance import WorkflowInstanceResponse
from app.schemas.workflow_step_run import (
    AttemptView,
    ExecutionResponse,
    StepExecutionView,
    LeaseGrantResponse,
    StepRunClaim,
    StepRunFail,
    StepRunHeartbeat,
    StepRunRecover,
    StepRunResponse,
    StepRunRetry,
    StepRunSucceed,
)
from app.services.artifact_versions import (
    ArtifactChecksumError,
    ArtifactLockTimeoutError,
    ArtifactVersionConflictError,
)
from app.services.workflow_locks import (
    WorkflowDefinitionNotFoundError,
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowInstanceNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
    WorkflowStepRunNotFoundError,
)
from app.services.workflow_leases import (
    DeadlineExceededError,
    LeaseConfigurationError,
    LeaseExpiredError,
    LeaseGrant,
    LeaseLostError,
    LeaseNotRequiredError,
    LeaseProof,
    LeaseRequiredError,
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
    heartbeat_step_run,
    recover_step_run,
    retry_step_run,
    start_step_run,
    succeed_step_run,
)

router = APIRouter(tags=["workflow-step-runs"])


def _not_found(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": code, "message": message})


def _invalid(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": code, "message": message})


def _conflict(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


def _server(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=500, detail={"code": code, "message": message})


def _workspace_id_not_allowed() -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": "workspace_id_not_allowed",
            "message": "workspace_id is taken from the local workspace.",
        },
    )


def _invalid_body_encoding() -> HTTPException:
    return HTTPException(
        status_code=400,
        detail={"code": "invalid_body_encoding", "message": "Request body is not valid UTF-8."},
    )


async def reject_body_workspace_id(request: Request) -> None:
    body = await request.body()
    if not body:
        return
    try:
        payload = json.loads(body)
    except UnicodeDecodeError:
        raise _invalid_body_encoding() from None
    except json.JSONDecodeError:
        return
    if isinstance(payload, dict) and "workspace_id" in payload:
        raise _workspace_id_not_allowed()


def _execution_response(view) -> ExecutionResponse:
    return ExecutionResponse(
        instance_id=view.instance.id,
        instance_status=view.instance.status,
        project_id=view.instance.project_id,
        project_title=view.project_title,
        content_idea_id=view.instance.content_idea_id,
        idea_title=view.idea_title,
        definition_id=view.definition.id,
        definition_title=view.definition.title,
        definition_slug=view.definition.slug,
        definition_version=view.definition.version,
        progress_completed=view.progress_completed,
        progress_total=view.progress_total,
        current_step_id=view.current_step_id,
        steps=[
            StepExecutionView(
                id=item.step.id,
                position=item.step.position,
                step_key=item.step.step_key,
                title=item.step.title,
                role=item.step.role,
                phase=item.phase,
                latest_status=item.latest_status,
                attempts=[
                    AttemptView(
                        id=attempt.run.id,
                        attempt_number=attempt.run.attempt_number,
                        status=attempt.run.status,
                        trigger=attempt.run.trigger,
                        started_at=attempt.run.started_at,
                        finished_at=attempt.run.finished_at,
                        duration_ms=attempt.run.duration_ms,
                        error_code=attempt.run.error_code,
                        error_message=attempt.run.error_message,
                        lease_required=attempt.run.lease_required,
                        lease_generation=attempt.run.lease_generation,
                        lease_expires_at=attempt.run.lease_expires_at,
                        heartbeat_at=attempt.run.heartbeat_at,
                        deadline_at=attempt.run.deadline_at,
                        result=None
                        if attempt.result is None
                        else ArtifactVersionResponse.model_validate(attempt.result),
                    )
                    for attempt in item.attempts
                ],
            )
            for item in view.steps
        ],
    )


def _map_write(
    exc: Exception,
    *,
    serialization_message: str = "The retry could not be committed.",
) -> HTTPException:
    if isinstance(exc, (StepRunNotFoundError, WorkflowStepRunNotFoundError)):
        return _not_found("workflow_step_run_not_found", "Workflow step run not found.")
    if isinstance(exc, (WorkflowInstanceNotFoundError, WorkflowProjectNotFoundError)):
        return _not_found("workflow_instance_not_found", "Workflow instance not found.")
    if isinstance(exc, WorkflowIdeaNotFoundError):
        return _not_found("content_idea_not_found", "Content idea not found.")
    if isinstance(exc, WorkflowDefinitionNotFoundError):
        return _not_found("workflow_definition_not_found", "Workflow definition not found.")
    if isinstance(exc, WorkflowProjectArchivedError):
        return _invalid("project_archived", "Archived projects cannot accept step execution.")
    if isinstance(exc, WorkflowIdeaArchivedError):
        return _invalid("content_idea_archived", "Archived content ideas cannot accept step execution.")
    if isinstance(exc, WorkflowInstanceClosedError):
        return _invalid("workflow_instance_closed", "This workflow instance cannot accept execution.")
    if isinstance(exc, RecoveryNotConfirmedError):
        return _invalid(
            "recovery_not_confirmed",
            "confirm_not_running must be true before recovery.",
        )
    if isinstance(exc, RecoveryMessageNotAllowedError):
        return _invalid(
            "recovery_message_not_allowed",
            "Recovery does not accept client error messages or extra fields.",
        )
    if isinstance(exc, StepRunNotReadyError):
        return _invalid("workflow_step_not_ready", "Earlier steps must succeed before this step.")
    if isinstance(exc, StepRunNotClaimableError):
        return _invalid("workflow_step_not_claimable", "This step cannot be claimed.")
    if isinstance(exc, StepRunTransitionError):
        return _invalid("workflow_step_run_transition", "This attempt cannot change to that state.")
    if isinstance(exc, StepRunMessageError):
        return _invalid("workflow_step_run_message", "The failure message is not allowed.")
    if isinstance(exc, ArtifactChecksumError):
        return _invalid("artifact_checksum_mismatch", "Artifact checksum does not match the body.")
    if isinstance(exc, StepRunAttemptConflictError):
        return _conflict(
            "workflow_step_run_attempt_conflict",
            "This attempt number is already stored.",
        )
    if isinstance(exc, StepRunActiveConflictError):
        return _conflict(
            "workflow_step_run_active_conflict",
            "This step already has an active attempt.",
        )
    if isinstance(exc, SerializationConflictError):
        return _conflict("serialization_failure", serialization_message)
    if isinstance(exc, StepRunActiveError):
        return _conflict("workflow_step_run_conflict", "This step already has an active attempt.")
    if isinstance(exc, StepRunConflictError):
        return _conflict(
            "workflow_step_run_conflict",
            "This idempotency key does not identify a direct retry.",
        )
    if isinstance(exc, ArtifactVersionConflictError):
        return _conflict("artifact_version_conflict", "Artifact version conflict.")
    if isinstance(exc, (StepRunLockTimeoutError, ArtifactLockTimeoutError)):
        return _conflict("lock_timeout", "The row lock timed out.")
    if isinstance(exc, IsolationLevelUnsupportedError):
        return _server(
            "isolation_level_unsupported",
            "The database isolation level is not supported.",
        )
    if isinstance(exc, LeaseRequiredError):
        return _invalid("lease_required", "This attempt requires a lease proof.")
    if isinstance(exc, LeaseNotRequiredError):
        return _invalid("lease_not_required", "This attempt does not use a lease.")
    if isinstance(exc, LeaseLostError):
        return _conflict("lease_lost", "The lease proof does not match this attempt.")
    if isinstance(exc, LeaseExpiredError):
        return _conflict("lease_expired", "The lease has expired.")
    if isinstance(exc, DeadlineExceededError):
        return _conflict("deadline_exceeded", "The execution deadline has passed.")
    if isinstance(exc, LeaseConfigurationError):
        return HTTPException(
            status_code=503,
            detail={"code": "lease_runtime_unavailable", "message": "Lease execution is not available."},
        )
    if isinstance(exc, UncertainCommitError):
        return _server("uncertain_commit", "The commit result is unknown.")
    if isinstance(exc, UnknownConstraintError):
        return _server("database_constraint", "The database rejected the write.")
    raise exc


@router.get(
    "/workflow-instances/{instance_id}/execution",
    response_model=ExecutionResponse,
)
def get_execution_route(
    instance_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> ExecutionResponse:
    try:
        view = get_execution(session, workspace.id, instance_id)
    except WorkflowInstanceNotFoundError:
        raise _not_found("workflow_instance_not_found", "Workflow instance not found.") from None
    return _execution_response(view)


@router.post(
    "/workflow-instances/{instance_id}/step-runs",
    response_model=StepRunResponse,
    status_code=201,
)
def claim_step_run_route(
    instance_id: UUID,
    payload: StepRunClaim,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> StepRunResponse:
    try:
        run = claim_step_run(session, workspace.id, instance_id, payload)
    except Exception as exc:
        raise _map_write(exc) from None
    return StepRunResponse.model_validate(run)


def _lease_proof(body) -> LeaseProof | None:
    lease = getattr(body, "lease", None)
    if lease is None:
        return None
    return LeaseProof(generation=lease.generation, token=lease.token)


def _step_run_response(run, lease: LeaseGrant | None = None) -> StepRunResponse:
    response = StepRunResponse.model_validate(run)
    if lease is None:
        return response
    return response.model_copy(
        update={
            "lease": LeaseGrantResponse(
                generation=lease.generation,
                token=lease.token,
                expires_at=lease.expires_at,
                deadline_at=lease.deadline_at,
                heartbeat_interval_seconds=lease.heartbeat_interval_seconds,
            )
        }
    )


@router.post("/workflow-step-runs/{run_id}/start", response_model=StepRunResponse)
def start_step_run_route(
    run_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> StepRunResponse:
    try:
        outcome = start_step_run(session, workspace.id, run_id)
    except Exception as exc:
        raise _map_write(exc, serialization_message="The start could not be committed.") from None
    return _step_run_response(outcome.run, outcome.lease)


@router.post("/workflow-step-runs/{run_id}/succeed", response_model=StepRunResponse)
def succeed_step_run_route(
    run_id: UUID,
    payload: StepRunSucceed,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> StepRunResponse:
    try:
        run = succeed_step_run(session, workspace.id, run_id, payload, _lease_proof(payload))
    except Exception as exc:
        raise _map_write(exc) from None
    return StepRunResponse.model_validate(run)


@router.post("/workflow-step-runs/{run_id}/fail", response_model=StepRunResponse)
def fail_step_run_route(
    run_id: UUID,
    payload: StepRunFail,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> StepRunResponse:
    try:
        run = fail_step_run(session, workspace.id, run_id, payload, _lease_proof(payload))
    except Exception as exc:
        raise _map_write(exc) from None
    return StepRunResponse.model_validate(run)


@router.post("/workflow-step-runs/{run_id}/retry", response_model=StepRunResponse)
def retry_step_run_route(
    run_id: UUID,
    payload: StepRunRetry,
    response: Response,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> StepRunResponse:
    try:
        outcome = retry_step_run(session, workspace.id, run_id, payload)
    except Exception as exc:
        raise _map_write(exc) from None
    response.status_code = 201 if outcome.created else 200
    return StepRunResponse.model_validate(outcome.run)


@router.post("/workflow-step-runs/{run_id}/heartbeat", response_model=StepRunResponse)
def heartbeat_step_run_route(
    run_id: UUID,
    payload: StepRunHeartbeat,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> StepRunResponse:
    try:
        run = heartbeat_step_run(
            session,
            workspace.id,
            run_id,
            LeaseProof(generation=payload.generation, token=payload.token),
        )
    except Exception as exc:
        raise _map_write(exc, serialization_message="The heartbeat could not be committed.") from None
    return StepRunResponse.model_validate(run)


def _body_error(error_type: str, message: str, loc: tuple = ("body",)) -> RequestValidationError:
    return RequestValidationError([{"type": error_type, "loc": loc, "msg": message, "input": None}])


async def recover_payload(request: Request) -> StepRunRecover:
    """Validate the recover body with ``StepRunRecover``.

    Extra fields map to ``recovery_message_not_allowed`` and a missing or
    non-``true`` confirmation maps to ``recovery_not_confirmed``. Key errors
    keep the standard validation response used by ``/retry``. No database
    work happens here.
    """

    raw = await request.body()
    try:
        body = json.loads(raw)
    except UnicodeDecodeError:
        raise _invalid_body_encoding() from None
    except json.JSONDecodeError:
        raise _body_error("json_invalid", "JSON decode error") from None
    if not isinstance(body, dict):
        raise _body_error("model_attributes_type", "Input should be a valid object")
    try:
        return StepRunRecover.model_validate(body)
    except ValidationError as exc:
        errors = exc.errors(include_url=False)
        if any(error["type"] == "extra_forbidden" for error in errors):
            raise _map_write(RecoveryMessageNotAllowedError()) from None
        if any(error["loc"][:1] == ("confirm_not_running",) for error in errors):
            raise _map_write(RecoveryNotConfirmedError()) from None
        raise RequestValidationError(
            [{**error, "loc": ("body", *error["loc"])} for error in errors]
        ) from None


@router.post(
    "/workflow-instances/{instance_id}/cancel",
    response_model=WorkflowInstanceResponse,
)
def cancel_workflow_instance_route(
    instance_id: UUID,
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
    _: None = Depends(reject_body_workspace_id),
) -> WorkflowInstanceResponse:
    try:
        instance = cancel_workflow_instance(session, workspace.id, instance_id)
    except Exception as exc:
        raise _map_write(exc, serialization_message="The cancel could not be committed.") from None
    return WorkflowInstanceResponse.model_validate(instance)


@router.post("/workflow-step-runs/{run_id}/recover", response_model=StepRunResponse)
def recover_step_run_route(
    run_id: UUID,
    response: Response,
    _: None = Depends(reject_body_workspace_id),
    payload: StepRunRecover = Depends(recover_payload),
    session: Session = Depends(get_db),
    workspace: Workspace = Depends(get_local_workspace),
) -> StepRunResponse:
    try:
        outcome = recover_step_run(session, workspace.id, run_id, payload)
    except Exception as exc:
        raise _map_write(exc, serialization_message="The recovery could not be committed.") from None
    response.status_code = 201 if outcome.created else 200
    return _step_run_response(outcome.run, outcome.lease if outcome.created else None)
