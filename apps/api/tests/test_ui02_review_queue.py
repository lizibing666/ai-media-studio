"""UI-02 review queue and timestamp fields. Uses the throwaway workflow database."""

from tests.workflow_factory import add_idea, add_project
from app.schemas.artifact_version import ArtifactVersionCreate
from app.services.artifact_versions import create_idea_artifact_version, submit_artifact_version
from tests.workflow_factory import run


def _payload(title: str) -> ArtifactVersionCreate:
    return ArtifactVersionCreate(
        artifact_type="script",
        artifact_key="episode",
        title=title,
        content_format="plain_text",
        body=title,
    )


def test_workspace_review_queue_lists_submitted_from_every_project(workflow_client, workflow_pg) -> None:
    first = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="项目甲")
    second = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="项目乙")
    idea_a = add_idea(workflow_pg.engine, workflow_pg.workspace_id, first.id, title="选题甲")
    idea_b = add_idea(workflow_pg.engine, workflow_pg.workspace_id, second.id, title="选题乙")
    draft = run(
        workflow_pg.engine,
        lambda session: create_idea_artifact_version(
            session, workflow_pg.workspace_id, idea_a.id, _payload("草稿稿件")
        ),
    )
    submitted_a = run(
        workflow_pg.engine,
        lambda session: create_idea_artifact_version(
            session, workflow_pg.workspace_id, idea_a.id, _payload("待审甲")
        ),
    )
    submitted_b = run(
        workflow_pg.engine,
        lambda session: create_idea_artifact_version(
            session, workflow_pg.workspace_id, idea_b.id, _payload("待审乙")
        ),
    )
    run(
        workflow_pg.engine,
        lambda session: submit_artifact_version(session, workflow_pg.workspace_id, submitted_a.id),
    )
    run(
        workflow_pg.engine,
        lambda session: submit_artifact_version(session, workflow_pg.workspace_id, submitted_b.id),
    )

    listed = workflow_client.get("/api/v1/artifact-versions", params={"status": "submitted"})
    assert listed.status_code == 200, listed.text
    body = listed.json()
    ids = {item["id"] for item in body["items"]}
    assert str(submitted_a.id) in ids
    assert str(submitted_b.id) in ids
    assert str(draft.id) not in ids
    assert body["total"] >= 2
    titles = {item["project_title"] for item in body["items"]}
    assert "项目甲" in titles
    assert "项目乙" in titles
    for item in body["items"]:
        assert item["status"] == "submitted"
        assert item["created_at"]
        assert item["updated_at"]
        assert item["idea_title"]

    detail = workflow_client.get(f"/api/v1/artifact-versions/{submitted_a.id}")
    assert detail.status_code == 200
    assert detail.json()["created_at"]
    assert detail.json()["updated_at"]

    instances = workflow_client.get("/api/v1/workflow-instances")
    assert instances.status_code == 200
    for item in instances.json()["items"]:
        assert "started_at" in item
        assert "finished_at" in item
        assert "updated_at" in item
