"""Lock order for later workflow writes. These tests do not open a database."""

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.services.workflow_locks import (
    LOCK_ORDER,
    LOCK_TIMEOUT,
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowInstanceNotFoundError,
    WorkflowLockOrderError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
    WorkflowStepRunNotFoundError,
    WorkflowTransactionError,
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

_DIALECT = postgresql.dialect()


class _ScriptedTransaction:
    def __init__(self) -> None:
        self.parent = None
        self.nested = False


class ScriptedSession:
    def __init__(self, values: list[object]) -> None:
        self.info: dict[str, object] = {}
        self.values = list(values)
        self.statements: list[object] = []
        self._transaction: _ScriptedTransaction | None = None
        self.rolled_back = False

    def begin(self) -> None:
        if self._transaction is None:
            self._transaction = _ScriptedTransaction()

    def commit(self) -> None:
        self.info.pop("workflow_lock_state", None)
        self._transaction = None

    def rollback(self) -> None:
        self.rolled_back = True
        self.info.pop("workflow_lock_state", None)
        self._transaction = None

    def in_transaction(self) -> bool:
        return self._transaction is not None

    def in_nested_transaction(self) -> bool:
        return False

    def get_transaction(self) -> _ScriptedTransaction | None:
        return self._transaction

    def execute(self, statement, *args, **kwargs):
        self.statements.append(statement)
        value = self.values.pop(0)

        def first():
            return value

        return SimpleNamespace(first=first)

    def scalar(self, statement, *args, **kwargs):
        self.statements.append(statement)
        return self.values.pop(0)


def _sql(statement: object) -> str:
    compile_kwargs = {"compile_kwargs": {"literal_binds": False}}
    return str(statement.compile(dialect=_DIALECT, **compile_kwargs))


def _for_update(statement: object) -> bool:
    return getattr(statement, "_for_update_arg", None) is not None


def _param(statement: object, name: str) -> object:
    compiled = statement.compile(dialect=_DIALECT)
    matches = [value for key, value in compiled.params.items() if key == name or key.startswith(f"{name}_")]
    assert matches
    return matches[0]


def test_lock_order_is_parent_before_child() -> None:
    assert LOCK_ORDER == (
        "project",
        "content_idea",
        "workflow_definition",
        "workflow_instance",
        "workflow_step_run",
    )
    assert LOCK_TIMEOUT == "2s"


def test_workflow_write_sets_local_timeout_and_keeps_state_until_commit() -> None:
    session = ScriptedSession([None])
    with workflow_write(session):
        assert "workflow_lock_state" in session.info
        assert _sql(session.statements[0]) == "SET LOCAL lock_timeout = '2s'"
    assert "workflow_lock_state" in session.info
    session.commit()
    assert "workflow_lock_state" not in session.info
    assert session.in_transaction() is False


def test_second_block_in_one_transaction_keeps_the_lock_rank() -> None:
    project = SimpleNamespace(id=uuid4(), status="active")
    session = ScriptedSession([None, project, None])
    with workflow_write(session):
        lock_project(session, uuid4(), project.id)
    with pytest.raises(WorkflowLockOrderError):
        with workflow_write(session):
            lock_project(session, uuid4(), uuid4())
    assert len(session.statements) == 3


def test_exception_rolls_back_and_clears_tracking() -> None:
    session = ScriptedSession([None])
    with pytest.raises(RuntimeError, match="failed lock"):
        with workflow_write(session):
            raise RuntimeError("failed lock")
    assert session.rolled_back is True
    assert session.in_transaction() is False
    assert "workflow_lock_state" not in session.info


def test_success_does_not_roll_back() -> None:
    session = ScriptedSession([None])
    with workflow_write(session):
        assert "workflow_lock_state" in session.info
    assert session.rolled_back is False
    assert session.in_transaction() is True
    assert "workflow_lock_state" in session.info


def test_locks_require_the_write_context() -> None:
    session = ScriptedSession([])
    with pytest.raises(WorkflowTransactionError):
        lock_project(session, uuid4(), uuid4())
    assert session.statements == []


def test_project_lock_is_for_update_and_scoped_to_workspace() -> None:
    workspace_id = uuid4()
    project_id = uuid4()
    project = SimpleNamespace(id=project_id, status="active")
    session = ScriptedSession([None, project])
    with workflow_write(session):
        assert lock_project(session, workspace_id, project_id) is project
    statement = session.statements[1]
    assert _for_update(statement)
    sql = _sql(statement)
    assert "FOR UPDATE" in sql
    assert "workspace_id" in sql
    assert _param(statement, "id") == project_id
    assert _param(statement, "workspace_id") == workspace_id


def test_archived_project_and_missing_project() -> None:
    workspace_id = uuid4()
    project_id = uuid4()
    archived = ScriptedSession([None, SimpleNamespace(id=project_id, status="archived")])
    with pytest.raises(WorkflowProjectArchivedError):
        with workflow_write(archived):
            lock_project(archived, workspace_id, project_id)

    missing = ScriptedSession([None, None])
    with workflow_write(missing):
        with pytest.raises(WorkflowProjectNotFoundError):
            lock_project(missing, workspace_id, project_id)
        replacement = SimpleNamespace(id=uuid4(), status="active")
        missing.values.append(replacement)
        assert lock_project(missing, workspace_id, replacement.id) is replacement


def test_cleanup_locks_keep_archived_rows_without_rejecting() -> None:
    workspace_id = uuid4()
    project_id = uuid4()
    idea_id = uuid4()
    instance_id = uuid4()
    project = SimpleNamespace(id=project_id, status="archived")
    idea = SimpleNamespace(id=idea_id, status="archived")
    instance = SimpleNamespace(
        id=instance_id,
        project_id=project_id,
        content_idea_id=idea_id,
    )
    session = ScriptedSession(
        [
            None,
            project,
            idea,
            SimpleNamespace(project_id=project_id, content_idea_id=idea_id),
            project,
            idea,
            instance,
        ]
    )
    with workflow_write(session):
        assert lock_project_for_cleanup(session, workspace_id, project_id) is project
        assert lock_content_idea_for_cleanup(session, workspace_id, project_id, idea_id) is idea
        assert lock_instance_chain_for_cleanup(session, workspace_id, instance_id) == (
            project,
            idea,
            instance,
        )
    ordinary = ScriptedSession([None, project])
    with pytest.raises(WorkflowProjectArchivedError):
        with workflow_write(ordinary):
            lock_project(ordinary, workspace_id, project_id)


def test_archived_idea_is_rejected_after_its_row_lock() -> None:
    workspace_id = uuid4()
    project_id = uuid4()
    idea_id = uuid4()
    session = ScriptedSession([None, SimpleNamespace(id=idea_id, status="archived")])
    with pytest.raises(WorkflowIdeaArchivedError):
        with workflow_write(session):
            lock_content_idea(session, workspace_id, project_id, idea_id)
    assert _for_update(session.statements[1])


def test_missing_idea_is_not_found() -> None:
    session = ScriptedSession([None, None])
    with pytest.raises(WorkflowIdeaNotFoundError):
        with workflow_write(session):
            lock_content_idea(session, uuid4(), uuid4(), uuid4())


def test_definition_can_be_locked_without_a_project() -> None:
    definition = SimpleNamespace(id=uuid4(), status="published")
    session = ScriptedSession([None, definition])
    with workflow_write(session):
        assert lock_workflow_definition(session, uuid4(), definition.id) is definition
    assert _for_update(session.statements[1])


def test_definition_after_instance_is_rejected_before_query() -> None:
    instance = SimpleNamespace(id=uuid4())
    session = ScriptedSession([None, instance])
    with pytest.raises(WorkflowLockOrderError):
        with workflow_write(session):
            lock_workflow_instance(session, uuid4(), instance.id)
            lock_workflow_definition(session, uuid4(), uuid4())
    assert len(session.statements) == 2


def test_second_project_is_rejected_before_query() -> None:
    first = SimpleNamespace(id=uuid4(), status="active")
    session = ScriptedSession([None, first])
    with pytest.raises(WorkflowLockOrderError):
        with workflow_write(session):
            lock_project(session, uuid4(), first.id)
            lock_project(session, uuid4(), uuid4())
    assert len(session.statements) == 2


def test_instance_chain_locks_project_idea_then_instance() -> None:
    workspace_id = uuid4()
    project_id = uuid4()
    idea_id = uuid4()
    instance_id = uuid4()
    project = SimpleNamespace(id=project_id, status="active")
    idea = SimpleNamespace(id=idea_id, status="active")
    instance = SimpleNamespace(
        id=instance_id,
        project_id=project_id,
        content_idea_id=idea_id,
    )
    session = ScriptedSession(
        [
            None,
            SimpleNamespace(project_id=project_id, content_idea_id=idea_id),
            project,
            idea,
            instance,
        ]
    )
    with workflow_write(session):
        assert lock_instance_chain(session, workspace_id, instance_id) == (project, idea, instance)
    assert _for_update(session.statements[1]) is False
    assert [_for_update(statement) for statement in session.statements[2:]] == [True, True, True]
    assert _sql(session.statements[0]) == "SET LOCAL lock_timeout = '2s'"


def test_instance_chain_rejects_a_parent_mismatch() -> None:
    project_id = uuid4()
    idea_id = uuid4()
    session = ScriptedSession(
        [
            None,
            SimpleNamespace(project_id=project_id, content_idea_id=idea_id),
            SimpleNamespace(id=project_id, status="active"),
            SimpleNamespace(id=idea_id, status="active"),
            SimpleNamespace(id=uuid4(), project_id=uuid4(), content_idea_id=idea_id),
        ]
    )
    with pytest.raises(WorkflowInstanceNotFoundError):
        with workflow_write(session):
            lock_instance_chain(session, uuid4(), uuid4())


def test_missing_instance_chain_takes_no_row_lock() -> None:
    session = ScriptedSession([None, None])
    with pytest.raises(WorkflowInstanceNotFoundError):
        with workflow_write(session):
            lock_instance_chain(session, uuid4(), uuid4())
    assert len(session.statements) == 2
    assert _for_update(session.statements[1]) is False


def test_step_runs_lock_in_ascending_id_order_and_allow_reentry() -> None:
    workspace_id = uuid4()
    instance_id = uuid4()
    first_id = UUID("00000000-0000-0000-0000-000000000001")
    second_id = UUID("00000000-0000-0000-0000-000000000002")
    first = SimpleNamespace(id=first_id)
    second = SimpleNamespace(id=second_id)
    session = ScriptedSession([None, first, second, second])
    with workflow_write(session):
        locked = lock_step_runs(session, workspace_id, instance_id, [second_id, first_id])
        assert [run.id for run in locked] == [first_id, second_id]
        again = lock_step_runs(session, workspace_id, instance_id, [second_id])
        assert [run.id for run in again] == [second_id]
    assert _param(session.statements[1], "id") == first_id
    assert _param(session.statements[2], "id") == second_id
    assert all(_for_update(statement) for statement in session.statements[1:])


def test_new_lower_step_run_is_rejected_before_query() -> None:
    first_id = UUID("00000000-0000-0000-0000-000000000001")
    second_id = UUID("00000000-0000-0000-0000-000000000002")
    session = ScriptedSession([None, SimpleNamespace(id=second_id)])
    with workflow_write(session):
        lock_step_runs(session, uuid4(), uuid4(), [second_id])
        with pytest.raises(WorkflowLockOrderError):
            lock_step_runs(session, uuid4(), uuid4(), [first_id])
    assert len(session.statements) == 2


def test_same_project_and_idea_can_be_locked_again_after_a_definition() -> None:
    workspace_id = uuid4()
    project_id = uuid4()
    idea_id = uuid4()
    definition_id = uuid4()
    instance_id = uuid4()
    project = SimpleNamespace(id=project_id, status="active")
    idea = SimpleNamespace(id=idea_id, status="active")
    definition = SimpleNamespace(id=definition_id)
    instance = SimpleNamespace(
        id=instance_id,
        project_id=project_id,
        content_idea_id=idea_id,
    )
    session = ScriptedSession(
        [
            None,
            project,
            idea,
            definition,
            project,
            SimpleNamespace(project_id=project_id, content_idea_id=idea_id),
            project,
            idea,
            instance,
        ]
    )
    with workflow_write(session):
        assert lock_project(session, workspace_id, project_id) is project
        assert lock_content_idea(session, workspace_id, project_id, idea_id) is idea
        assert lock_workflow_definition(session, workspace_id, definition_id) is definition
        assert lock_project(session, workspace_id, project_id) is project
        assert lock_instance_chain(session, workspace_id, instance_id) == (
            project,
            idea,
            instance,
        )


def test_definition_without_the_parent_rows_cannot_lock_a_new_project() -> None:
    definition = SimpleNamespace(id=uuid4())
    session = ScriptedSession(
        [
            None,
            definition,
            SimpleNamespace(project_id=uuid4(), content_idea_id=uuid4()),
        ]
    )
    with pytest.raises(WorkflowLockOrderError):
        with workflow_write(session):
            lock_workflow_definition(session, uuid4(), definition.id)
            lock_instance_chain(session, uuid4(), uuid4())
    assert len(session.statements) == 3


def test_empty_step_run_list_does_not_query() -> None:
    session = ScriptedSession([None])
    with workflow_write(session):
        assert lock_step_runs(session, uuid4(), uuid4(), []) == []
    assert len(session.statements) == 1


def test_missing_step_run_stops_the_ordered_lock() -> None:
    session = ScriptedSession([None, None])
    with pytest.raises(WorkflowStepRunNotFoundError):
        with workflow_write(session):
            lock_step_runs(session, uuid4(), uuid4(), [uuid4()])


def test_savepoint_is_refused_before_any_statement() -> None:
    session = ScriptedSession([])
    session.begin()
    session.in_nested_transaction = lambda: True
    with pytest.raises(WorkflowTransactionError):
        with workflow_write(session):
            pass
    assert session.statements == []
    assert session.in_transaction() is True
    assert "workflow_lock_state" not in session.info


def test_transaction_end_listener_is_registered_once() -> None:
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    from app.services.workflow_locks import _install_listener, _on_after_transaction_end

    _install_listener()
    _install_listener()
    assert event.contains(Session, "after_transaction_end", _on_after_transaction_end)


def test_lock_module_does_not_perform_external_work() -> None:
    source = open("app/services/workflow_locks.py", encoding="utf-8").read()
    assert "load_prompt_text" not in source
    assert "video_task" not in source
    assert "httpx" not in source
    assert "openai" not in source
