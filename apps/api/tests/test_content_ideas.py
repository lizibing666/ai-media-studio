"""Content idea service and API tests on an isolated PostgreSQL 16.16 database."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import ContentIdea
from app.schemas.content_idea import ContentIdeaCreate, ContentIdeaUpdate
from app.services.content_ideas import (
    archive_content_idea,
    create_content_idea,
    update_content_idea,
)
from app.services.projects import archive_project
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
    WorkflowProjectNotFoundError,
)
from tests.workflow_factory import add_idea, add_project, add_workspace, idea_count, idea_row, run


def test_throwaway_database_is_isolated(workflow_pg) -> None:
    assert workflow_pg.url.startswith("postgresql+psycopg://wf_b21@127.0.0.1:")
    assert workflow_pg.database.startswith("wf6d3b_")
    assert ":5432/" not in workflow_pg.url
    assert "PostgreSQL 16.16" in workflow_pg.version


def test_create_get_update_and_archive_idea(workflow_client: TestClient, workflow_pg) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="海边")
    created = workflow_client.post(
        f"/api/v1/projects/{project.id}/content-ideas",
        json={"title": "晨雾码头", "brief": "第一版", "status": "active"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["workspace_id"] == str(workflow_pg.workspace_id)
    assert body["project_id"] == str(project.id)
    assert body["status"] == "active"
    stored = idea_row(workflow_pg.engine, body["id"])
    assert stored["title"] == "晨雾码头"
    assert stored["brief"] == "第一版"
    assert stored["status"] == "active"

    detail = workflow_client.get(f"/api/v1/content-ideas/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["title"] == "晨雾码头"

    listed = workflow_client.get(f"/api/v1/projects/{project.id}/content-ideas")
    assert listed.status_code == 200
    assert body["id"] in {item["id"] for item in listed.json()["items"]}

    updated = workflow_client.patch(
        f"/api/v1/content-ideas/{body['id']}",
        json={"title": "新标题", "brief": None},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "新标题"
    assert updated.json()["brief"] is None
    stored = idea_row(workflow_pg.engine, body["id"])
    assert stored["title"] == "新标题"
    assert stored["brief"] is None
    assert stored["status"] == "active"

    archived = workflow_client.post(f"/api/v1/content-ideas/{body['id']}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    stored = idea_row(workflow_pg.engine, body["id"])
    assert stored["status"] == "archived"
    assert stored["title"] == "新标题"
    updated_at = stored["updated_at"]

    repeated = workflow_client.post(f"/api/v1/content-ideas/{body['id']}/archive")
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "archived"
    assert idea_row(workflow_pg.engine, body["id"])["updated_at"] == updated_at

    hidden = workflow_client.get(f"/api/v1/projects/{project.id}/content-ideas")
    assert body["id"] not in {item["id"] for item in hidden.json()["items"]}
    only_archived = workflow_client.get(
        f"/api/v1/projects/{project.id}/content-ideas",
        params={"status": "archived"},
    )
    assert body["id"] in {item["id"] for item in only_archived.json()["items"]}


def test_cross_workspace_idea_is_rejected(workflow_client: TestClient, workflow_pg) -> None:
    other = add_workspace(workflow_pg.engine)
    foreign_project = add_project(workflow_pg.engine, other.id, title="外部项目")
    foreign = add_idea(workflow_pg.engine, other.id, foreign_project.id, title="外部选题")
    original = idea_row(workflow_pg.engine, foreign.id)
    local_project = add_project(workflow_pg.engine, workflow_pg.workspace_id)

    missing = workflow_client.get(f"/api/v1/content-ideas/{foreign.id}")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "content_idea_not_found"
    denied = workflow_client.patch(
        f"/api/v1/content-ideas/{foreign.id}",
        json={"title": "被改掉"},
    )
    assert denied.status_code == 404
    archived = workflow_client.post(f"/api/v1/content-ideas/{foreign.id}/archive")
    assert archived.status_code == 404
    assert idea_row(workflow_pg.engine, foreign.id) == original

    with pytest.raises(WorkflowProjectNotFoundError):
        run(
            workflow_pg.engine,
            lambda session: create_content_idea(
                session,
                workflow_pg.workspace_id,
                foreign_project.id,
                ContentIdeaCreate(title="越权选题", status="active"),
            ),
        )
    assert idea_count(workflow_pg.engine, "越权选题") == 0

    listed = workflow_client.get(f"/api/v1/projects/{foreign_project.id}/content-ideas")
    assert listed.status_code == 404
    assert listed.json()["detail"]["code"] == "project_not_found"
    local_only = workflow_client.get(f"/api/v1/projects/{local_project.id}/content-ideas")
    assert local_only.status_code == 200
    assert all(item["project_id"] == str(local_project.id) for item in local_only.json()["items"])


def test_other_project_does_not_list_the_idea(workflow_client: TestClient, workflow_pg) -> None:
    first = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="甲")
    second = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="乙")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, first.id, title="只属于甲")
    listed = workflow_client.get(f"/api/v1/projects/{second.id}/content-ideas")
    assert listed.status_code == 200
    assert str(idea.id) not in {item["id"] for item in listed.json()["items"]}
    missing = workflow_client.get(f"/api/v1/projects/{uuid4()}/content-ideas")
    assert missing.status_code == 404


def test_archived_project_rejects_idea_writes(workflow_client: TestClient, workflow_pg) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, status="archived")
    created = workflow_client.post(
        f"/api/v1/projects/{project.id}/content-ideas",
        json={"title": "不该出现", "status": "draft"},
    )
    assert created.status_code == 422
    assert created.json()["detail"]["code"] == "project_archived"
    assert idea_count(workflow_pg.engine, "不该出现") == 0

    active = add_project(workflow_pg.engine, workflow_pg.workspace_id, status="active")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, active.id, title="待保护")
    run(
        workflow_pg.engine,
        lambda session: archive_project(session, workflow_pg.workspace_id, active.id),
    )
    original = idea_row(workflow_pg.engine, idea.id)

    updated = workflow_client.patch(
        f"/api/v1/content-ideas/{idea.id}",
        json={"title": "改归档项目"},
    )
    assert updated.status_code == 422
    assert updated.json()["detail"]["code"] == "project_archived"
    archived = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/archive")
    assert archived.status_code == 422
    assert archived.json()["detail"]["code"] == "project_archived"
    assert idea_row(workflow_pg.engine, idea.id) == original


def test_archived_idea_rejects_update(workflow_client: TestClient, workflow_pg) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="已归档选题")
    assert workflow_client.post(f"/api/v1/content-ideas/{idea.id}/archive").status_code == 200
    original = idea_row(workflow_pg.engine, idea.id)
    updated = workflow_client.patch(
        f"/api/v1/content-ideas/{idea.id}",
        json={"title": "不能改", "brief": "也不能改"},
    )
    assert updated.status_code == 422
    assert updated.json()["detail"]["code"] == "content_idea_archived"
    assert idea_row(workflow_pg.engine, idea.id) == original
    with pytest.raises(WorkflowIdeaArchivedError):
        run(
            workflow_pg.engine,
            lambda session: update_content_idea(
                session,
                workflow_pg.workspace_id,
                idea.id,
                ContentIdeaUpdate(title="服务层也不能改"),
            ),
        )
    assert idea_row(workflow_pg.engine, idea.id) == original


def test_client_cannot_set_workspace_or_archived_status(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    rejected = workflow_client.post(
        f"/api/v1/projects/{project.id}/content-ideas",
        json={"title": "越权", "workspace_id": str(uuid4())},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "workspace_id_not_allowed"
    assert idea_count(workflow_pg.engine, "越权") == 0
    archived = workflow_client.post(
        f"/api/v1/projects/{project.id}/content-ideas",
        json={"title": "直接归档", "status": "archived"},
    )
    assert archived.status_code == 422
    assert idea_count(workflow_pg.engine, "直接归档") == 0
    query = workflow_client.get(
        f"/api/v1/projects/{project.id}/content-ideas",
        params={"workspace_id": str(uuid4())},
    )
    assert query.status_code == 422
    assert query.json()["detail"]["code"] == "workspace_id_not_allowed"


def test_update_locks_project_before_idea(workflow_pg, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.content_ideas as ideas

    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="锁顺序")
    calls: list[str] = []
    real_project = ideas.lock_project
    real_idea = ideas.lock_content_idea

    def spy_project(*args, **kwargs):
        calls.append("project")
        return real_project(*args, **kwargs)

    def spy_idea(*args, **kwargs):
        calls.append("content_idea")
        return real_idea(*args, **kwargs)

    monkeypatch.setattr(ideas, "lock_project", spy_project)
    monkeypatch.setattr(ideas, "lock_content_idea", spy_idea)
    updated = run(
        workflow_pg.engine,
        lambda session: update_content_idea(
            session,
            workflow_pg.workspace_id,
            idea.id,
            ContentIdeaUpdate(title="锁后的标题"),
        ),
    )
    assert calls == ["project", "content_idea"]
    assert updated.title == "锁后的标题"
    assert idea_row(workflow_pg.engine, idea.id)["title"] == "锁后的标题"


def test_create_failure_rolls_back(workflow_pg, monkeypatch: pytest.MonkeyPatch) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id)
    real_flush = Session.flush

    def boom(self: Session, *args, **kwargs):
        pending = [obj for obj in self.new if isinstance(obj, ContentIdea)]
        real_flush(self, *args, **kwargs)
        if pending:
            raise RuntimeError("forced idea failure")

    monkeypatch.setattr(Session, "flush", boom)
    with pytest.raises(RuntimeError, match="forced idea failure"):
        run(
            workflow_pg.engine,
            lambda session: create_content_idea(
                session,
                workflow_pg.workspace_id,
                project.id,
                ContentIdeaCreate(title="回滚选题", status="draft"),
            ),
        )
    assert idea_count(workflow_pg.engine, "回滚选题") == 0


def test_missing_idea_and_other_workspace_service_lookup(workflow_pg) -> None:
    other = add_workspace(workflow_pg.engine)
    project = add_project(workflow_pg.engine, other.id)
    idea = add_idea(workflow_pg.engine, other.id, project.id, title="别人的")
    with pytest.raises(WorkflowIdeaNotFoundError):
        run(
            workflow_pg.engine,
            lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id),
        )
    assert idea_row(workflow_pg.engine, idea.id)["status"] == "active"
    archived_project = add_project(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        status="archived",
    )
    with pytest.raises(WorkflowProjectArchivedError):
        run(
            workflow_pg.engine,
            lambda session: create_content_idea(
                session,
                workflow_pg.workspace_id,
                archived_project.id,
                ContentIdeaCreate(title="归档项目服务拒绝"),
            ),
        )
    assert idea_count(workflow_pg.engine, "归档项目服务拒绝") == 0
