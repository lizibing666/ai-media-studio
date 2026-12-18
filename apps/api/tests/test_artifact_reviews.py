"""Artifact version chain and human review tests on an isolated PostgreSQL."""

import re
from pathlib import Path
from threading import Barrier, Thread
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ArtifactVersion, ReviewRecord
from app.schemas.artifact_version import ArtifactVersionCreate
from app.schemas.review_record import ReviewCreate
from app.services.artifact_versions import (
    ArtifactNotDraftError,
    ArtifactNotFoundError,
    create_idea_artifact_version,
    get_artifact_version,
    list_artifact_versions,
    submit_artifact_version,
)
from app.services.content_ideas import archive_content_idea
from app.services.projects import archive_project
from app.services.review_records import (
    ReviewNotApplicableError,
    create_review,
    list_reviews,
)
from app.services.workflow_locks import (
    WorkflowIdeaArchivedError,
    WorkflowIdeaNotFoundError,
    WorkflowProjectArchivedError,
)
from tests.workflow_factory import add_idea, add_project, add_workspace, run

_CONTENT_COLUMNS = (
    "title",
    "body",
    "content_format",
    "content_sha256",
    "asset_id",
    "artifact_type",
    "artifact_key",
    "version",
    "project_id",
    "content_idea_id",
    "workflow_instance_id",
    "producing_step_run_id",
    "parent_version_id",
)


def _pair(workflow_pg):
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="成果项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="成果选题")
    return project, idea


def _payload(body: str, key: str = "episode") -> ArtifactVersionCreate:
    return ArtifactVersionCreate(
        artifact_type="script",
        artifact_key=key,
        title="稿件",
        content_format="plain_text",
        body=body,
    )


def _create(engine, workspace_id, idea_id, body: str, key: str = "episode"):
    return run(
        engine,
        lambda session: create_idea_artifact_version(
            session,
            workspace_id,
            idea_id,
            _payload(body, key),
        ),
    )


def _stored(engine, artifact_id) -> ArtifactVersion:
    with Session(engine) as session:
        row = session.get(ArtifactVersion, artifact_id)
        assert row is not None
        session.expunge(row)
        return row


def _review_count(engine, artifact_id) -> int:
    with Session(engine) as session:
        rows = session.scalars(
            select(ReviewRecord).where(ReviewRecord.artifact_version_id == artifact_id)
        ).all()
        return len(list(rows))


def test_version_chain_is_contiguous_and_content_is_immutable(workflow_pg) -> None:
    _project, idea = _pair(workflow_pg)
    first = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "第一稿")
    assert first.version == 1
    assert first.parent_version_id is None
    assert first.status == "draft"
    assert first.id != first.parent_version_id

    submitted = run(
        workflow_pg.engine,
        lambda session: submit_artifact_version(session, workflow_pg.workspace_id, first.id),
    )
    assert submitted.status == "submitted"
    assert submitted.body == "第一稿"
    accepted = run(
        workflow_pg.engine,
        lambda session: create_review(
            session,
            workflow_pg.workspace_id,
            first.id,
            ReviewCreate(decision="approve", apply=True, reviewer_role="reviewer"),
        ),
    )
    assert accepted.artifact_version_id == first.id
    assert accepted.reviewer_kind == "human"
    assert accepted.reviewer_ref == "local"
    assert accepted.source_step_run_id is None
    assert _stored(workflow_pg.engine, first.id).status == "accepted"

    second = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "第二稿")
    third = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "第三稿")
    other = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "另一份", key="notes")
    assert [second.version, third.version, other.version] == [2, 3, 1]
    assert second.parent_version_id == first.id
    assert third.parent_version_id == second.id
    assert third.parent_version_id != first.id
    assert other.parent_version_id is None
    assert second.status == "draft"
    original = _stored(workflow_pg.engine, first.id)
    assert original.body == "第一稿"
    assert original.title == "稿件"
    assert original.status == "accepted"
    assert original.parent_version_id is None

    with pytest.raises(ArtifactNotDraftError):
        run(
            workflow_pg.engine,
            lambda session: submit_artifact_version(session, workflow_pg.workspace_id, first.id),
        )
    with pytest.raises(ReviewNotApplicableError):
        run(
            workflow_pg.engine,
            lambda session: create_review(
                session,
                workflow_pg.workspace_id,
                first.id,
                ReviewCreate(
                    decision="request_changes",
                    comment="不能再改已通过的版本",
                    apply=True,
                    reviewer_role="reviewer",
                ),
            ),
        )
    assert _stored(workflow_pg.engine, first.id).body == "第一稿"
    assert _review_count(workflow_pg.engine, first.id) == 1
    history, total = run(
        workflow_pg.engine,
        lambda session: list_artifact_versions(
            session,
            workflow_pg.workspace_id,
            idea.id,
            artifact_type="script",
            artifact_key="episode",
            page=1,
            page_size=20,
        ),
    )
    assert total == 3
    assert [row.version for row in history] == [1, 2, 3]


