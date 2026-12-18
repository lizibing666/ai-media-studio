"""Workflow template commands. Definitions belong to a workspace, not a project."""

import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models import WorkflowDefinition, WorkflowInstance, WorkflowStep
from app.schemas.workflow_definition import (
    WorkflowDefinitionCreate,
    WorkflowDefinitionUpdate,
    WorkflowStepInput,
    WorkflowStepsReplace,
)
from app.services.prompt_files import PROMPT_KEY_PATTERN
from app.services.workflow_locks import (
    WorkflowDefinitionNotFoundError,
    lock_workflow_definition,
    workflow_write,
)

_STATUSES = frozenset({"draft", "published", "archived"})
_ROLES = frozenset({"media", "research", "planner", "writer", "reviewer"})
_EXECUTORS = frozenset({"manual", "agent", "system"})
_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_STEP_KEY_FORBIDDEN = re.compile(r"[/\\]")
_LOCK_TIMEOUT = "55P03"
_VERSION_CONSTRAINT = "uq_workflow_definitions_workspace_slug_version"
_PUBLISHED_INDEX = "uq_workflow_definitions_one_published"
_STEP_POSITION = "uq_workflow_steps_definition_position"
_STEP_KEY = "uq_workflow_steps_definition_key"
_MUTABLE_FIELDS = frozenset({"title", "description"})


class WorkflowDefinitionInvalidError(Exception):
    pass


class WorkflowDefinitionUpdateEmptyError(Exception):
    pass


class WorkflowDefinitionNotDraftError(Exception):
    pass


class WorkflowDefinitionStatusError(Exception):
    pass


class WorkflowDefinitionEmptyError(Exception):
    pass


class WorkflowDefinitionVersionConflictError(Exception):
    pass


class WorkflowDefinitionPublishedConflictError(Exception):
    pass


class WorkflowDefinitionInUseError(Exception):
    pass


class WorkflowStepInvalidError(Exception):
    pass


class WorkflowStepConflictError(Exception):
    pass


class WorkflowDefinitionLockTimeoutError(Exception):
    pass


@dataclass(frozen=True)
class WorkflowDefinitionDetail:
    definition: WorkflowDefinition
    steps: list[WorkflowStep]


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


def _driver(exc: IntegrityError) -> BaseException | None:
    origin = getattr(exc, "orig", None)
    if not isinstance(origin, BaseException):
        return None
    getter = getattr(type(origin), "driver_exception", None)
    if isinstance(getter, property) and getter.fget is not None:
        try:
            nested = getter.fget(origin)
        except Exception:
            nested = None
        if isinstance(nested, BaseException):
            return nested
    return origin


def _known_constraint(exc: IntegrityError) -> str | None:
    diag = getattr(_driver(exc), "diag", None)
    name = getattr(diag, "constraint_name", None)
    if isinstance(name, str) and name:
        return name
    parts = [
        getattr(diag, "message_primary", None),
        getattr(diag, "message_detail", None),
        str(getattr(exc, "orig", "")),
    ]
    blob = " ".join(part for part in parts if isinstance(part, str))
    for candidate in (
        _VERSION_CONSTRAINT,
        _PUBLISHED_INDEX,
        _STEP_POSITION,
        _STEP_KEY,
    ):
        if candidate in blob:
            return candidate
    return None


def _raise_known(exc: IntegrityError) -> None:
    name = _known_constraint(exc)
    if name == _VERSION_CONSTRAINT:
        raise WorkflowDefinitionVersionConflictError from exc
    if name == _PUBLISHED_INDEX:
        raise WorkflowDefinitionPublishedConflictError from exc
    if name in {_STEP_POSITION, _STEP_KEY}:
        raise WorkflowStepConflictError from exc
    raise exc


def _write(session: Session, action):
    try:
        with workflow_write(session):
            return action()
    except IntegrityError as exc:
        _raise_known(exc)
    except OperationalError as exc:
        if _sqlstate(exc) == _LOCK_TIMEOUT:
            raise WorkflowDefinitionLockTimeoutError from exc
        raise


