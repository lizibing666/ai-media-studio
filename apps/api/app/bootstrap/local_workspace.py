"""Idempotent creation of the single local workspace."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Workspace

LOCAL_WORKSPACE_SLUG = "local"
LOCAL_WORKSPACE_NAME = "个人工作室"
LOCAL_WORKSPACE_STATUS = "active"


@dataclass(frozen=True)
class LocalWorkspaceResult:
    id: UUID
    slug: str
    name: str
    status: str
    created: bool


def _result(workspace: Workspace, *, created: bool) -> LocalWorkspaceResult:
    return LocalWorkspaceResult(
        id=workspace.id,
        slug=workspace.slug,
        name=workspace.name,
        status=workspace.status,
        created=created,
    )


def find_local_workspace(session: Session) -> Workspace | None:
    return session.scalar(select(Workspace).where(Workspace.slug == LOCAL_WORKSPACE_SLUG))


def ensure_local_workspace(session: Session) -> LocalWorkspaceResult:
    """Insert the local workspace when its slug is absent.

    An existing row is returned unchanged. Name and status are not updated.
    """
    existing = find_local_workspace(session)
    if existing is not None:
        return _result(existing, created=False)
    workspace = Workspace(
        slug=LOCAL_WORKSPACE_SLUG,
        name=LOCAL_WORKSPACE_NAME,
        status=LOCAL_WORKSPACE_STATUS,
    )
    session.add(workspace)
    session.flush()
    return _result(workspace, created=True)


@contextmanager
def _transaction(session: Session) -> Iterator[None]:
    if session.in_transaction():
        with session.begin_nested():
            yield
        return
    with session.begin():
        yield


def initialize_local_workspace(session: Session) -> LocalWorkspaceResult:
    """Run initialization in one transaction.

    A unique-slug collision from a concurrent insert is rolled back, then the
    existing row is read. Any other database error is rolled back and raised.
    """
    try:
        with _transaction(session):
            return ensure_local_workspace(session)
    except IntegrityError:
        if not session.is_active:
            session.rollback()
        with _transaction(session):
            existing = find_local_workspace(session)
            if existing is None:
                raise
            return _result(existing, created=False)
    except Exception:
        if not session.is_active:
            session.rollback()
        raise
