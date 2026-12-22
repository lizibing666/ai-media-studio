"""Generate one draft script from a content idea through the AI adapter."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import ArtifactVersion, ContentIdea, Project
from app.schemas.artifact_version import ArtifactVersionCreate
from app.schemas.script_generation import ScriptGenerateRequest
from app.services.ai_adapter import (
    SCRIPT_PROMPT_KEY,
    AiNotConfiguredError,
    complete_chat,
    describe_ai,
)
from app.services.artifact_versions import create_idea_artifact_version
from app.services.prompt_files import read_prompt_from_root
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)

SCRIPT_ARTIFACT_KEY = "generated-script"
_BODY_LIMIT = 20000


class ScriptTooLongError(Exception):
    code = "script_too_long"


def generate_script(
    session: Session,
    workspace_id: UUID,
    idea_id: UUID,
    payload: ScriptGenerateRequest,
    *,
    settings: Settings,
    prompt_root_fd: int,
) -> ArtifactVersion:
    idea = session.scalar(
        select(ContentIdea).where(
            ContentIdea.id == idea_id,
            ContentIdea.workspace_id == workspace_id,
        )
    )
    if idea is None:
        raise WorkflowIdeaNotFoundError
    project = session.scalar(
        select(Project).where(
            Project.id == idea.project_id,
            Project.workspace_id == workspace_id,
        )
    )
    if project is None:
        raise WorkflowProjectNotFoundError
    if project.status == "archived":
        raise WorkflowProjectArchivedError
    if idea.status == "archived":
        raise WorkflowIdeaArchivedError
    if not describe_ai(settings).configured:
        raise AiNotConfiguredError

    system = read_prompt_from_root(prompt_root_fd, SCRIPT_PROMPT_KEY)
    user = _user_message(idea, payload.instruction)
    body = complete_chat(settings, system=system, user=user)
    if len(body) > _BODY_LIMIT:
        raise ScriptTooLongError
    return create_idea_artifact_version(
        session,
        workspace_id,
        idea_id,
        ArtifactVersionCreate(
            artifact_type="script",
            artifact_key=SCRIPT_ARTIFACT_KEY,
            title=f"{idea.title} 脚本",
            content_format="markdown",
            body=body,
        ),
    )


def _user_message(idea: ContentIdea, instruction: str | None) -> str:
    brief = idea.brief.strip() if isinstance(idea.brief, str) else ""
    extra = instruction.strip() if isinstance(instruction, str) else ""
    lines = [
        f"选题标题：{idea.title}",
        f"选题简介：{brief or '（无）'}",
    ]
    if extra:
        lines.append(f"补充说明：{extra}")
    lines.append("请只输出脚本正文。")
    return "\n".join(lines)
