"""Shot voice generation jobs, audio files, and safe retries. Uses local stubs only."""

from __future__ import annotations

import base64
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Asset, VoiceGenerationTask
from tests.workflow_factory import add_idea, add_project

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


def _mp3_bytes(directory: Path) -> bytes:
    target = directory / "tone.mp3"
    if not target.exists():
        subprocess.check_call(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=0.2",
                "-ac",
                "1",
                "-ar",
                "24000",
                "-b:a",
                "64k",
                str(target),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return target.read_bytes()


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


class _VoiceStub(BaseHTTPRequestHandler):
    calls = 0
    mode = "ok"
    mp3 = b""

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
        if type(self).mode == "silence":
            payload = {"code": 0, "message": "OK", "data": base64.b64encode(b"not-audio").decode("ascii")}
        elif type(self).mode == "empty":
            payload = {"code": 0, "message": "OK", "data": None}
        else:
            payload = {
                "code": 0,
                "message": "OK",
                "data": base64.b64encode(type(self).mp3).decode("ascii"),
            }
        raw = (
            json.dumps(payload).encode("utf-8")
            + b"\n"
            + json.dumps({"code": 20000000, "message": "ok", "data": None}).encode("utf-8")
        )
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)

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
def voice_server(tmp_path: Path):
    _VoiceStub.calls = 0
    _VoiceStub.mode = "ok"
    _VoiceStub.mp3 = _mp3_bytes(tmp_path)
    server, thread = _serve(_VoiceStub)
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
    monkeypatch.setattr("app.services.voice_generation.get_storage_root", lambda: root)
    return root


def _chat_settings(chat_server) -> Settings:
    host, port = chat_server.server_address
    return Settings(
        ai_provider="local-stub",
        ai_api_base_url=f"http://{host}:{port}/v1",
        ai_api_key="stub-secret",
        ai_model="stub-model",
    )


def _voice_settings(voice_server) -> Settings:
    host, port = voice_server.server_address
    return Settings(
        tts_provider="local-stub",
        tts_api_base_url=f"http://{host}:{port}",
        tts_api_key="stub-voice-secret",
        tts_model="stub-voice-model",
        tts_speaker="stub-speaker",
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


def test_unconfigured_voice_does_not_call_provider_or_write_silence(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "未配置配音")
    monkeypatch.setattr(
        "app.api.v1.voice_generations.get_settings",
        lambda: Settings(
            tts_provider="placeholder",
            tts_api_base_url="https://example.invalid",
            tts_api_key="replace-with-local-secret",
            tts_model="replace-with-model-name",
            tts_speaker="replace-with-speaker-id",
        ),
    )
    response = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "voice_not_configured"
    assert _VoiceStub.calls == 0
    leftovers = [path for path in storage_root.rglob("*") if path.is_file()]
    assert leftovers == []
    with Session(workflow_pg.engine) as session:
        assets = session.scalar(select(func.count()).select_from(Asset).where(Asset.kind == "audio"))
        tasks = session.scalar(select(func.count()).select_from(VoiceGenerationTask))
    assert int(assets or 0) == 0
    assert int(tasks or 0) == 0


def test_voice_generation_creates_audio_asset(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "配音项目")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    created = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["status"] == "succeeded"
    assert body["asset_id"]
    assert "stub-voice-secret" not in created.text
    asset = workflow_client.get(f"/api/v1/assets/{body['asset_id']}")
    assert asset.status_code == 200
    payload = asset.json()
    assert payload["kind"] == "audio"
    assert payload["origin"] == "generate"
    assert payload["mime_type"] == "audio/mpeg"
    assert payload["project_id"] == str(project.id)
    assert payload["content_idea_id"] == str(idea.id)
    assert payload["shot_key"] == shot["shot_key"]
    stored = list((storage_root / "audio").rglob("*.mp3"))
    assert stored
    file_response = workflow_client.get(f"/api/v1/assets/{body['asset_id']}/file")
    assert file_response.status_code == 200
    assert file_response.content[:3] == b"ID3" or file_response.content[:1] == b"\xff"
    assert _VoiceStub.calls == 1
    replay = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert replay.status_code == 200
    assert replay.json()["id"] == body["id"]
    assert _VoiceStub.calls == 1


def test_failed_provider_can_retry_once(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "配音失败项目")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    _VoiceStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "voice_provider_error"
    assert failed.json()["asset_id"] is None
    again = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert again.json()["id"] == failed.json()["id"]
    assert _VoiceStub.calls == 1
    _VoiceStub.mode = "ok"
    retried = workflow_client.post(f"/api/v1/voice-generations/{failed.json()['id']}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    assert _VoiceStub.calls == 2


def test_invalid_generated_audio_is_rejected(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "坏音频项目")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    _VoiceStub.mode = "silence"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "voice_file_invalid"
    assert failed.json()["asset_id"] is None
    leftovers = [path for path in (storage_root / "audio").rglob("*") if path.is_file() and path.suffix != ".hold"]
    assert leftovers == []


def test_timeout_requires_confirmation_before_second_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "配音超时项目")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    monkeypatch.setattr("app.services.voice_adapter._GENERATE_TIMEOUT_SECONDS", 0.2)
    _VoiceStub.mode = "timeout"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "voice_provider_result_unknown"
    blocked = workflow_client.post(f"/api/v1/voice-generations/{failed.json()['id']}/retry", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "voice_generation_retry_blocked"
    assert _VoiceStub.calls == 1


def test_production_job_voiceovers_and_missing_shot(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "任务配音项目")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job.status_code == 201, job.text
    listed = workflow_client.get(f"/api/v1/video-productions/{job.json()['id']}/voiceovers")
    assert listed.status_code == 200, listed.text
    assert listed.json()["ready_count"] == 0
    assert listed.json()["shots"][0]["status"] == "missing"
    generated = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
    assert generated.status_code == 200, generated.text
    assert generated.json()["ready_count"] == 1
    assert generated.json()["shots"][0]["asset_id"]
    assert generated.json()["configured"] is True
    replay = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
    assert replay.json()["ready_count"] == 1
    assert _VoiceStub.calls == 1


def test_production_job_retries_failed_voiceovers(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, _shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "任务重试配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job.status_code == 201, job.text
    _VoiceStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["ready_count"] == 0
    assert failed.json()["shots"][0]["status"] == "failed"
    _VoiceStub.mode = "ok"
    retried = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["ready_count"] == 1
    assert _VoiceStub.calls == 2
    missing = workflow_client.post(f"/api/v1/shots/{uuid4()}/voice-generations", json={})
    assert missing.status_code == 404
    cancelled = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/cancel", json={})
    assert cancelled.status_code == 200
    blocked = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "video_production_cancelled"