def _flush(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as exc:
        _raise_known(exc)


def _execute(session: Session, statement):
    try:
        return session.execute(statement)
    except IntegrityError as exc:
        _raise_known(exc)


def list_workflow_steps(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
) -> list[WorkflowStep]:
    return list(
        session.scalars(
            select(WorkflowStep)
            .where(
                WorkflowStep.workspace_id == workspace_id,
                WorkflowStep.workflow_definition_id == definition_id,
            )
            .order_by(WorkflowStep.position.asc(), WorkflowStep.id.asc())
        ).all()
    )


def _next_version(session: Session, workspace_id: UUID, slug: str) -> int:
    current = session.scalar(
        select(func.max(WorkflowDefinition.version)).where(
            WorkflowDefinition.workspace_id == workspace_id,
            WorkflowDefinition.slug == slug,
        )
    )
    return 1 if current is None else int(current) + 1


def _in_use(session: Session, workspace_id: UUID, definition_id: UUID) -> bool:
    found = session.scalar(
        select(WorkflowInstance.id)
        .where(
            WorkflowInstance.workspace_id == workspace_id,
            WorkflowInstance.workflow_definition_id == definition_id,
        )
        .limit(1)
    )
    return found is not None


def _validate_steps(steps: list[WorkflowStepInput]) -> None:
    positions: set[int] = set()
    keys: set[str] = set()
    for step in steps:
        if step.position < 1 or step.position in positions:
            raise WorkflowStepInvalidError
        if (
            not step.step_key
            or _STEP_KEY_FORBIDDEN.search(step.step_key)
            or step.step_key in keys
        ):
            raise WorkflowStepInvalidError
        if step.role not in _ROLES or step.executor_kind not in _EXECUTORS:
            raise WorkflowStepInvalidError
        if not step.title:
            raise WorkflowStepInvalidError
        if step.prompt_key is not None and (
            len(step.prompt_key) > 512 or PROMPT_KEY_PATTERN.fullmatch(step.prompt_key) is None
        ):
            raise WorkflowStepInvalidError
        positions.add(step.position)
        keys.add(step.step_key)


def _insert_steps(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
    steps: list[WorkflowStepInput],
) -> None:
    for step in steps:
        session.add(
            WorkflowStep(
                workspace_id=workspace_id,
                workflow_definition_id=definition_id,
                position=step.position,
                step_key=step.step_key,
                title=step.title,
                role=step.role,
                executor_kind=step.executor_kind,
                prompt_key=step.prompt_key,
            )
        )
    _flush(session)


def _detail(session: Session, definition: WorkflowDefinition) -> WorkflowDefinitionDetail:
    return WorkflowDefinitionDetail(
        definition=definition,
        steps=list_workflow_steps(session, definition.workspace_id, definition.id),
    )


def create_workflow_definition(
    session: Session,
    workspace_id: UUID,
    payload: WorkflowDefinitionCreate,
) -> WorkflowDefinition:
    if _SLUG.fullmatch(payload.slug) is None or not payload.title:
        raise WorkflowDefinitionInvalidError

    def _action() -> WorkflowDefinition:
        latest_id = session.scalar(
            select(WorkflowDefinition.id)
            .where(
                WorkflowDefinition.workspace_id == workspace_id,
                WorkflowDefinition.slug == payload.slug,
            )
            .order_by(WorkflowDefinition.version.desc(), WorkflowDefinition.id.desc())
            .limit(1)
        )
        if latest_id is not None:
            lock_workflow_definition(session, workspace_id, latest_id)
        definition = WorkflowDefinition(
            workspace_id=workspace_id,
            slug=payload.slug,
            version=_next_version(session, workspace_id, payload.slug),
            title=payload.title,
            description=payload.description,
            status="draft",
        )
        session.add(definition)
        _flush(session)
        return definition

    return _write(session, _action)


def get_workflow_definition(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
) -> WorkflowDefinitionDetail:
    definition = session.scalar(
        select(WorkflowDefinition).where(
            WorkflowDefinition.id == definition_id,
            WorkflowDefinition.workspace_id == workspace_id,
        )
    )
    if definition is None:
        raise WorkflowDefinitionNotFoundError
    return _detail(session, definition)


def list_workflow_definitions(
    session: Session,
    workspace_id: UUID,
    *,
    page: int,
    page_size: int,
    slug: str | None,
    status: str | None,
) -> tuple[list[WorkflowDefinition], int]:
    if status is not None and status not in _STATUSES:
        raise WorkflowDefinitionStatusError
    filters = [WorkflowDefinition.workspace_id == workspace_id]
    if slug is not None:
        filters.append(WorkflowDefinition.slug == slug)
    if status is None:
        filters.append(WorkflowDefinition.status != "archived")
    else:
        filters.append(WorkflowDefinition.status == status)
    total = session.scalar(
        select(func.count()).select_from(WorkflowDefinition).where(*filters)
    ) or 0
    rows = session.scalars(
        select(WorkflowDefinition)
        .where(*filters)
        .order_by(WorkflowDefinition.created_at.desc(), WorkflowDefinition.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def update_workflow_definition(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
    payload: WorkflowDefinitionUpdate,
) -> WorkflowDefinition:
    changes = {
        key: value for key, value in payload.changes().items() if key in _MUTABLE_FIELDS
    }
    if not changes:
        raise WorkflowDefinitionUpdateEmptyError

    def _action() -> WorkflowDefinition:
        definition = lock_workflow_definition(session, workspace_id, definition_id)
        if definition.status != "draft":
            raise WorkflowDefinitionNotDraftError
        if _in_use(session, workspace_id, definition.id):
            raise WorkflowDefinitionInUseError
        result = _execute(
            session,
            update(WorkflowDefinition)
            .where(
                WorkflowDefinition.id == definition.id,
                WorkflowDefinition.workspace_id == workspace_id,
                WorkflowDefinition.status == "draft",
            )
            .values(**changes, updated_at=func.now()),
        )
        if result.rowcount != 1:
            raise WorkflowDefinitionNotDraftError
        session.refresh(definition)
        return definition

    return _write(session, _action)


def replace_workflow_steps(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
    payload: WorkflowStepsReplace,
) -> WorkflowDefinitionDetail:
    _validate_steps(payload.steps)

    def _action() -> WorkflowDefinitionDetail:
        definition = lock_workflow_definition(session, workspace_id, definition_id)
        if definition.status != "draft":
            raise WorkflowDefinitionNotDraftError
        if _in_use(session, workspace_id, definition.id):
            raise WorkflowDefinitionInUseError
        touched = _execute(
            session,
            update(WorkflowDefinition)
            .where(
                WorkflowDefinition.id == definition.id,
                WorkflowDefinition.workspace_id == workspace_id,
                WorkflowDefinition.status == "draft",
            )
            .values(updated_at=func.now()),
        )
        if touched.rowcount != 1:
            raise WorkflowDefinitionNotDraftError
        _execute(
            session,
            delete(WorkflowStep).where(
                WorkflowStep.workspace_id == workspace_id,
                WorkflowStep.workflow_definition_id == definition.id,
            ),
        )
        _insert_steps(session, workspace_id, definition.id, payload.steps)
        session.refresh(definition)
        return _detail(session, definition)

    return _write(session, _action)


def publish_workflow_definition(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
) -> WorkflowDefinition:
    def _action() -> WorkflowDefinition:
        definition = lock_workflow_definition(session, workspace_id, definition_id)
        steps = list_workflow_steps(session, workspace_id, definition.id)
        if definition.status == "published":
            if not steps:
                raise WorkflowDefinitionEmptyError
            return definition
        if definition.status != "draft":
            raise WorkflowDefinitionStatusError
        if not steps:
            raise WorkflowDefinitionEmptyError
        published = session.scalar(
            select(WorkflowDefinition.id).where(
                WorkflowDefinition.workspace_id == workspace_id,
                WorkflowDefinition.slug == definition.slug,
                WorkflowDefinition.status == "published",
                WorkflowDefinition.id != definition.id,
            )
        )
        if published is not None:
            raise WorkflowDefinitionPublishedConflictError
        result = _execute(
            session,
            update(WorkflowDefinition)
            .where(
                WorkflowDefinition.id == definition.id,
                WorkflowDefinition.workspace_id == workspace_id,
                WorkflowDefinition.status == "draft",
            )
            .values(status="published", updated_at=func.now()),
        )
        if result.rowcount != 1:
            raise WorkflowDefinitionStatusError
        session.refresh(definition)
        return definition

    return _write(session, _action)


def archive_workflow_definition(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
) -> WorkflowDefinition:
    def _action() -> WorkflowDefinition:
        definition = lock_workflow_definition(session, workspace_id, definition_id)
        if definition.status == "archived":
            return definition
        if definition.status != "published":
            raise WorkflowDefinitionStatusError
        result = _execute(
            session,
            update(WorkflowDefinition)
            .where(
                WorkflowDefinition.id == definition.id,
                WorkflowDefinition.workspace_id == workspace_id,
                WorkflowDefinition.status == "published",
            )
            .values(status="archived", updated_at=func.now()),
        )
        if result.rowcount != 1:
            raise WorkflowDefinitionStatusError
        session.refresh(definition)
        return definition

    return _write(session, _action)


def create_workflow_definition_version(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
) -> WorkflowDefinitionDetail:
    def _action() -> WorkflowDefinitionDetail:
        source = lock_workflow_definition(session, workspace_id, definition_id)
        source_steps = list_workflow_steps(session, workspace_id, source.id)
        created = WorkflowDefinition(
            workspace_id=workspace_id,
            slug=source.slug,
            version=_next_version(session, workspace_id, source.slug),
            title=source.title,
            description=source.description,
            status="draft",
        )
        session.add(created)
        _flush(session)
        for step in source_steps:
            session.add(
                WorkflowStep(
                    workspace_id=workspace_id,
                    workflow_definition_id=created.id,
                    position=step.position,
                    step_key=step.step_key,
                    title=step.title,
                    role=step.role,
                    executor_kind=step.executor_kind,
                    prompt_key=step.prompt_key,
                )
            )
        _flush(session)
        session.refresh(created)
        return _detail(session, created)

    return _write(session, _action)
