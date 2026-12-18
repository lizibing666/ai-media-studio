"""Helpers for workflow service tests. Each call commits on the throwaway engine."""

from collections.abc import Callable
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ContentIdea, Project, WorkflowDefinition, WorkflowInstance, WorkflowStep, Workspace
from app.schemas.content_idea import ContentIdeaCreate
from app.schemas.project import ProjectCreate
from app.schemas.workflow_definition import (
    WorkflowDefinitionCreate,
    WorkflowStepInput,
    WorkflowStepsReplace,
)
from app.schemas.workflow_instance import WorkflowInstanceCreate
from app.services.content_ideas import create_content_idea
from app.services.projects import archive_project, create_project
from app.services.workflow_definitions import (
    create_workflow_definition,
    publish_workflow_definition,
    replace_workflow_steps,
)
from app.services.workflow_instances import create_workflow_instance


def run(engine, action: Callable[[Session], object]):
    session = Session(engine, expire_on_commit=False)
    try:
        result = action(session)
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def slug(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def add_project(engine, workspace_id: UUID, *, status: str = "active", title: str = "项目") -> Project:
    def _action(session: Session) -> Project:
        return create_project(
            session,
            workspace_id,
            ProjectCreate(slug=slug("proj"), title=title, status="draft" if status == "archived" else status),
        )

    project = run(engine, _action)
    if status == "archived":
        run(engine, lambda session: archive_project(session, workspace_id, project.id))
        with Session(engine, expire_on_commit=False) as session:
            stored = session.get(Project, project.id)
            assert stored is not None
            session.expunge(stored)
            return stored
    return project


def add_workspace(engine, name: str = "其他工作室") -> Workspace:
    def _action(session: Session) -> Workspace:
        workspace = Workspace(slug=slug("ws"), name=name, status="active")
        session.add(workspace)
        session.flush()
        return workspace

    return run(engine, _action)


def add_idea(
    engine,
    workspace_id: UUID,
    project_id: UUID,
    *,
    title: str = "选题",
    brief: str | None = None,
    status: str = "active",
) -> ContentIdea:
    return run(
        engine,
        lambda session: create_content_idea(
            session,
            workspace_id,
            project_id,
            ContentIdeaCreate(title=title, brief=brief, status=status),
        ),
    )


def step(position: int, step_key: str, title: str, *, prompt_key: str | None = None) -> dict:
    body = {
        "position": position,
        "step_key": step_key,
        "title": title,
        "role": "writer",
        "executor_kind": "manual",
    }
    if prompt_key is not None:
        body["prompt_key"] = prompt_key
    return body


def add_definition(
    engine,
    workspace_id: UUID,
    *,
    title: str = "模板",
    steps: list[dict] | None = None,
    publish: bool = False,
) -> WorkflowDefinition:
    def _create(session: Session) -> WorkflowDefinition:
        return create_workflow_definition(
            session,
            workspace_id,
            WorkflowDefinitionCreate(slug=slug("flow"), title=title, description="说明"),
        )

    definition = run(engine, _create)
    if steps is not None:
        payload = WorkflowStepsReplace(
            steps=[WorkflowStepInput.model_validate(item) for item in steps]
        )
        run(
            engine,
            lambda session: replace_workflow_steps(session, workspace_id, definition.id, payload),
        )
    if publish:
        run(engine, lambda session: publish_workflow_definition(session, workspace_id, definition.id))
    with Session(engine, expire_on_commit=False) as session:
        stored = session.get(WorkflowDefinition, definition.id)
        assert stored is not None
        session.expunge(stored)
        return stored


def add_published_without_steps(engine, workspace_id: UUID) -> WorkflowDefinition:
    def _action(session: Session) -> WorkflowDefinition:
        definition = WorkflowDefinition(
            workspace_id=workspace_id,
            slug=slug("empty"),
            version=1,
            title="空模板",
            status="published",
        )
        session.add(definition)
        session.flush()
        return definition

    return run(engine, _action)


def add_instance(engine, workspace_id: UUID, idea_id: UUID, definition_id: UUID):
    return run(
        engine,
        lambda session: create_workflow_instance(
            session,
            workspace_id,
            idea_id,
            WorkflowInstanceCreate(workflow_definition_id=definition_id),
        ),
    )


def idea_row(engine, idea_id: UUID) -> dict[str, object]:
    with Session(engine) as session:
        idea = session.get(ContentIdea, idea_id)
        assert idea is not None
        return {
            "id": idea.id,
            "workspace_id": idea.workspace_id,
            "project_id": idea.project_id,
            "title": idea.title,
            "brief": idea.brief,
            "status": idea.status,
            "created_at": idea.created_at,
            "updated_at": idea.updated_at,
        }


def definition_row(engine, definition_id: UUID) -> dict[str, object]:
    with Session(engine) as session:
        definition = session.get(WorkflowDefinition, definition_id)
        assert definition is not None
        steps = session.scalars(
            select(WorkflowStep)
            .where(WorkflowStep.workflow_definition_id == definition_id)
            .order_by(WorkflowStep.position.asc(), WorkflowStep.id.asc())
        ).all()
        return {
            "id": definition.id,
            "workspace_id": definition.workspace_id,
            "slug": definition.slug,
            "version": definition.version,
            "title": definition.title,
            "description": definition.description,
            "status": definition.status,
            "created_at": definition.created_at,
            "updated_at": definition.updated_at,
            "steps": [
                (
                    step.id,
                    step.position,
                    step.step_key,
                    step.title,
                    step.role,
                    step.executor_kind,
                    step.prompt_key,
                )
                for step in steps
            ],
        }


def instance_count(engine, *, idea_id: UUID | None = None) -> int:
    with Session(engine) as session:
        rows = session.scalars(select(WorkflowInstance)).all()
        if idea_id is not None:
            rows = [row for row in rows if row.content_idea_id == idea_id]
        return len(list(rows))


def idea_count(engine, title: str) -> int:
    with Session(engine) as session:
        rows = session.scalars(select(ContentIdea).where(ContentIdea.title == title)).all()
        return len(list(rows))
