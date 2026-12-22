"""Script generation on an isolated PostgreSQL and a local HTTP stub."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import ArtifactVersion, ReviewRecord
from app.services.content_ideas import archive_content_idea
from app.services.projects import archive_project
from tests.workflow_factory import add_idea, add_project, run

STUB_SCRIPT = "# 晨雾码头\n\n开场：雾还没有散。"


class _Stub(BaseHTTPRequestHandler):
    response_code = 200
    response_body = json.dumps(
        {"choices": [{"message": {"content": STUB_SCRIPT}}]},
        ensure_ascii=False,
    ).encode("utf-8")
    calls = 0

    def do_POST(self) -> None:  # noqa: N802
        type(self).calls += 1
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        self.send_response(type(self).response_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(type(self).response_body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture
def stub_server():
    _Stub.calls = 0
    _Stub.response_code = 200
    _Stub.response_body = json.dumps(
        {"choices": [{"message": {"content": STUB_SCRIPT}}]},
        ensure_ascii=False,
    ).encode("utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=2)


def _artifact_count(engine, idea_id) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(
                select(func.count()).select_from(ArtifactVersion).where(
                    ArtifactVersion.content_idea_id == idea_id
                )
            )
            or 0
        )


def _review_count(engine) -> int:
    with Session(engine) as session:
        return int(session.scalar(select(func.count()).select_from(ReviewRecord)) or 0)


def test_unconfigured_generate_does_not_write_artifact(
    workflow_client: TestClient,
    workflow_pg,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.api.v1.content_ideas.get_settings",
        lambda: Settings(
            ai_provider="placeholder",
            ai_api_base_url="https://example.invalid/v1",
            ai_api_key="replace-with-local-secret",
            ai_model="replace-with-model-name",
        ),
    )
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="脚本项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="未配置选题")
    response = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/scripts/generate", json={})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ai_not_configured"
    assert "replace-with-local-secret" not in response.text
    assert _artifact_count(workflow_pg.engine, idea.id) == 0


def test_generate_persists_stub_script_as_draft(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host, port = stub_server.server_address
    monkeypatch.setattr(
        "app.api.v1.content_ideas.get_settings",
        lambda: Settings(
            ai_provider="local-stub",
            ai_api_base_url=f"http://{host}:{port}/v1",
            ai_api_key="stub-secret",
            ai_model="stub-model",
        ),
    )
    monkeypatch.setattr(
        "app.api.v1.ai.get_settings",
        lambda: Settings(
            ai_provider="local-stub",
            ai_api_base_url=f"http://{host}:{port}/v1",
            ai_api_key="stub-secret",
            ai_model="stub-model",
        ),
    )
    status = workflow_client.get("/api/v1/ai/status")
    assert status.status_code == 200
    assert status.json() == {"configured": True, "provider": "local-stub", "model": "stub-model"}
    assert "stub-secret" not in status.text

    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="脚本项目")
    idea = add_idea(
        workflow_pg.engine,
        workflow_pg.workspace_id,
        project.id,
        title="晨雾码头",
        brief="清晨的码头",
    )
    created = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/scripts/generate",
        json={"instruction": "控制在一分钟内"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["artifact_type"] == "script"
    assert body["artifact_key"] == "generated-script"
    assert body["status"] == "draft"
    assert body["body"] == STUB_SCRIPT
    assert body["content_idea_id"] == str(idea.id)
    assert _Stub.calls == 1
    assert "stub-secret" not in created.text

    listed = workflow_client.get(
        f"/api/v1/content-ideas/{idea.id}/artifact-versions",
        params={"artifact_type": "script"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    reviews = workflow_client.get(f"/api/v1/artifact-versions/{body['id']}/reviews")
    assert reviews.status_code == 200
    assert reviews.json()["items"] == []
    assert reviews.json()["items"] == []

    submitted = workflow_client.post(f"/api/v1/artifact-versions/{body['id']}/submit", json={})
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"


def test_provider_failure_does_not_write_artifact(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host, port = stub_server.server_address
    _Stub.response_code = 500
    _Stub.response_body = b'{"error":"upstream"}'
    monkeypatch.setattr(
        "app.api.v1.content_ideas.get_settings",
        lambda: Settings(
            ai_provider="local-stub",
            ai_api_base_url=f"http://{host}:{port}/v1",
            ai_api_key="stub-secret",
            ai_model="stub-model",
        ),
    )
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="失败项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="失败选题")
    response = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/scripts/generate", json={})
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "ai_provider_error"
    assert "stub-secret" not in response.text
    assert _artifact_count(workflow_pg.engine, idea.id) == 0


def test_archived_idea_cannot_generate(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host, port = stub_server.server_address
    monkeypatch.setattr(
        "app.api.v1.content_ideas.get_settings",
        lambda: Settings(
            ai_provider="local-stub",
            ai_api_base_url=f"http://{host}:{port}/v1",
            ai_api_key="stub-secret",
            ai_model="stub-model",
        ),
    )
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="归档项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="归档选题")
    run(workflow_pg.engine, lambda session: archive_content_idea(session, workflow_pg.workspace_id, idea.id))
    response = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/scripts/generate", json={})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "content_idea_archived"
    assert _Stub.calls == 0
    assert _artifact_count(workflow_pg.engine, idea.id) == 0


def test_generate_rejects_workspace_id_and_missing_idea(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    missing = workflow_client.post(
        f"/api/v1/content-ideas/{uuid4()}/scripts/generate",
        json={},
    )
    assert missing.status_code == 404
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="校验项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="校验选题")
    rejected = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/scripts/generate",
        json={"workspace_id": str(uuid4())},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "workspace_id_not_allowed"
    run(workflow_pg.engine, lambda session: archive_project(session, workflow_pg.workspace_id, project.id))
    archived = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/scripts/generate", json={})
    assert archived.status_code == 422
    assert archived.json()["detail"]["code"] == "project_archived"
    assert _artifact_count(workflow_pg.engine, idea.id) == 0
