"""Workflow definition service and API tests on an isolated PostgreSQL."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.schemas.workflow_definition import (
    WorkflowDefinitionUpdate,
    WorkflowStepInput,
    WorkflowStepsReplace,
)
from app.services.workflow_definitions import (
    WorkflowDefinitionNotDraftError,
    WorkflowDefinitionPublishedConflictError,
    WorkflowStepInvalidError,
    create_workflow_definition_version,
    publish_workflow_definition,
    replace_workflow_steps,
    update_workflow_definition,
)
from app.services.workflow_locks import WorkflowDefinitionNotFoundError
from tests.workflow_factory import (
    add_definition,
    add_workspace,
    definition_row,
    run,
    step,
)


def _steps(*items: dict) -> dict:
    return {"steps": list(items)}


def test_draft_can_be_created_edited_and_sorted(workflow_client: TestClient, workflow_pg) -> None:
    created = workflow_client.post(
        "/api/v1/workflow-definitions",
        json={"slug": f"draft-{uuid4().hex[:8]}", "title": "草稿模板", "description": "初稿"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "draft"
    assert body["version"] == 1
    assert body["workspace_id"] == str(workflow_pg.workspace_id)
    stored = definition_row(workflow_pg.engine, body["id"])
    assert stored["status"] == "draft"
    assert stored["version"] == 1
    assert stored["steps"] == []

    renamed = workflow_client.patch(
        f"/api/v1/workflow-definitions/{body['id']}",
        json={"title": "改过的草稿", "description": None},
    )
    assert renamed.status_code == 200, renamed.text
    assert definition_row(workflow_pg.engine, body["id"])["title"] == "改过的草稿"
    assert definition_row(workflow_pg.engine, body["id"])["description"] is None

    replaced = workflow_client.put(
        f"/api/v1/workflow-definitions/{body['id']}/steps",
        json=_steps(
            step(2, "revise", "修改", prompt_key="prompts/writer/script.md"),
            step(1, "draft", "起草", prompt_key="prompts/writer.md"),
        ),
    )
    assert replaced.status_code == 200, replaced.text
    positions = [item["position"] for item in replaced.json()["steps"]]
    assert positions == [1, 2]
    assert [item["step_key"] for item in replaced.json()["steps"]] == ["draft", "revise"]
    stored = definition_row(workflow_pg.engine, body["id"])
    assert [item[1] for item in stored["steps"]] == [1, 2]
    assert [item[2] for item in stored["steps"]] == ["draft", "revise"]
    assert stored["steps"][0][6] == "prompts/writer.md"


def test_publish_accepts_steps_and_rejects_an_empty_draft(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    empty = add_definition(workflow_pg.engine, workflow_pg.workspace_id, title="空的")
    rejected = workflow_client.post(f"/api/v1/workflow-definitions/{empty.id}/publish")
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "workflow_definition_empty"
    assert definition_row(workflow_pg.engine, empty.id)["status"] == "draft"

    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        title="可发布",
        steps=[step(1, "write", "写作")],
    )
    published = workflow_client.post(f"/api/v1/workflow-definitions/{definition.id}/publish")
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    assert definition_row(workflow_pg.engine, definition.id)["status"] == "published"
    listed = workflow_client.get(
        "/api/v1/workflow-definitions",
        params={"status": "published", "slug": definition.slug},
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [str(definition.id)]


def test_published_definition_is_immutable_and_new_version_keeps_it(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        title="已发布",
        steps=[step(1, "write", "写作", prompt_key="prompts/writer.md")],
        publish=True,
    )
    original = definition_row(workflow_pg.engine, definition.id)
    patched = workflow_client.patch(
        f"/api/v1/workflow-definitions/{definition.id}",
        json={"title": "覆盖标题"},
    )
    assert patched.status_code == 422
    assert patched.json()["detail"]["code"] == "workflow_definition_not_draft"
    replaced = workflow_client.put(
        f"/api/v1/workflow-definitions/{definition.id}/steps",
        json=_steps(step(1, "other", "另一套")),
    )
    assert replaced.status_code == 422
    assert replaced.json()["detail"]["code"] == "workflow_definition_not_draft"
    assert definition_row(workflow_pg.engine, definition.id) == original
    with pytest.raises(WorkflowDefinitionNotDraftError):
        run(
            workflow_pg.engine,
            lambda session: update_workflow_definition(
                session,
                workflow_pg.workspace_id,
                definition.id,
                WorkflowDefinitionUpdate(title="服务层覆盖"),
            ),
        )
    assert definition_row(workflow_pg.engine, definition.id) == original

    created = workflow_client.post(f"/api/v1/workflow-definitions/{definition.id}/new-version")
    assert created.status_code == 201, created.text
    newer = created.json()
    assert newer["id"] != str(definition.id)
    assert newer["version"] == 2
    assert newer["status"] == "draft"
    assert newer["title"] == "已发布"
    assert [item["step_key"] for item in newer["steps"]] == ["write"]
    assert newer["steps"][0]["id"] != str(original["steps"][0][0])
    assert definition_row(workflow_pg.engine, definition.id) == original
    renamed = workflow_client.patch(
        f"/api/v1/workflow-definitions/{newer['id']}",
        json={"title": "第二版草稿"},
    )
    assert renamed.status_code == 200
    assert definition_row(workflow_pg.engine, definition.id)["title"] == "已发布"
    assert definition_row(workflow_pg.engine, newer["id"])["title"] == "第二版草稿"

    conflict = workflow_client.post(f"/api/v1/workflow-definitions/{newer['id']}/publish")
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "workflow_definition_published_conflict"
    assert definition_row(workflow_pg.engine, definition.id)["status"] == "published"
    assert definition_row(workflow_pg.engine, newer["id"])["status"] == "draft"


def test_definitions_are_isolated_by_workspace(workflow_client: TestClient, workflow_pg) -> None:
    other = add_workspace(workflow_pg.engine)
    foreign = add_definition(
        workflow_pg.engine,
        other.id,
        title="外部模板",
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    original = definition_row(workflow_pg.engine, foreign.id)
    missing = workflow_client.get(f"/api/v1/workflow-definitions/{foreign.id}")
    assert missing.status_code == 404
    patched = workflow_client.patch(
        f"/api/v1/workflow-definitions/{foreign.id}",
        json={"title": "改外部"},
    )
    assert patched.status_code == 404
    listed = workflow_client.get("/api/v1/workflow-definitions", params={"slug": foreign.slug})
    assert listed.json()["total"] == 0
    assert definition_row(workflow_pg.engine, foreign.id) == original
    with pytest.raises(WorkflowDefinitionNotFoundError):
        run(
            workflow_pg.engine,
            lambda session: update_workflow_definition(
                session,
                workflow_pg.workspace_id,
                foreign.id,
                WorkflowDefinitionUpdate(title="服务层改外部"),
            ),
        )
    assert definition_row(workflow_pg.engine, foreign.id) == original


def test_invalid_steps_do_not_replace_existing_rows(workflow_client: TestClient, workflow_pg) -> None:
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
    )
    original = definition_row(workflow_pg.engine, definition.id)
    duplicate = workflow_client.put(
        f"/api/v1/workflow-definitions/{definition.id}/steps",
        json=_steps(step(1, "write", "甲"), step(1, "revise", "乙")),
    )
    assert duplicate.status_code == 422
    slash = workflow_client.put(
        f"/api/v1/workflow-definitions/{definition.id}/steps",
        json=_steps(step(1, "bad/key", "非法键")),
    )
    assert slash.status_code == 422
    prompt = workflow_client.put(
        f"/api/v1/workflow-definitions/{definition.id}/steps",
        json=_steps(step(1, "write", "写作", prompt_key="prompts/../secret.md")),
    )
    assert prompt.status_code == 422
    version = workflow_client.post(
        "/api/v1/workflow-definitions",
        json={"slug": f"no-ver-{uuid4().hex[:8]}", "title": "不能指定版本", "version": 9},
    )
    assert version.status_code == 422
    assert definition_row(workflow_pg.engine, definition.id) == original


def test_service_rejects_duplicate_steps_before_delete(workflow_pg) -> None:
    definition = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
    )
    original = definition_row(workflow_pg.engine, definition.id)
    forced = WorkflowStepsReplace.model_construct(
        steps=[
            WorkflowStepInput.model_construct(
                position=1,
                step_key="write",
                title="甲",
                role="writer",
                executor_kind="manual",
                prompt_key=None,
            ),
            WorkflowStepInput.model_construct(
                position=1,
                step_key="revise",
                title="乙",
                role="writer",
                executor_kind="manual",
                prompt_key=None,
            ),
        ]
    )
    with pytest.raises(WorkflowStepInvalidError):
        run(
            workflow_pg.engine,
            lambda session: replace_workflow_steps(
                session,
                workflow_pg.workspace_id,
                definition.id,
                forced,
            ),
        )
    assert definition_row(workflow_pg.engine, definition.id) == original


def test_definition_edit_locks_only_the_definition(workflow_pg, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.workflow_definitions as definitions

    definition = add_definition(workflow_pg.engine, workflow_pg.workspace_id, title="只锁模板")
    calls: list[str] = []
    real = definitions.lock_workflow_definition

    def spy(*args, **kwargs):
        calls.append("workflow_definition")
        return real(*args, **kwargs)

    monkeypatch.setattr(definitions, "lock_workflow_definition", spy)
    run(
        workflow_pg.engine,
        lambda session: update_workflow_definition(
            session,
            workflow_pg.workspace_id,
            definition.id,
            WorkflowDefinitionUpdate(title="锁后的模板"),
        ),
    )
    assert calls == ["workflow_definition"]
    assert "lock_project" not in definitions.__dict__
    assert definition_row(workflow_pg.engine, definition.id)["title"] == "锁后的模板"


def test_second_published_version_is_rejected_by_the_service(workflow_pg) -> None:
    from app.services.workflow_definitions import publish_workflow_definition

    first = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
        publish=True,
    )
    second = add_definition(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        steps=[step(1, "write", "写作")],
    )
    copied_id = run(
        workflow_pg.engine,
        lambda session: create_workflow_definition_version(
            session,
            workflow_pg.workspace_id,
            first.id,
        ).definition.id,
    )
    with pytest.raises(WorkflowDefinitionPublishedConflictError):
        run(
            workflow_pg.engine,
            lambda session: publish_workflow_definition(
                session,
                workflow_pg.workspace_id,
                copied_id,
            ),
        )
    assert definition_row(workflow_pg.engine, first.id)["status"] == "published"
    assert definition_row(workflow_pg.engine, copied_id)["status"] == "draft"
    assert definition_row(workflow_pg.engine, second.id)["status"] == "draft"
