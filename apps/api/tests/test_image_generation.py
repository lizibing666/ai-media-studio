"""Shot image generation jobs, idempotency, and safe retries. Uses local stubs only."""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Asset, ImageGenerationTask, ShotAssetLink
from tests.workflow_factory import add_idea, add_project

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)
SVG = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"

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
        }
    ]
}


class _ChatStub(BaseHTTPRequestHandler):
    calls = 0

    def do_POST(self) -> None:  # noqa: N802
        type(self).calls += 1
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = json.dumps(
            {"choices": [{"message": {"content": json.dumps(SHOT_JSON, ensure_ascii=False)}}]},
            ensure_ascii=False,
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class _ImageStub(BaseHTTPRequestHandler):
    calls = 0
    mode = "b64"
    download_calls = 0

    def do_POST(self) -> None:  # noqa: N802
        type(self).calls += 1
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        if type(self).mode == "http500":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":"failed"}')
            return
        if type(self).mode == "timeout":
            threading.Event().wait(2)
        if type(self).mode == "url":
            host, port = self.server.server_address
            payload = {"data": [{"url": f"http://{host}:{port}/still.png"}]}
        elif type(self).mode == "bad-url":
            host, port = self.server.server_address
            payload = {"data": [{"url": f"http://{host}:{port}/missing.png"}]}
        elif type(self).mode == "svg":
            payload = {"data": [{"b64_json": base64.b64encode(SVG).decode("ascii")}]}
        else:
            payload = {"data": [{"b64_json": base64.b64encode(PNG).decode("ascii")}]}
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        type(self).download_calls += 1
        if self.path.endswith("/missing.png") and type(self).download_calls < 2:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.end_headers()
        self.wfile.write(PNG)

    def log_message(self, format: str, *args: object) -> None:
        return


def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


@pytest.fixture
def chat_server():
    _ChatStub.calls = 0
    server, thread = _serve(_ChatStub)
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=2)


@pytest.fixture
def image_server():
    _ImageStub.calls = 0
    _ImageStub.download_calls = 0
    _ImageStub.mode = "b64"
    server, thread = _serve(_ImageStub)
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
    monkeypatch.setattr("app.services.image_generation.get_storage_root", lambda: root)
    return root


def _chat_settings(chat_server) -> Settings:
    host, port = chat_server.server_address
    return Settings(
        ai_provider="local-stub",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="stub-model",
    )


def _image_settings(image_server) -> Settings:
    host, port = image_server.server_address
    return Settings(
        image_provider="local-stub",
        image_api_base_url=f"http://{host}:{port}/v1",
        image_api_key="stub-image-secret",
        image_model="stub-image-model",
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
    assert client.post(f"/api/v1/artifact-versions/{artifact_id}/submit", json={}).status_code == 200
    reviewed = client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={"decision": "approve", "comment": "可以通过", "apply": True, "reviewer_role": "reviewer"},
    )
    assert reviewed.status_code == 201, reviewed.text
    return client.get(f"/api/v1/artifact-versions/{artifact_id}").json()


def _ready_shot(client: TestClient, workflow_pg, chat_server, monkeypatch, title: str):
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _chat_settings(chat_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title=title)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title=f"{title}选题")
    script = _accept_script(client, idea.id)
    breakdown = client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert breakdown.status_code == 200, breakdown.text
    return project, idea, breakdown.json()["shots"][0]


def test_unconfigured_generation_does_not_call_provider(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    image_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "未配置项目")
    monkeypatch.setattr(
        "app.api.v1.image_generations.get_settings",
        lambda: Settings(
            image_provider="placeholder",
            image_api_base_url="https://example.invalid/v1",
            image_api_key="replace-with-local-secret",
            image_model="replace-with-model-name",
        ),
    )
    response = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "image_not_configured"
    assert _ImageStub.calls == 0


def test_generation_creates_asset_and_links_shot(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    image_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "出图项目")
    monkeypatch.setattr("app.api.v1.image_generations.get_settings", lambda: _image_settings(image_server))
    created = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["status"] == "succeeded"
    assert body["image_count"] == 1
    assert body["asset_id"]
    assert "stub-image-secret" not in created.text
    assert "provider_result_url" not in body
    asset = workflow_client.get(f"/api/v1/assets/{body['asset_id']}")
    assert asset.status_code == 200
    assert asset.json()["origin"] == "generate"
    assert asset.json()["project_id"] == str(project.id)
    assert asset.json()["content_idea_id"] == str(idea.id)
    assert asset.json()["review_status"] is None
    shots = workflow_client.get(f"/api/v1/assets/{body['asset_id']}/shots")
    assert shots.status_code == 200
    assert shots.json()[0]["shot_id"] == shot["id"]
    stored = list((storage_root / "assets").rglob("*"))
    assert any(path.suffix == ".png" for path in stored)
    assert _ImageStub.calls == 1
    replay = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert replay.status_code == 200
    assert replay.json()["id"] == body["id"]
    assert _ImageStub.calls == 1
    blocked = workflow_client.post(
        f"/api/v1/assets/{body['asset_id']}/submit-review",
        json={},
    )
    assert blocked.status_code == 200
    after = workflow_client.get(f"/api/v1/assets/{body['asset_id']}")
    assert after.json()["review_status"] == "submitted"


