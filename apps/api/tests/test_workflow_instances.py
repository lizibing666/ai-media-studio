"""Workflow instance service and API tests on an isolated PostgreSQL."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import WorkflowInstance, WorkflowStepRun
from app.schemas.workflow_instance import WorkflowInstanceCreate
from app.services.content_ideas import archive_content_idea
from app.services.projects import archive_project
from app.services.workflow_definitions import (
    WorkflowDefinitionEmptyError,
    archive_workflow_definition,
    create_workflow_definition_version,
    publish_workflow_definition,
)
from app.services.workflow_instances import (
    WorkflowDefinitionNotPublishedError,
    create_workflow_instance,
    get_workflow_instance,
)
from app.services.workflow_locks import (
    WorkflowDefinitionNotFoundError,
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
)
from tests.workflow_factory import (
    add_definition,
    add_idea,
    add_instance,
    add_project,
    add_published_without_steps,
    add_workspace,
    definition_row,
    instance_count,
    run,
    step,
)


def _run_count(engine, instance_id) -> int:
    with Session(engine) as session:
        total = session.scalar(
            select(func.count())
            .select_from(WorkflowStepRun)
            .where(WorkflowStepRun.workflow_instance_id == instance_id)
        )
        return int(total or 0)


def test_published_definition_creates_a_pinned_instance(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="可运行选题")
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        title="发布模板",
        steps=[
            step(2, "revise", "修改"),
            step(1, "write", "写作", prompt_key="prompts/writer.md"),
        ],
        publish=True,
    )
    created = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/workflow-instances",
        json={"workflow_definition_id": str(definition.id)},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "draft"
    assert body["workflow_definition_id"] == str(definition.id)
    assert body["definition_version"] == 1
    assert body["definition_slug"] == definition.slug
    assert body["started_at"] is None
    assert body["finished_at"] is None
    assert [item["position"] for item in body["steps"]] == [1, 2]
    assert body["latest_step_runs"] == []
    assert "video_task_id" not in body
    assert _run_count(workflow_pg.engine, body["id"]) == 0

    detail = workflow_client.get(f"/api/v1/workflow-instances/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["workflow_definition_id"] == str(definition.id)
    listed = workflow_client.get(f"/api/v1/content-ideas/{idea.id}/workflow-instances")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [body["id"]]

    with Session(workflow_pg.engine) as session:
        stored = session.get(WorkflowInstance, body["id"])
        assert stored is not None
        assert stored.workflow_definition_id == definition.id
        assert stored.project_id == project.id
        assert stored.content_idea_id == idea.id
        assert stored.status == "draft"
        assert stored.started_at is None
        assert stored.finished_at is None


def test_draft_and_empty_definitions_cannot_create_instances(workflow_pg) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id)
    draft = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
    )
    with pytest.raises(WorkflowDefinitionNotPublishedError):
        run(
            workflow_pg.engine,
            lambda session: create_workflow_instance(
                session,
                workflow_pg.workspace_id,
                idea.id,
                WorkflowInstanceCreate(workflow_definition_id=draft.id),
            ),
        )
    assert instance_count(workflow_pg.engine, idea_id=idea.id) == 0

    empty = add_published_without_steps(workflow_pg.engine, workflow_pg.workspace_id)
    with pytest.raises(WorkflowDefinitionEmptyError):
        run(
            workflow_pg.engine,
            lambda session: create_workflow_instance(
                session,
                workflow_pg.workspace_id,
                idea.id,
                WorkflowInstanceCreate(workflow_definition_id=empty.id),
            ),
        )
    assert instance_count(workflow_pg.engine, idea_id=idea.id) == 0
    assert definition_row(workflow_pg.engine, empty.id)["status"] == "published"
    assert definition_row(workflow_pg.engine, empty.id)["steps"] == []


def test_archived_project_and_idea_reject_instances(workflow_pg) -> None:
    active = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, active.id, title="随后归档")
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    run(
        workflow_pg.engine,
        lambda session: archive_project(session, workflow_pg.workspace_id, active.id),
    )
    with pytest.raises(WorkflowProjectArchivedError):
        run(
            workflow_pg.engine,
            lambda session: create_workflow_instance(
                session,
                workflow_pg.workspace_id,
                idea.id,
                WorkflowInstanceCreate(workflow_definition_id=definition.id),
            ),
        )
    assert instance_count(workflow_pg.engine, idea_id=idea.id) == 0

    open_project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    closed_idea = add_idea(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        open_project.id,
        title="选题已归档",
    )
    run(
        workflow_pg.engine,
        lambda session: archive_content_idea(
            session,
            workflow_pg.workspace_id,
            closed_idea.id,
        ),
    )
    with pytest.raises(WorkflowIdeaArchivedError):
        run(
            workflow_pg.engine,
            lambda session: create_workflow_instance(
                session,
                workflow_pg.workspace_id,
                closed_idea.id,
                WorkflowInstanceCreate(workflow_definition_id=definition.id),
            ),
        )
    assert instance_count(workflow_pg.engine, idea_id=closed_idea.id) == 0


def test_cross_workspace_definition_or_idea_is_rejected(workflow_pg) -> None:
    other = add_workspace(workflow_pg.engine)
    local_project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    local_idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, local_project.id)
    foreign_definition = add_definition(
        workflow_pg.engine,
        other.id,
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    with pytest.raises(WorkflowDefinitionNotFoundError):
        run(
            workflow_pg.engine,
            lambda session: create_workflow_instance(
                session,
                workflow_pg.workspace_id,
                local_idea.id,
                WorkflowInstanceCreate(workflow_definition_id=foreign_definition.id),
            ),
        )
    assert instance_count(workflow_pg.engine, idea_id=local_idea.id) == 0

    foreign_project = add_project(workflow_pg.engine, other.id)
    foreign_idea = add_idea(workflow_pg.engine, other.id, foreign_project.id, title="外部选题")
    local_definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    with pytest.raises(WorkflowIdeaNotFoundError):
        run(
            workflow_pg.engine,
            lambda session: create_workflow_instance(
                session,
                workflow_pg.workspace_id,
                foreign_idea.id,
                WorkflowInstanceCreate(workflow_definition_id=local_definition.id),
            ),
        )
    assert instance_count(workflow_pg.engine, idea_id=foreign_idea.id) == 0
    assert definition_row(workflow_pg.engine, foreign_definition.id)["status"] == "published"


def test_instance_keeps_the_definition_version_it_was_created_with(workflow_pg) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id)
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        title="第一版",
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    created = add_instance(workflow_pg.engine, workflow_pg.workspace_id, idea.id, definition.id)
    instance_id = created.instance.id
    original = definition_row(workflow_pg.engine, definition.id)
    newer_id = run(
        workflow_pg.engine,
        lambda session: create_workflow_definition_version(
            session,
            workflow_pg.workspace_id,
            definition.id,
        ).definition.id,
    )
    assert definition_row(workflow_pg.engine, definition.id) == original
    run(
        workflow_pg.engine,
        lambda session: archive_workflow_definition(
            session,
            workflow_pg.workspace_id,
            definition.id,
        ),
    )
    run(
        workflow_pg.engine,
        lambda session: publish_workflow_definition(
            session,
            workflow_pg.workspace_id,
            newer_id,
        ),
    )
    with Session(workflow_pg.engine) as session:
        stored = session.get(WorkflowInstance, instance_id)
        assert stored is not None
        assert stored.workflow_definition_id == definition.id
    assert definition_row(workflow_pg.engine, definition.id)["version"] == 1
    assert definition_row(workflow_pg.engine, definition.id)["status"] == "archived"
    assert definition_row(workflow_pg.engine, newer_id)["version"] == 2
    assert definition_row(workflow_pg.engine, newer_id)["status"] == "published"
    detail = run(
        workflow_pg.engine,
        lambda session: get_workflow_instance(session, workflow_pg.workspace_id, instance_id),
    )
    assert detail.definition_version == 1
    assert detail.instance.workflow_definition_id == definition.id
    assert _run_count(workflow_pg.engine, instance_id) == 0


def test_create_locks_project_idea_definition_then_instance(
    workflow_pg,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.workflow_instances as instances

    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id)
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    calls: list[str] = []

    def wrap(name: str, fn):
        def spy(*args, **kwargs):
            calls.append(name)
            return fn(*args, **kwargs)

        return spy

    monkeypatch.setattr(instances, "lock_project", wrap("project", instances.lock_project))
    monkeypatch.setattr(
        instances,
        "lock_content_idea",
        wrap("content_idea", instances.lock_content_idea),
    )
    monkeypatch.setattr(
        instances,
        "lock_workflow_definition",
        wrap("workflow_definition", instances.lock_workflow_definition),
    )
    monkeypatch.setattr(
        instances,
        "lock_workflow_instance",
        wrap("workflow_instance", instances.lock_workflow_instance),
    )
    created = run(
        workflow_pg.engine,
        lambda session: create_workflow_instance(
            session,
            workflow_pg.workspace_id,
            idea.id,
            WorkflowInstanceCreate(workflow_definition_id=definition.id),
        ),
    )
    assert calls == ["project", "content_idea", "workflow_definition", "workflow_instance"]
    assert not hasattr(instances, "lock_step_runs")
    assert created.instance.workflow_definition_id == definition.id


def test_create_failure_rolls_the_transaction_back(
    workflow_pg,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="回滚实例")
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    real_flush = Session.flush

    def boom(self: Session, *args, **kwargs):
        pending = [obj for obj in self.new if isinstance(obj, WorkflowInstance)]
        real_flush(self, *args, **kwargs)
        if pending:
            raise RuntimeError("forced instance failure")

    monkeypatch.setattr(Session, "flush", boom)
    before = instance_count(workflow_pg.engine, idea_id=idea.id)
    with pytest.raises(RuntimeError, match="forced instance failure"):
        run(
            workflow_pg.engine,
            lambda session: create_workflow_instance(
                session,
                workflow_pg.workspace_id,
                idea.id,
                WorkflowInstanceCreate(workflow_definition_id=definition.id),
            ),
        )
    assert instance_count(workflow_pg.engine, idea_id=idea.id) == before
    with Session(workflow_pg.engine) as session:
        runs = session.scalar(select(func.count()).select_from(WorkflowStepRun))
    assert int(runs or 0) == 0


def test_api_rejects_workspace_id_and_a_draft_template(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id)
    draft = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
    )
    rejected = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/workflow-instances",
        json={"workflow_definition_id": str(draft.id), "workspace_id": str(uuid4())},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "workspace_id_not_allowed"
    draft_only = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/workflow-instances",
        json={"workflow_definition_id": str(draft.id)},
    )
    assert draft_only.status_code == 422
    assert draft_only.json()["detail"]["code"] == "workflow_definition_not_published"
    assert instance_count(workflow_pg.engine, idea_id=idea.id) == 0
    missing = workflow_client.get(f"/api/v1/workflow-instances/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "workflow_instance_not_found"