def test_status_updates_do_not_name_content_columns() -> None:
    root = Path(__file__).resolve().parents[1] / "app" / "services"
    for name in ("artifact_versions.py", "review_records.py"):
        source = (root / name).read_text(encoding="utf-8")
        blocks = re.findall(r"\.values\((.*?)\)", source, flags=re.S)
        assert blocks
        for block in blocks:
            assert "status" in block
            assert "updated_at" in block
            for column in _CONTENT_COLUMNS:
                assert column not in block


def test_database_rejects_a_self_parent_and_a_duplicate_version(workflow_pg) -> None:
    _project, idea = _pair(workflow_pg)
    first = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "原正文")

    def _duplicate(session: Session) -> None:
        session.add(
            ArtifactVersion(
                workspace_id=workflow_pg.workspace_id,
                project_id=first.project_id,
                content_idea_id=idea.id,
                artifact_type="script",
                artifact_key="episode",
                version=1,
                title="重复",
                content_format="plain_text",
                body="另一份",
                status="draft",
            )
        )
        session.flush()

    with pytest.raises(IntegrityError):
        run(workflow_pg.engine, _duplicate)

    def _self_parent(session: Session) -> None:
        row = session.get(ArtifactVersion, first.id)
        assert row is not None
        row.parent_version_id = row.id
        session.flush()

    with pytest.raises(IntegrityError):
        run(workflow_pg.engine, _self_parent)
    assert _stored(workflow_pg.engine, first.id).body == "原正文"
    assert _stored(workflow_pg.engine, first.id).parent_version_id is None


def test_two_sessions_create_contiguous_versions(workflow_pg) -> None:
    _project, idea = _pair(workflow_pg)
    barrier = Barrier(2)
    created: list[int] = []

    def worker(body: str) -> None:
        def _action(session: Session):
            barrier.wait(timeout=5)
            return create_idea_artifact_version(
                session,
                workflow_pg.workspace_id,
                idea.id,
                _payload(body),
            )

        row = run(workflow_pg.engine, _action)
        created.append(row.version)

    threads = [Thread(target=worker, args=(f"并发{index}",)) for index in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert sorted(created) == [1, 2]
    rows, total = run(
        workflow_pg.engine,
        lambda session: list_artifact_versions(
            session,
            workflow_pg.workspace_id,
            idea.id,
            artifact_type="script",
            artifact_key="episode",
            page=1,
            page_size=20,
        ),
    )
    assert total == 2
    assert {row.body for row in rows} == {"并发1", "并发2"}


def test_review_stays_on_its_version_and_apply_false_does_not_change_status(workflow_pg) -> None:
    _project, idea = _pair(workflow_pg)
    first = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "待审")
    run(workflow_pg.engine, lambda session: submit_artifact_version(session, workflow_pg.workspace_id, first.id))
    note = run(
        workflow_pg.engine,
        lambda session: create_review(
            session,
            workflow_pg.workspace_id,
            first.id,
            ReviewCreate(
                decision="approve",
                comment="先留痕",
                apply=False,
                reviewer_role="writer",
            ),
        ),
    )
    assert _stored(workflow_pg.engine, first.id).status == "submitted"
    decision = run(
        workflow_pg.engine,
        lambda session: create_review(
            session,
            workflow_pg.workspace_id,
            first.id,
            ReviewCreate(
                decision="request_changes",
                comment="补充来源",
                apply=True,
                reviewer_role="reviewer",
            ),
        ),
    )
    assert _stored(workflow_pg.engine, first.id).status == "rejected"
    assert _stored(workflow_pg.engine, first.id).body == "待审"
    second = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "修改稿")
    stored_reviews = run(
        workflow_pg.engine,
        lambda session: list_reviews(session, workflow_pg.workspace_id, first.id),
    )
    assert [row.id for row in stored_reviews] == [note.id, decision.id]
    assert {row.artifact_version_id for row in stored_reviews} == {first.id}
    assert run(
        workflow_pg.engine,
        lambda session: list_reviews(session, workflow_pg.workspace_id, second.id),
    ) == []
    with pytest.raises(ValidationError):
        ReviewCreate(decision="request_changes", apply=True, reviewer_role="reviewer")


