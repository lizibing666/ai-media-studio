"""Shot breakdown, editing, and asset linking."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import ScriptShot, ShotBreakdown
from tests.workflow_factory import add_idea, add_project

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)

SHOT_JSON = {
    "shots": [
        {
            "sequence_no": 1,
            "narration": "雾还没有散。",
            "visual_description": "清晨码头全景",
            "scene_description": "安静的码头",
            "duration_seconds": 4,
            "shot_type": "全景",
            "material_name": "码头全景图",
            "image_prompt": "清晨码头，薄雾，写实",
        },
        {
            "sequence_no": 2,
            "narration": "有人把缆绳收紧。",
            "visual_description": "手部近景收缆绳",
            "scene_description": "船边作业",
            "duration_seconds": 3,
            "shot_type": "近景",
            "material_name": "收缆绳近景",
            "image_prompt": "手部收紧缆绳，近景",
        },
    ]
}


class _Stub(BaseHTTPRequestHandler):
    response_code = 200
    response_body = json.dumps(
        {"choices": [{"message": {"content": json.dumps(SHOT_JSON, ensure_ascii=False)}}]},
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
        {"choices": [{"message": {"content": json.dumps(SHOT_JSON, ensure_ascii=False)}}]},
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


@pytest.fixture
def storage_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "storage"
    for name in ("projects", "audio", "videos", "covers", "assets"):
        (root / name).mkdir(parents=True)
    monkeypatch.setattr("app.services.assets.get_storage_root", lambda: root)
    monkeypatch.setattr("app.services.asset_files.get_storage_root", lambda: root)
    monkeypatch.setattr("app.api.v1.assets.get_storage_root", lambda: root)
    return root


def _settings(stub_server) -> Settings:
    host, port = stub_server.server_address
    return Settings(
        ai_provider="local-stub",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="stub-model",
    )


def _accept_script(client: TestClient, idea_id) -> dict:
    created = client.post(
        f"/api/v1/content-ideas/{idea_id}/artifact-versions",
        json={
            "artifact_type": "script",
            "artifact_key": "generated-script",
            "title": "验收脚本",
            "content_format": "markdown",
            "body": "# 晨雾码头\n\n开场：雾还没有散。",
        },
    )
    assert created.status_code == 201, created.text
    artifact_id = created.json()["id"]
    submitted = client.post(f"/api/v1/artifact-versions/{artifact_id}/submit", json={})
    assert submitted.status_code == 200, submitted.text
    reviewed = client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={"decision": "approve", "comment": "可以通过", "apply": True, "reviewer_role": "reviewer"},
    )
    assert reviewed.status_code == 201, reviewed.text
    detail = client.get(f"/api/v1/artifact-versions/{artifact_id}")
    assert detail.json()["status"] == "accepted"
    return detail.json()


def _shot_count(engine, idea_id) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(
                select(func.count()).select_from(ScriptShot).where(ScriptShot.content_idea_id == idea_id)
            )
            or 0
        )


def test_unaccepted_script_cannot_break_down(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="未通过项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="未通过选题")
    created = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/artifact-versions",
        json={
            "artifact_type": "script",
            "artifact_key": "generated-script",
            "title": "草稿脚本",
            "content_format": "markdown",
            "body": "还没审核",
        },
    )
    response = workflow_client.post(
        f"/api/v1/artifact-versions/{created.json()['id']}/shot-breakdown",
        json={},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "script_not_accepted"
    assert _shot_count(workflow_pg.engine, idea.id) == 0
    assert _Stub.calls == 0


def test_accepted_script_breakdown_is_idempotent(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="拆镜头项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="拆镜头选题")
    script = _accept_script(workflow_client, idea.id)
    first = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["shot_count"] == 2
    assert body["shots"][0]["requirement"]["status"] == "missing"
    assert body["shots"][0]["image_prompt"]
    second = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert second.status_code == 200
    assert second.json()["id"] == body["id"]
    assert _Stub.calls == 1
    assert _shot_count(workflow_pg.engine, idea.id) == 2


def test_invalid_model_output_does_not_write_shots(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Stub.response_body = json.dumps(
        {"choices": [{"message": {"content": "not-json"}}]},
        ensure_ascii=False,
    ).encode("utf-8")
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="坏输出项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="坏输出选题")
    script = _accept_script(workflow_client, idea.id)
    response = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "ai_response_invalid"
    assert _shot_count(workflow_pg.engine, idea.id) == 0
    with Session(workflow_pg.engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(ShotBreakdown)
                .where(ShotBreakdown.script_artifact_id == script["id"])
            )
            == 0
        )


def test_provider_timeout_does_not_write_shots(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Stub.response_code = 500
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="超时项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="超时选题")
    script = _accept_script(workflow_client, idea.id)
    response = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "ai_provider_error"
    assert _shot_count(workflow_pg.engine, idea.id) == 0


def test_edit_reorder_and_protect_regenerate(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="编辑项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="编辑选题")
    script = _accept_script(workflow_client, idea.id)
    created = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    breakdown = created.json()
    shot_id = breakdown["shots"][0]["id"]
    patched = workflow_client.patch(
        f"/api/v1/shots/{shot_id}",
        json={"visual_description": "人工改过的码头", "duration_seconds": 6},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["human_edited"] is True
    reordered = workflow_client.post(
        f"/api/v1/shot-breakdowns/{breakdown['id']}/reorder",
        json={"shot_ids": [breakdown["shots"][1]["id"], breakdown["shots"][0]["id"]]},
    )
    assert reordered.status_code == 200, reordered.text
    assert reordered.json()["shots"][0]["narration"] == "有人把缆绳收紧。"
    blocked = workflow_client.post(
        f"/api/v1/artifact-versions/{script['id']}/shot-breakdown",
        json={"regenerate": True},
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "shot_breakdown_protected"
    loaded = workflow_client.get(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown")
    assert loaded.json()["shots"][1]["visual_description"] == "人工改过的码头"
    replaced = workflow_client.post(
        f"/api/v1/artifact-versions/{script['id']}/shot-breakdown",
        json={"regenerate": True, "confirm_replace": True},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["shots"][0]["visual_description"] == "清晨码头全景"
    assert replaced.json()["protected"] is False


def test_add_and_delete_shot(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="增删项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="增删选题")
    script = _accept_script(workflow_client, idea.id)
    created = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert created.status_code == 200, created.text
    added = workflow_client.post(
        f"/api/v1/shot-breakdowns/{created.json()['id']}/shots",
        json={
            "narration": "潮水退下去。",
            "visual_description": "退潮后的滩涂",
            "scene_description": "码头外侧",
            "duration_seconds": 5,
            "shot_type": "远景",
            "image_prompt": "退潮滩涂，远景",
            "material_name": "滩涂远景",
        },
    )
    assert added.status_code == 200, added.text
    assert added.json()["shot_count"] == 3
    third_id = added.json()["shots"][2]["id"]
    deleted = workflow_client.delete(f"/api/v1/shots/{third_id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["shot_count"] == 2
    assert [item["sequence_no"] for item in deleted.json()["shots"]] == [1, 2]
    assert [item["shot_key"] for item in deleted.json()["shots"]] == ["shot-01", "shot-02"]


def test_link_unlink_and_cross_project_guard(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="关联项目")
    other = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="其他项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="关联选题")
    script = _accept_script(workflow_client, idea.id)
    breakdown = workflow_client.post(
        f"/api/v1/artifact-versions/{script['id']}/shot-breakdown",
        json={},
    ).json()
    shot_id = breakdown["shots"][0]["id"]
    uploaded = workflow_client.post(
        f"/api/v1/projects/{project.id}/assets/upload",
        data={"logical_name": "shot-still", "kind": "material", "content_idea_id": str(idea.id)},
        files={"file": ("still.png", BytesIO(PNG), "image/png")},
    )
    assert uploaded.status_code == 201, uploaded.text
    linked = workflow_client.post(
        f"/api/v1/shots/{shot_id}/assets",
        json={"asset_id": uploaded.json()["id"]},
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["requirement"]["status"] == "linked"
    listed = workflow_client.get(f"/api/v1/assets/{uploaded.json()['id']}/shots")
    assert listed.status_code == 200
    assert listed.json()[0]["shot_id"] == shot_id
    foreign = workflow_client.post(
        f"/api/v1/projects/{other.id}/assets/upload",
        data={"logical_name": "other-still", "kind": "material"},
        files={"file": ("other.png", BytesIO(PNG), "image/png")},
    )
    blocked = workflow_client.post(
        f"/api/v1/shots/{shot_id}/assets",
        json={"asset_id": foreign.json()["id"]},
    )
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["code"] == "shot_asset_mismatch"
    deleted = workflow_client.delete(f"/api/v1/shots/{shot_id}")
    assert deleted.status_code == 409
    unlinked = workflow_client.delete(f"/api/v1/shots/{shot_id}/assets/{uploaded.json()['id']}")
    assert unlinked.status_code == 200
    assert unlinked.json()["requirement"]["status"] == "missing"
    missing = workflow_client.post(
        f"/api/v1/shots/{shot_id}/assets",
        json={"asset_id": str(uuid4())},
    )
    assert missing.status_code == 422
