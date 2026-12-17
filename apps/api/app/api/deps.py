"""Request dependencies."""

from uuid import UUID

from fastapi import Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.bootstrap.local_workspace import find_local_workspace
from app.db.session import get_db
from app.models import Workspace


def reject_client_workspace_id(
    workspace_id: UUID | None = Query(default=None),
) -> None:
    if workspace_id is not None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "workspace_id_not_allowed",
                "message": "workspace_id is taken from the local workspace.",
            },
        )


def get_local_workspace(
    session: Session = Depends(get_db),
    _: None = Depends(reject_client_workspace_id),
) -> Workspace:
    workspace = find_local_workspace(session)
    if workspace is None:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "local_workspace_missing",
                "message": "Local workspace is not initialized.",
            },
        )
    return workspace