def test_two_sessions_cannot_apply_two_decisions(workflow_pg) -> None:
    _project, idea = _pair(workflow_pg)
    artifact = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "并发审核")
    run(
        workflow_pg.engine,
        lambda session: submit_artifact_version(session, workflow_pg.workspace_id, artifact.id),
    )
    barrier = Barrier(2)
    outcomes: list[str] = []

    def worker(decision: str, comment: str | None) -> None:
        def _action(session: Session):
            barrier.wait(timeout=5)
            return create_review(
                session,
                workflow_pg.workspace_id,
                artifact.id,
                ReviewCreate(
                    decision=decision,
                    comment=comment,
                    apply=True,
                    reviewer_role="reviewer",
                ),
            )

        try:
            record = run(workflow_pg.engine, _action)
            outcomes.append(record.decision)
        except ReviewNotApplicableError:
            outcomes.append("rejected")

    threads = [
        Thread(target=worker, args=("approve", None)),
        Thread(target=worker, args=("request_changes", "另一结论")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert len(outcomes) == 2
    assert outcomes.count("rejected") == 1
    winner = next(item for item in outcomes if item != "rejected")
    stored = _stored(workflow_pg.engine, artifact.id)
    assert stored.status == ("accepted" if winner == "approve" else "rejected")
    assert stored.body == "并发审核"
    assert _review_count(workflow_pg.engine, artifact.id) == 1


def test_archived_project_and_idea_reject_artifact_writes(workflow_pg) -> None:
    project, idea = _pair(workflow_pg)
    run(workflow_pg.engine, lambda session: archive_project(session, workflow_pg.workspace_id, project.id))
    with pytest.raises(WorkflowProjectArchivedError):
        _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "不能写")

    project, idea = _pair(workflow_pg)
    run(workflow_pg.engine, lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id))
    with pytest.raises(WorkflowIdeaArchivedError):
        _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "不能写")

    project, idea = _pair(workflow_pg)
    artifact = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "归档前")
    run(workflow_pg.engine, lambda session: archive_project(session, workflow_pg.workspace_id, project.id))
    with pytest.raises(WorkflowProjectArchivedError):
        run(
            workflow_pg.engine,
            lambda session: submit_artifact_version(session, workflow_pg.workspace_id, artifact.id),
        )
    assert _stored(workflow_pg.engine, artifact.id).status == "draft"

    _project, idea = _pair(workflow_pg)
    artifact = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "选题归档前")
    run(
        workflow_pg.engine,
        lambda session: submit_artifact_version(session, workflow_pg.workspace_id, artifact.id),
    )
    run(workflow_pg.engine, lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id))
    with pytest.raises(WorkflowIdeaArchivedError):
        run(
            workflow_pg.engine,
            lambda session: create_review(
                session,
                workflow_pg.workspace_id,
                artifact.id,
                ReviewCreate(decision="approve", apply=True, reviewer_role="reviewer"),
            ),
        )
    assert _stored(workflow_pg.engine, artifact.id).status == "submitted"
    assert _review_count(workflow_pg.engine, artifact.id) == 0


