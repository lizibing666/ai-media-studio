"""Short-transaction row locks for later workflow writes.

Later services must take workflow locks only through this module and only inside
``workflow_write``. The lock rank lives for the whole database transaction, not
for one ``with`` block. Entering ``workflow_write`` again before commit or
rollback keeps the same rank and the same locked ids. Commit and rollback drop
that state, including when ``get_db`` finishes the request.

Lock rank, from earliest to latest:

1. ``project``
2. ``content_idea``
3. ``workflow_definition``
4. ``workflow_instance``
5. ``workflow_step_run``

A transaction may skip a rank. It must not take a new earlier resource after a
later one. The same project, idea, or definition row may be locked again.
Another id at that rank is rejected. Instances and step runs may be locked more
than once only in ascending id order, and an already held id may be requested
again. When a definition is needed as well as an instance, lock the project and
the idea first, then the definition, then call ``lock_instance_chain``. That
call locks the same project and idea again and then locks the instance. It does
not lock a new project after a definition.

Workflow locks are refused inside a SAVEPOINT. Locks taken on the root
transaction stay held if a later savepoint rolls back. This module does not
claim steps, cancel runs, recover runs, or create artifact versions.
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import event, select, text
from sqlalchemy.orm import Session, SessionTransaction

from app.models import (
    ContentIdea,
    Project,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStepRun,
)

LOCK_ORDER = (
    "project",
    "content_idea",
    "workflow_definition",
    "workflow_instance",
    "workflow_step_run",
)
LOCK_TIMEOUT = "2s"
_LOCK_TIMEOUT_SQL = f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"
_STATE_KEY = "workflow_lock_state"
_LISTENER_INSTALLED = False
_RANK = {name: index for index, name in enumerate(LOCK_ORDER)}


class WorkflowLockOrderError(Exception):
    """The caller asked for a lock that could deadlock with an earlier one."""


class WorkflowTransactionError(Exception):
    """A workflow lock was used outside an active root transaction."""


class WorkflowProjectNotFoundError(Exception):
    pass


class WorkflowIdeaNotFoundError(Exception):
    pass


class WorkflowDefinitionNotFoundError(Exception):
    pass


class WorkflowInstanceNotFoundError(Exception):
    pass


class WorkflowStepRunNotFoundError(Exception):
    pass


class WorkflowProjectArchivedError(Exception):
    pass


class WorkflowIdeaArchivedError(Exception):
    pass


@dataclass
class _LockState:
    transaction_id: int
    highest: int | None = None
    ids: dict[str, UUID] = field(default_factory=dict)
    instance_ids: tuple[UUID, ...] = ()
    step_run_ids: tuple[UUID, ...] = ()


def _on_after_transaction_end(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is not None:
        return
    session.info.pop(_STATE_KEY, None)


def _install_listener() -> None:
    global _LISTENER_INSTALLED
    if _LISTENER_INSTALLED:
        return
    if not event.contains(Session, "after_transaction_end", _on_after_transaction_end):
        event.listen(Session, "after_transaction_end", _on_after_transaction_end)
    _LISTENER_INSTALLED = True


@contextmanager
def workflow_write(session: Session) -> Iterator[None]:
    """Join the current root transaction and remember its workflow locks.

    The block does not commit. On any error it rolls the session back, which
    ends the transaction and drops the lock state. A later ``workflow_write``
    on a new transaction starts from an empty rank.
    """

    _install_listener()
    if _in_nested_transaction(session):
        raise WorkflowTransactionError
    if not _in_transaction(session):
        session.begin()
    root = _root_transaction(session)
    state = session.info.get(_STATE_KEY)
    if not isinstance(state, _LockState) or state.transaction_id != id(root):
        session.info[_STATE_KEY] = _LockState(transaction_id=id(root))
    try:
        session.execute(text(_LOCK_TIMEOUT_SQL))
        yield
    except BaseException:
        _rollback(session)
        raise


def _rollback(session: Session) -> None:
    rollback = getattr(session, "rollback", None)
    in_transaction = getattr(session, "in_transaction", None)
    if callable(in_transaction) and not in_transaction():
        session.info.pop(_STATE_KEY, None)
        return
    if callable(rollback):
        rollback()
    session.info.pop(_STATE_KEY, None)


def _lock_project(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    *,
    reject_archived: bool,
) -> Project:
    if _already_held(session, "project", project_id):
        project = _lock_project_row(session, workspace_id, project_id)
        if reject_archived and project.status == "archived":
            raise WorkflowProjectArchivedError
        return project
    _prepare_single(session, "project", project_id)
    project = _lock_project_row(session, workspace_id, project_id)
    _remember_single(session, "project", project_id)
    if reject_archived and project.status == "archived":
        raise WorkflowProjectArchivedError
    return project


def lock_project(session: Session, workspace_id: UUID, project_id: UUID) -> Project:
    return _lock_project(session, workspace_id, project_id, reject_archived=True)


def lock_project_for_cleanup(session: Session, workspace_id: UUID, project_id: UUID) -> Project:
    """Lock a project for lease cleanup. Archived projects stay locked and are returned."""

    return _lock_project(session, workspace_id, project_id, reject_archived=False)


def _lock_content_idea(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    idea_id: UUID,
    *,
    reject_archived: bool,
) -> ContentIdea:
    if _already_held(session, "content_idea", idea_id):
        idea = _lock_idea_row(session, workspace_id, project_id, idea_id)
        if reject_archived and idea.status == "archived":
            raise WorkflowIdeaArchivedError
        return idea
    _prepare_single(session, "content_idea", idea_id)
    idea = _lock_idea_row(session, workspace_id, project_id, idea_id)
    _remember_single(session, "content_idea", idea_id)
    if reject_archived and idea.status == "archived":
        raise WorkflowIdeaArchivedError
    return idea


def lock_content_idea(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    idea_id: UUID,
) -> ContentIdea:
    return _lock_content_idea(
        session, workspace_id, project_id, idea_id, reject_archived=True
    )


def lock_content_idea_for_cleanup(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    idea_id: UUID,
) -> ContentIdea:
    """Lock an idea for lease cleanup. Archived ideas stay locked and are returned."""

    return _lock_content_idea(
        session, workspace_id, project_id, idea_id, reject_archived=False
    )


def lock_workflow_definition(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
) -> WorkflowDefinition:
    if _already_held(session, "workflow_definition", definition_id):
        return _lock_definition_row(session, workspace_id, definition_id)
    _prepare_single(session, "workflow_definition", definition_id)
    definition = _lock_definition_row(session, workspace_id, definition_id)
    _remember_single(session, "workflow_definition", definition_id)
    return definition


def lock_workflow_instance(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> WorkflowInstance:
    if instance_id in _state(session).instance_ids:
        return _lock_instance_row(session, workspace_id, instance_id)
    _prepare_ordered_id(session, "workflow_instance", instance_id)
    instance = _lock_instance_row(session, workspace_id, instance_id)
    state = _state(session)
    state.instance_ids = tuple(sorted((*state.instance_ids, instance_id)))
    _raise_rank(state, "workflow_instance")
    return instance


def lock_step_runs(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    run_ids: Sequence[UUID],
) -> list[WorkflowStepRun]:
    """Lock runs of one instance in ascending id order.

    An empty sequence locks nothing. Ids already held in this transaction are
    locked again. A new id must be greater than every step-run id already held.
    """

    state = _state(session)
    ordered = tuple(sorted(set(run_ids)))
    if not ordered:
        return []
    new_ids = tuple(run_id for run_id in ordered if run_id not in state.step_run_ids)
    if state.step_run_ids and new_ids and min(new_ids) <= state.step_run_ids[-1]:
        raise WorkflowLockOrderError
    if new_ids and state.highest is not None and _RANK["workflow_step_run"] < state.highest:
        raise WorkflowLockOrderError
    runs: list[WorkflowStepRun] = []
    for run_id in ordered:
        run = _lock_step_run_row(session, workspace_id, instance_id, run_id)
        runs.append(run)
        if run_id not in state.step_run_ids:
            state.step_run_ids = tuple(sorted((*state.step_run_ids, run_id)))
            _raise_rank(state, "workflow_step_run")
    return runs


def lock_instance_chain(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> tuple[Project, ContentIdea, WorkflowInstance]:
    """Lock project, idea, then one instance.

    Reuses the project and idea when this transaction already holds those same
    rows, including after a definition lock. A different project or idea, or a
    new project requested after a definition, is rejected.
    """

    found = session.execute(
        select(
            WorkflowInstance.project_id,
            WorkflowInstance.content_idea_id,
        ).where(
            WorkflowInstance.id == instance_id,
            WorkflowInstance.workspace_id == workspace_id,
        )
    ).first()
    if found is None:
        raise WorkflowInstanceNotFoundError
    project = lock_project(session, workspace_id, found.project_id)
    idea = lock_content_idea(
        session,
        workspace_id,
        project.id,
        found.content_idea_id,
    )
    instance = lock_workflow_instance(session, workspace_id, instance_id)
    if instance.project_id != project.id or instance.content_idea_id != idea.id:
        raise WorkflowInstanceNotFoundError
    return project, idea, instance


def lock_instance_chain_for_cleanup(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> tuple[Project, ContentIdea, WorkflowInstance]:
    """Lock project, idea, then instance without rejecting archived rows.

    The rank and row locks match ``lock_instance_chain``. Only the archive
    rejection is skipped, and only for the cleanup path.
    """

    found = session.execute(
        select(
            WorkflowInstance.project_id,
            WorkflowInstance.content_idea_id,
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
    instance = lock_workflow_instance(session, workspace_id, instance_id)
    if instance.project_id != project.id or instance.content_idea_id != idea.id:
        raise WorkflowInstanceNotFoundError
    return project, idea, instance


def _in_transaction(session: Session) -> bool:
    in_transaction = getattr(session, "in_transaction", None)
    if not callable(in_transaction):
        raise WorkflowTransactionError
    return bool(in_transaction())


def _in_nested_transaction(session: Session) -> bool:
    nested = getattr(session, "in_nested_transaction", None)
    if not callable(nested):
        return False
    return bool(nested())


def _root_transaction(session: Session) -> SessionTransaction:
    getter = getattr(session, "get_transaction", None)
    if not callable(getter):
        raise WorkflowTransactionError
    transaction = getter()
    if transaction is None:
        raise WorkflowTransactionError
    while getattr(transaction, "parent", None) is not None:
        transaction = transaction.parent
    return transaction


def _state(session: Session) -> _LockState:
    if _in_nested_transaction(session):
        raise WorkflowTransactionError
    if not _in_transaction(session):
        raise WorkflowTransactionError
    state = session.info.get(_STATE_KEY)
    root = _root_transaction(session)
    if not isinstance(state, _LockState) or state.transaction_id != id(root):
        raise WorkflowTransactionError
    return state


def _already_held(session: Session, name: str, resource_id: UUID) -> bool:
    return _state(session).ids.get(name) == resource_id


def _prepare_single(session: Session, name: str, resource_id: UUID) -> None:
    state = _state(session)
    current = state.ids.get(name)
    if current is not None and current != resource_id:
        raise WorkflowLockOrderError
    if state.highest is not None and _RANK[name] < state.highest:
        raise WorkflowLockOrderError


def _prepare_ordered_id(session: Session, name: str, resource_id: UUID) -> None:
    state = _state(session)
    held = state.instance_ids if name == "workflow_instance" else state.step_run_ids
    if held and resource_id <= held[-1]:
        raise WorkflowLockOrderError
    if state.highest is not None and _RANK[name] < state.highest:
        raise WorkflowLockOrderError


def _remember_single(session: Session, name: str, resource_id: UUID) -> None:
    state = _state(session)
    state.ids[name] = resource_id
    _raise_rank(state, name)


def _raise_rank(state: _LockState, name: str) -> None:
    rank = _RANK[name]
    state.highest = rank if state.highest is None else max(state.highest, rank)


def _lock_project_row(session: Session, workspace_id: UUID, project_id: UUID) -> Project:
    project = session.scalar(_locked(select(Project).where(
        Project.id == project_id,
        Project.workspace_id == workspace_id,
    )))
    if project is None:
        raise WorkflowProjectNotFoundError
    return project


def _lock_idea_row(
    session: Session,
    workspace_id: UUID,
    project_id: UUID,
    idea_id: UUID,
) -> ContentIdea:
    idea = session.scalar(_locked(select(ContentIdea).where(
        ContentIdea.id == idea_id,
        ContentIdea.project_id == project_id,
        ContentIdea.workspace_id == workspace_id,
    )))
    if idea is None:
        raise WorkflowIdeaNotFoundError
    return idea


def _lock_definition_row(
    session: Session,
    workspace_id: UUID,
    definition_id: UUID,
) -> WorkflowDefinition:
    definition = session.scalar(_locked(select(WorkflowDefinition).where(
        WorkflowDefinition.id == definition_id,
        WorkflowDefinition.workspace_id == workspace_id,
    )))
    if definition is None:
        raise WorkflowDefinitionNotFoundError
    return definition


def _lock_instance_row(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
) -> WorkflowInstance:
    instance = session.scalar(_locked(select(WorkflowInstance).where(
        WorkflowInstance.id == instance_id,
        WorkflowInstance.workspace_id == workspace_id,
    )))
    if instance is None:
        raise WorkflowInstanceNotFoundError
    return instance


def _lock_step_run_row(
    session: Session,
    workspace_id: UUID,
    instance_id: UUID,
    run_id: UUID,
) -> WorkflowStepRun:
    run = session.scalar(_locked(select(WorkflowStepRun).where(
        WorkflowStepRun.id == run_id,
        WorkflowStepRun.workflow_instance_id == instance_id,
        WorkflowStepRun.workspace_id == workspace_id,
    )))
    if run is None:
        raise WorkflowStepRunNotFoundError
    return run


def _locked(statement):
    return statement.with_for_update().execution_options(populate_existing=True)