def test_failed_provider_can_retry_once(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    image_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "失败项目")
    monkeypatch.setattr("app.api.v1.image_generations.get_settings", lambda: _image_settings(image_server))
    _ImageStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "image_provider_error"
    assert failed.json()["asset_id"] is None
    again = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert again.json()["id"] == failed.json()["id"]
    assert _ImageStub.calls == 1
    _ImageStub.mode = "b64"
    retried = workflow_client.post(f"/api/v1/image-generations/{failed.json()['id']}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    assert _ImageStub.calls == 2


def test_download_failure_retries_without_second_generation(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    image_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "下载失败项目")
    monkeypatch.setattr("app.api.v1.image_generations.get_settings", lambda: _image_settings(image_server))
    _ImageStub.mode = "bad-url"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "image_download_failed"
    assert _ImageStub.calls == 1
    _ImageStub.mode = "url"
    retried = workflow_client.post(f"/api/v1/image-generations/{failed.json()['id']}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    assert _ImageStub.calls == 1
    assert _ImageStub.download_calls >= 2


def test_invalid_generated_file_is_rejected(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    image_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "坏图项目")
    monkeypatch.setattr("app.api.v1.image_generations.get_settings", lambda: _image_settings(image_server))
    _ImageStub.mode = "svg"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "image_file_invalid"
    assert failed.json()["asset_id"] is None
    with Session(workflow_pg.engine) as session:
        assets = session.scalar(select(func.count()).select_from(Asset).where(Asset.project_id == _project.id))
        links = session.scalar(
            select(func.count()).select_from(ShotAssetLink).where(ShotAssetLink.shot_id == shot["id"])
        )
    assert int(assets or 0) == 0
    assert int(links or 0) == 0
    leftovers = [path for path in (storage_root / "assets").rglob("*") if path.is_file() and path.suffix != ".hold"]
    assert leftovers == []


def test_timeout_requires_confirmation_before_second_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    image_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "超时项目")
    monkeypatch.setattr("app.api.v1.image_generations.get_settings", lambda: _image_settings(image_server))
    monkeypatch.setattr("app.services.image_adapter._GENERATE_TIMEOUT_SECONDS", 0.2)
    _ImageStub.mode = "timeout"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "image_provider_result_unknown"
    blocked = workflow_client.post(f"/api/v1/image-generations/{failed.json()['id']}/retry", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "image_generation_retry_blocked"
    assert _ImageStub.calls == 1


def test_active_task_is_reused_and_missing_shot_is_rejected(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    image_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "并发项目")
    monkeypatch.setattr("app.api.v1.image_generations.get_settings", lambda: _image_settings(image_server))
    with Session(workflow_pg.engine) as session:
        session.add(
            ImageGenerationTask(
                workspace_id=workflow_pg.workspace_id,
                project_id=project.id,
                content_idea_id=idea.id,
                shot_id=shot["id"],
                status="running",
                prompt="清晨码头，薄雾，写实",
                provider="local-stub",
                model="stub-image-model",
                image_count=1,
                retry_count=0,
                provider_call_count=1,
                download_attempt_count=0,
            )
        )
        session.commit()
        task_id = session.scalar(select(ImageGenerationTask.id).where(ImageGenerationTask.shot_id == shot["id"]))
    reused = workflow_client.post(f"/api/v1/shots/{shot['id']}/image-generations", json={})
    assert reused.status_code == 200, reused.text
    assert reused.json()["id"] == str(task_id)
    assert reused.json()["status"] == "running"
    assert _ImageStub.calls == 0
    missing = workflow_client.post(f"/api/v1/shots/{uuid4()}/image-generations", json={})
    assert missing.status_code == 404
    other = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="其他项目")
    foreign = workflow_client.get(f"/api/v1/projects/{other.id}/assets")
    assert foreign.status_code == 200
    assert foreign.json()["total"] == 0