def test_workspace_isolation(workflow_pg) -> None:
    _project, idea = _pair(workflow_pg)
    artifact = _create(workflow_pg.engine, workflow_pg.workspace_id, idea.id, "仅本地")
    other = add_workspace(workflow_pg.engine)
    with pytest.raises(WorkflowIdeaNotFoundError):
        _create(workflow_pg.engine, other.id, idea.id, "越权")
    with pytest.raises(ArtifactNotFoundError):
        run(workflow_pg.engine, lambda session: get_artifact_version(session, other.id, artifact.id))
    with pytest.raises(ArtifactNotFoundError):
        run(workflow_pg.engine, lambda session: list_reviews(session, other.id, artifact.id))


def test_artifact_and_review_api(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    project, idea = _pair(workflow_pg)
    created = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/artifact-versions",
        json={
            "artifact_type": "script",
            "artifact_key": "episode",
            "title": "接口稿",
            "content_format": "plain_text",
            "body": "接口正文",
        },
    )
    assert created.status_code == 201, created.text
    artifact_id = created.json()["id"]
    assert created.json()["version"] == 1
    assert created.json()["project_id"] == str(project.id)
    assert created.json()["status"] == "draft"

    forged = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/artifact-versions",
        json={
            "artifact_type": "script",
            "artifact_key": "episode",
            "title": "接口稿",
            "content_format": "plain_text",
            "body": "跳号",
            "version": 4,
            "parent_version_id": artifact_id,
        },
    )
    assert forged.status_code == 422
    workspace = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/artifact-versions",
        json={
            "artifact_type": "script",
            "artifact_key": "episode",
            "title": "接口稿",
            "content_format": "plain_text",
            "body": "工作区",
            "workspace_id": str(uuid4()),
        },
    )
    assert workspace.status_code == 422
    assert workspace.json()["detail"]["code"] == "workspace_id_not_allowed"

    patched = workflow_client.patch(
        f"/api/v1/artifact-versions/{artifact_id}",
        json={"body": "改掉"},
    )
    assert patched.status_code == 405
    detail = workflow_client.get(f"/api/v1/artifact-versions/{artifact_id}")
    assert detail.status_code == 200
    assert detail.json()["body"] == "接口正文"

    missing_comment = workflow_client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={"decision": "request_changes", "apply": True, "reviewer_role": "reviewer"},
    )
    assert missing_comment.status_code == 422
    assert _review_count(workflow_pg.engine, artifact_id) == 0

    submitted = workflow_client.post(f"/api/v1/artifact-versions/{artifact_id}/submit", json={})
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "submitted"
    assert submitted.json()["body"] == "接口正文"

    noted = workflow_client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={
            "decision": "approve",
            "comment": "只记录",
            "apply": False,
            "reviewer_role": "reviewer",
            "reviewer_kind": "ai",
        },
    )
    assert noted.status_code == 422
    kept = workflow_client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={
            "decision": "approve",
            "comment": "只记录",
            "apply": False,
            "reviewer_role": "reviewer",
        },
    )
    assert kept.status_code == 201, kept.text
    assert kept.json()["reviewer_kind"] == "human"
    assert kept.json()["reviewer_ref"] == "local"
    assert workflow_client.get(f"/api/v1/artifact-versions/{artifact_id}").json()["status"] == "submitted"

    rejected = workflow_client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={
            "decision": "request_changes",
            "comment": "补一段",
            "apply": True,
            "reviewer_role": "reviewer",
        },
    )
    assert rejected.status_code == 201, rejected.text
    assert workflow_client.get(f"/api/v1/artifact-versions/{artifact_id}").json()["status"] == "rejected"
    history = workflow_client.get(f"/api/v1/artifact-versions/{artifact_id}/reviews")
    assert history.status_code == 200
    assert [item["artifact_version_id"] for item in history.json()["items"]] == [artifact_id, artifact_id]
    listed = workflow_client.get(
        f"/api/v1/content-ideas/{idea.id}/artifact-versions",
        params={"artifact_type": "script", "artifact_key": "episode"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["project_id"] == str(project.id)
    query_workspace = workflow_client.get(
        f"/api/v1/artifact-versions/{artifact_id}",
        params={"workspace_id": str(uuid4())},
    )
    assert query_workspace.status_code == 422
    assert query_workspace.json()["detail"]["code"] == "workspace_id_not_allowed"
