"""Read one local prompt file. The client cannot choose the root directory."""

import json
from typing import NoReturn

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import reject_client_workspace_id
from app.bootstrap import local_workspace
from app.db.session import get_db
from app.services.prompt_files import (
    PromptAccessError,
    PromptEncodingError,
    PromptFileTypeError,
    PromptNotFoundError,
    PromptPathInvalidError,
    PromptRootError,
    PromptSymlinkError,
    PromptTooLargeError,
    parse_prompt_key,
    read_prompt_from_root,
)

router = APIRouter(tags=["prompt-files"])

_FORBIDDEN = frozenset({"root", "path", "prompt_root", "project_id"})


class PromptFileResponse(BaseModel):
    prompt_key: str
    content: str
    byte_size: int = Field(ge=0)


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _reject_client_scope(request: Request) -> None:
    if _FORBIDDEN.intersection(request.query_params.keys()):
        raise _error(422, "prompt_root_not_allowed", "Prompt root cannot be chosen by the client.")
    payload = request.scope.get("prompt_body")
    if isinstance(payload, dict) and _FORBIDDEN.intersection(payload):
        raise _error(422, "prompt_root_not_allowed", "Prompt root cannot be chosen by the client.")


def _map_prompt_error(exc: Exception) -> NoReturn:
    if isinstance(exc, PromptPathInvalidError):
        raise _error(422, exc.code, "Prompt key is not valid.") from None
    if isinstance(exc, PromptNotFoundError):
        raise _error(404, exc.code, "Prompt file was not found.") from None
    if isinstance(exc, PromptSymlinkError):
        raise _error(422, exc.code, "Prompt path is a symbolic link.") from None
    if isinstance(exc, PromptFileTypeError):
        raise _error(422, exc.code, "Prompt path is not a regular file.") from None
    if isinstance(exc, PromptEncodingError):
        raise _error(422, exc.code, "Prompt file is not valid UTF-8.") from None
    if isinstance(exc, PromptTooLargeError):
        raise _error(413, exc.code, "Prompt file exceeds the size limit.") from None
    if isinstance(exc, PromptRootError):
        raise _error(503, exc.code, "Prompt root is unavailable.") from None
    if isinstance(exc, PromptAccessError):
        raise _error(503, exc.code, "Prompt file is unavailable.") from None
    raise exc


@router.get("/prompt-files/{prompt_key:path}", response_model=PromptFileResponse)
async def read_prompt_file(
    prompt_key: str,
    request: Request,
    session: Session = Depends(get_db),
    _: None = Depends(reject_client_workspace_id),
) -> PromptFileResponse:
    raw = await request.body()
    if raw:
        try:
            document = json.loads(raw)
        except UnicodeDecodeError:
            raise _error(400, "invalid_body_encoding", "Request body is not valid UTF-8.") from None
        except json.JSONDecodeError:
            document = None
        request.scope["prompt_body"] = document if isinstance(document, dict) else None
    _reject_client_scope(request)
    if local_workspace.find_local_workspace(session) is None:
        raise _error(503, "local_workspace_missing", "Local workspace is not initialized.")
    try:
        parse_prompt_key(prompt_key)
    except PromptPathInvalidError as exc:
        _map_prompt_error(exc)
    root_fd = getattr(request.app.state, "prompt_root_fd", None)
    if not isinstance(root_fd, int) or isinstance(root_fd, bool) or root_fd < 0:
        raise _error(503, "prompt_root_unavailable", "Prompt root is unavailable.")
    try:
        content = read_prompt_from_root(root_fd, prompt_key)
    except (
        PromptPathInvalidError,
        PromptNotFoundError,
        PromptSymlinkError,
        PromptFileTypeError,
        PromptEncodingError,
        PromptTooLargeError,
        PromptRootError,
        PromptAccessError,
    ) as exc:
        _map_prompt_error(exc)
    return PromptFileResponse(
        prompt_key=prompt_key,
        content=content,
        byte_size=len(content.encode("utf-8")),
    )
