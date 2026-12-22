"""Local workspace initialization. Changes are rolled back."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.bootstrap.local_workspace import (
    LOCAL_WORKSPACE_NAME,
    LOCAL_WORKSPACE_SLUG,
    LOCAL_WORKSPACE_STATUS,
    find_local_workspace,
    initialize_local_workspace,
)
from app.db.session import create_db_engine
from app.models import Project, Workspace


@pytest.fixture
def db_session():
    engine = create_db_engine()
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()
        engine.dispose()


def _count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Workspace))


def _project_count(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(Project)) or 0)


def test_first_initialization_creates_local_workspace(db_session: Session) -> None:
    existing = find_local_workspace(db_session)
    assert existing is not None
    if _project_count(db_session) > 0:
        pytest.skip("Studio database already has projects; deleting the local workspace would break retained acceptance data.")
    db_session.delete(existing)
    db_session.flush()
    result = initialize_local_workspace(db_session)
    assert result.created is True
    assert result.slug == LOCAL_WORKSPACE_SLUG
    assert result.name == LOCAL_WORKSPACE_NAME
    assert result.status == LOCAL_WORKSPACE_STATUS
    assert _count(db_session) == 1


def test_repeat_initialization_does_not_create_another_row(db_session: Session) -> None:
    first = initialize_local_workspace(db_session)
    second = initialize_local_workspace(db_session)
    assert second.created is False
    assert second.id == first.id
    assert second.name == first.name
    assert second.status == first.status
    assert _count(db_session) == 1


def test_existing_local_workspace_is_not_overwritten(db_session: Session) -> None:
    stored = find_local_workspace(db_session)
    assert stored is not None
    stored.name = "其他名称"
    stored.status = "archived"
    db_session.flush()
    result = initialize_local_workspace(db_session)
    assert result.created is False
    assert result.id == stored.id
    assert stored.name == "其他名称"
    assert stored.status == "archived"
    assert _count(db_session) == 1


def test_unique_slug_conflict_rolls_back_without_overwrite(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored_before = find_local_workspace(db_session)
    assert stored_before is not None
    stored_before.name = "其他名称"
    stored_before.status = "archived"
    db_session.flush()
    calls = {"count": 0}
    real_find = find_local_workspace

    def hide_existing_once(session: Session) -> Workspace | None:
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return real_find(session)

    monkeypatch.setattr(
        "app.bootstrap.local_workspace.find_local_workspace",
        hide_existing_once,
    )
    result = initialize_local_workspace(db_session)
    stored = find_local_workspace(db_session)
    assert result.created is False
    assert stored is not None
    assert stored.name == "其他名称"
    assert stored.status == "archived"
    assert _count(db_session) == 1


def test_database_error_rolls_back_the_insert(db_session: Session) -> None:
    existing = find_local_workspace(db_session)
    assert existing is not None
    if _project_count(db_session) > 0:
        pytest.skip("Studio database already has projects; deleting the local workspace would break retained acceptance data.")
    db_session.delete(existing)
    db_session.flush()
    real_flush = Session.flush

    def fail_flush(self: Session, *args, **kwargs):
        real_flush(self, *args, **kwargs)
        raise OperationalError("INSERT", {}, Exception("forced database failure"))

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(Session, "flush", fail_flush)
    try:
        with pytest.raises(OperationalError):
            initialize_local_workspace(db_session)
    finally:
        monkeypatch.undo()
    with db_session.no_autoflush:
        count = db_session.scalar(select(func.count()).select_from(Workspace))
    assert count == 0


def test_failed_insert_does_not_keep_a_second_slug(db_session: Session) -> None:
    db_session.add(Workspace(slug=LOCAL_WORKSPACE_SLUG, name="另一条", status="active"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
    stored = find_local_workspace(db_session)
    assert stored is not None
    assert stored.name == LOCAL_WORKSPACE_NAME
    assert stored.status == LOCAL_WORKSPACE_STATUS
    assert _count(db_session) == 1
