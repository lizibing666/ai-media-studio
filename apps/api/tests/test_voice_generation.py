"""Shot voice generation jobs, audio files, and safe retries. Uses local stubs only."""

from __future__ import annotations

import base64
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Asset, VoiceGenerationTask
from app.schemas.voice_generation import VoiceGenerateRequest, VoiceRetryRequest
from app.services.voice_generation import (
    VoiceHoldStoreError,
    generate_job_voiceovers,
    retry_voice,
    start_shot_voice,
)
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
    project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "未配置配音")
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
        assets = session.scalar(
            select(func.count())
            .select_from(Asset)
            .where(Asset.kind == "audio", Asset.project_id == project.id)
        )
        tasks = session.scalar(
            select(func.count())
            .select_from(VoiceGenerationTask)
            .where(VoiceGenerationTask.shot_id == UUID(shot["id"]))
        )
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
    leftovers = [path for path in (storage_root / "audio").rglob("*") if path.is_file()]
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


def test_confirmed_unknown_retry_calls_provider_again(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "确认未知重试")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    monkeypatch.setattr("app.services.voice_adapter._GENERATE_TIMEOUT_SECONDS", 0.2)
    _VoiceStub.mode = "timeout"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["error_code"] == "voice_provider_result_unknown"
    blocked = workflow_client.post(f"/api/v1/voice-generations/{failed.json()['id']}/retry", json={})
    assert blocked.status_code == 409
    assert _VoiceStub.calls == 1
    _VoiceStub.mode = "ok"
    retried = workflow_client.post(
        f"/api/v1/voice-generations/{failed.json()['id']}/retry",
        json={"confirm_unknown_result": True},
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    assert _VoiceStub.calls == 2


def test_confirm_regenerate_creates_another_paid_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "确认再次配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    first = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert first.status_code == 200, first.text
    replay = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert replay.json()["id"] == first.json()["id"]
    assert _VoiceStub.calls == 1
    again = workflow_client.post(
        f"/api/v1/shots/{shot['id']}/voice-generations",
        json={"confirm_regenerate": True},
    )
    assert again.status_code == 200, again.text
    assert again.json()["id"] != first.json()["id"]
    assert again.json()["status"] == "succeeded"
    assert _VoiceStub.calls == 2


def test_idempotency_key_reuses_existing_task(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "配音幂等")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    first = workflow_client.post(
        f"/api/v1/shots/{shot['id']}/voice-generations",
        json={"idempotency_key": "voice-once"},
    )
    assert first.status_code == 200, first.text
    second = workflow_client.post(
        f"/api/v1/shots/{shot['id']}/voice-generations",
        json={"idempotency_key": "voice-once"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert _VoiceStub.calls == 1


def test_active_voice_task_is_reused(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "活动任务复用")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    with Session(workflow_pg.engine) as session:
        task = VoiceGenerationTask(
            workspace_id=workflow_pg.workspace_id,
            project_id=project.id,
            content_idea_id=idea.id,
            shot_id=UUID(shot["id"]),
            status="running",
            narration=shot["narration"],
            speaker="stub-speaker",
            provider="local-stub",
            model="stub-voice-model",
            retry_count=0,
            provider_call_count=1,
            started_at=datetime.now(timezone.utc),
        )
        session.add(task)
        session.commit()
        task_id = str(task.id)
    reused = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert reused.status_code == 200, reused.text
    assert reused.json()["id"] == task_id
    assert reused.json()["status"] == "running"
    assert _VoiceStub.calls == 0


def test_archived_project_or_idea_blocks_voice_before_provider(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "归档拦截配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    archived_idea = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/archive")
    assert archived_idea.status_code == 200, archived_idea.text
    rejected_idea = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert rejected_idea.status_code == 422
    assert rejected_idea.json()["detail"]["code"] == "content_idea_archived"
    assert _VoiceStub.calls == 0
    leftovers = [path for path in storage_root.rglob("*") if path.is_file()]
    assert leftovers == []
    with Session(workflow_pg.engine) as session:
        tasks = session.scalar(
            select(func.count()).select_from(VoiceGenerationTask).where(VoiceGenerationTask.shot_id == UUID(shot["id"]))
        )
        assets = session.scalar(
            select(func.count())
            .select_from(Asset)
            .where(Asset.kind == "audio", Asset.shot_key == shot["shot_key"], Asset.project_id == project.id)
        )
    assert int(tasks or 0) == 0
    assert int(assets or 0) == 0

    project2, _idea2, shot2 = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "归档项目配音")
    archived_project = workflow_client.post(f"/api/v1/projects/{project2.id}/archive")
    assert archived_project.status_code == 200, archived_project.text
    rejected_project = workflow_client.post(f"/api/v1/shots/{shot2['id']}/voice-generations", json={})
    assert rejected_project.status_code == 422
    assert rejected_project.json()["detail"]["code"] == "project_archived"
    assert _VoiceStub.calls == 0
    del project


def test_voice_writes_use_workflow_lock_order(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "配音锁顺序")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    import app.services.voice_generation as voice

    calls: list[str] = []
    real_write = voice.workflow_write
    real_project = voice.lock_project
    real_idea = voice.lock_content_idea

    def spy_write(session):
        calls.append("workflow_write")
        return real_write(session)

    def spy_project(*args, **kwargs):
        calls.append("project")
        return real_project(*args, **kwargs)

    def spy_idea(*args, **kwargs):
        calls.append("content_idea")
        return real_idea(*args, **kwargs)

    monkeypatch.setattr(voice, "workflow_write", spy_write)
    monkeypatch.setattr(voice, "lock_project", spy_project)
    monkeypatch.setattr(voice, "lock_content_idea", spy_idea)
    created = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert created.status_code == 200, created.text
    assert calls[:3] == ["workflow_write", "project", "content_idea"]


def test_voice_lock_timeout_returns_conflict(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "配音锁超时")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    holder = Session(workflow_pg.engine)
    holder.begin()
    holder.execute(text("SELECT id FROM projects WHERE id = :id FOR UPDATE"), {"id": project.id})
    try:
        timed_out = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    finally:
        holder.rollback()
        holder.close()
    assert timed_out.status_code == 409, timed_out.text
    assert timed_out.json()["detail"]["code"] == "lock_timeout"
    assert _VoiceStub.calls == 0


def test_concurrent_voice_requests_do_not_duplicate_success(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "并发配音")
    settings = _voice_settings(voice_server)
    results: list[object] = []
    errors: list[BaseException] = []

    def worker() -> None:
        session = Session(workflow_pg.engine)
        try:
            results.append(
                start_shot_voice(
                    session,
                    workflow_pg.workspace_id,
                    UUID(shot["id"]),
                    VoiceGenerateRequest(),
                    settings=settings,
                )
            )
        except BaseException as exc:
            errors.append(exc)
        finally:
            session.close()

    first = threading.Thread(target=worker)
    second = threading.Thread(target=worker)
    first.start()
    second.start()
    first.join(15)
    second.join(15)
    with Session(workflow_pg.engine) as session:
        succeeded = session.scalar(
            select(func.count())
            .select_from(VoiceGenerationTask)
            .where(
                VoiceGenerationTask.shot_id == UUID(shot["id"]),
                VoiceGenerationTask.status == "succeeded",
            )
        )
        total = session.scalar(
            select(func.count()).select_from(VoiceGenerationTask).where(VoiceGenerationTask.shot_id == UUID(shot["id"]))
        )
    assert int(succeeded or 0) == 1
    assert int(total or 0) == 1
    assert _VoiceStub.calls == 1
    assert results or errors


def _insert_voice_task(
    workflow_pg,
    project,
    idea,
    shot: dict,
    *,
    status: str,
    production_job_id=None,
    error_code: str | None = None,
    started_at=None,
    provider_call_count: int = 0,
) -> str:
    with Session(workflow_pg.engine) as session:
        task = VoiceGenerationTask(
            workspace_id=workflow_pg.workspace_id,
            project_id=project.id,
            content_idea_id=idea.id,
            shot_id=UUID(shot["id"]),
            production_job_id=production_job_id,
            status=status,
            narration=shot["narration"],
            speaker="stub-speaker",
            provider="local-stub",
            model="stub-voice-model",
            error_code=error_code,
            retry_count=0,
            provider_call_count=provider_call_count,
            started_at=started_at,
        )
        session.add(task)
        session.commit()
        return str(task.id)


def test_queued_voice_task_is_resumed_after_process_interrupt(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "排队中断配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    task_id = _insert_voice_task(workflow_pg, project, idea, shot, status="queued")
    listed = workflow_client.get(f"/api/v1/shots/{shot['id']}/voice-generations")
    assert listed.status_code == 200, listed.text
    assert listed.json()["status"] == "queued"
    assert _VoiceStub.calls == 0
    resumed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["id"] == task_id
    assert resumed.json()["status"] == "succeeded"
    assert resumed.json()["retry_count"] == 0
    assert _VoiceStub.calls == 1
    replay = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert replay.json()["id"] == task_id
    assert _VoiceStub.calls == 1


def test_queued_voice_task_retry_resumes_without_second_provider_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "排队重试配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    task_id = _insert_voice_task(workflow_pg, project, idea, shot, status="queued")
    retried = workflow_client.post(f"/api/v1/voice-generations/{task_id}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["id"] == task_id
    assert retried.json()["status"] == "succeeded"
    assert retried.json()["retry_count"] == 0
    assert _VoiceStub.calls == 1


def test_lock_timeout_after_queue_can_resume_without_duplicate_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "锁超时后续跑")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    import app.services.voice_generation as voice

    class _LockTimeout(Exception):
        sqlstate = "55P03"

    real_lock = voice.lock_project
    seen = {"n": 0}

    def flaky(*args, **kwargs):
        seen["n"] += 1
        if seen["n"] == 2:
            raise OperationalError("SELECT 1", {}, _LockTimeout())
        return real_lock(*args, **kwargs)

    monkeypatch.setattr(voice, "lock_project", flaky)
    timed_out = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert timed_out.status_code == 409, timed_out.text
    assert timed_out.json()["detail"]["code"] == "lock_timeout"
    assert _VoiceStub.calls == 0
    queued = workflow_client.get(f"/api/v1/shots/{shot['id']}/voice-generations")
    assert queued.status_code == 200, queued.text
    assert queued.json()["status"] == "queued"
    monkeypatch.setattr(voice, "lock_project", real_lock)
    resumed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["id"] == queued.json()["id"]
    assert resumed.json()["status"] == "succeeded"
    assert _VoiceStub.calls == 1


def test_concurrent_queued_resume_does_not_duplicate_provider_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "排队并发续跑")
    settings = _voice_settings(voice_server)
    _insert_voice_task(workflow_pg, project, idea, shot, status="queued")
    results: list[object] = []
    errors: list[BaseException] = []

    def worker() -> None:
        session = Session(workflow_pg.engine)
        try:
            results.append(
                start_shot_voice(
                    session,
                    workflow_pg.workspace_id,
                    UUID(shot["id"]),
                    VoiceGenerateRequest(),
                    settings=settings,
                )
            )
        except BaseException as exc:
            errors.append(exc)
        finally:
            session.close()

    first = threading.Thread(target=worker)
    second = threading.Thread(target=worker)
    first.start()
    second.start()
    first.join(15)
    second.join(15)
    with Session(workflow_pg.engine) as session:
        succeeded = session.scalar(
            select(func.count())
            .select_from(VoiceGenerationTask)
            .where(
                VoiceGenerationTask.shot_id == UUID(shot["id"]),
                VoiceGenerationTask.status == "succeeded",
            )
        )
        total = session.scalar(
            select(func.count()).select_from(VoiceGenerationTask).where(VoiceGenerationTask.shot_id == UUID(shot["id"]))
        )
        calls = session.scalar(
            select(VoiceGenerationTask.provider_call_count).where(VoiceGenerationTask.shot_id == UUID(shot["id"]))
        )
    assert int(succeeded or 0) == 1
    assert int(total or 0) == 1
    assert int(calls or 0) == 1
    assert _VoiceStub.calls == 1
    assert results or errors


def test_invalid_audio_can_retry_and_regenerate(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "坏音频可恢复")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    _VoiceStub.mode = "silence"
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["error_code"] == "voice_file_invalid"
    assert [path for path in (storage_root / "audio").rglob("*") if path.is_file()] == []
    _VoiceStub.mode = "ok"
    retried = workflow_client.post(f"/api/v1/voice-generations/{failed.json()['id']}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    assert retried.json()["id"] == failed.json()["id"]
    assert _VoiceStub.calls == 2

    _project2, _idea2, shot2 = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "坏音频再生成")
    _VoiceStub.mode = "silence"
    failed_again = workflow_client.post(f"/api/v1/shots/{shot2['id']}/voice-generations", json={})
    assert failed_again.json()["error_code"] == "voice_file_invalid"
    leftover_hold = storage_root / "audio"
    hold = next(leftover_hold.rglob("*.hold"), None)
    if hold is None:
        task = workflow_client.get(f"/api/v1/voice-generations/{failed_again.json()['id']}").json()
        hold_path = (
            storage_root
            / "audio"
            / str(workflow_pg.workspace_id)
            / task["project_id"]
            / f"{task['id']}.hold"
        )
        hold_path.parent.mkdir(parents=True, exist_ok=True)
        hold_path.write_bytes(b"not-audio")
    _VoiceStub.mode = "ok"
    regenerated = workflow_client.post(f"/api/v1/shots/{shot2['id']}/voice-generations", json={})
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["status"] == "succeeded"
    assert regenerated.json()["id"] == failed_again.json()["id"]
    assert _VoiceStub.calls == 4
    assert [path for path in (storage_root / "audio").rglob("*.hold")] == []


def test_valid_hold_retry_saves_without_second_provider_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "有效hold保存")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    import app.services.voice_generation as voice

    real_write = voice.write_image_file
    seen = {"n": 0}

    def flaky(*args, **kwargs):
        seen["n"] += 1
        if seen["n"] == 1:
            raise OSError("disk full")
        return real_write(*args, **kwargs)

    monkeypatch.setattr(voice, "write_image_file", flaky)
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    assert failed.json()["error_code"] == "voice_save_failed"
    assert _VoiceStub.calls == 1
    retried = workflow_client.post(f"/api/v1/voice-generations/{failed.json()['id']}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    assert _VoiceStub.calls == 1


def test_hold_write_failure_is_unknown_and_does_not_recall_provider(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "hold写入失败")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))

    def boom(task, payload):
        raise VoiceHoldStoreError("provider result could not be stored")

    monkeypatch.setattr("app.services.voice_generation._write_hold", boom)
    failed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["error_code"] == "voice_provider_result_unknown"
    blocked = workflow_client.post(f"/api/v1/voice-generations/{failed.json()['id']}/retry", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "voice_generation_retry_blocked"
    assert _VoiceStub.calls == 1


def test_stale_running_invalid_hold_can_retry(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "过期坏音频")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    task_id = _insert_voice_task(
        workflow_pg,
        project,
        idea,
        shot,
        status="running",
        started_at=datetime.now(timezone.utc) - timedelta(seconds=181),
        provider_call_count=1,
    )
    hold_path = storage_root / "audio" / str(workflow_pg.workspace_id) / str(project.id) / f"{task_id}.hold"
    hold_path.parent.mkdir(parents=True, exist_ok=True)
    hold_path.write_bytes(b"not-audio")
    recovered = workflow_client.get(f"/api/v1/voice-generations/{task_id}")
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["status"] == "failed"
    assert recovered.json()["error_code"] == "voice_file_invalid"
    assert not hold_path.exists()
    retried = workflow_client.post(f"/api/v1/voice-generations/{task_id}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    assert _VoiceStub.calls == 1


def test_cancelled_production_blocks_shot_retry_and_start(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "取消后重试配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job.status_code == 201, job.text
    _VoiceStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
    assert failed.status_code == 200, failed.text
    task_id = failed.json()["shots"][0]["task_id"]
    assert failed.json()["shots"][0]["can_retry"] is True
    cancelled = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/cancel", json={})
    assert cancelled.status_code == 200
    listed = workflow_client.get(f"/api/v1/video-productions/{job.json()['id']}/voiceovers")
    assert listed.status_code == 200, listed.text
    assert listed.json()["shots"][0]["can_retry"] is False
    retried = workflow_client.post(f"/api/v1/voice-generations/{task_id}/retry", json={})
    assert retried.status_code == 409, retried.text
    assert retried.json()["detail"]["code"] == "video_production_cancelled"
    restarted = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert restarted.status_code == 409, restarted.text
    assert restarted.json()["detail"]["code"] == "video_production_cancelled"
    blocked = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "video_production_cancelled"
    assert _VoiceStub.calls == 1


def test_cancelled_production_does_not_resume_queued_voice_task(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "取消后排队配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job.status_code == 201, job.text
    task_id = _insert_voice_task(
        workflow_pg,
        project,
        idea,
        shot,
        status="queued",
        production_job_id=UUID(job.json()["id"]),
    )
    cancelled = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/cancel", json={})
    assert cancelled.status_code == 200
    resumed = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert resumed.status_code == 409, resumed.text
    assert resumed.json()["detail"]["code"] == "video_production_cancelled"
    retried = workflow_client.post(f"/api/v1/voice-generations/{task_id}/retry", json={})
    assert retried.status_code == 409
    assert _VoiceStub.calls == 0


def _cancel_and_recreate(client: TestClient, idea_id, job_id: str) -> str:
    cancelled = client.post(f"/api/v1/video-productions/{job_id}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    created = client.post(f"/api/v1/content-ideas/{idea_id}/video-productions", json={})
    assert created.status_code == 201, created.text
    new_id = created.json()["id"]
    assert new_id != job_id
    return new_id


def test_new_production_job_can_voice_after_cancelled_failed_task(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "取消后重建失败配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job_a = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job_a.status_code == 201, job_a.text
    job_a_id = job_a.json()["id"]
    _VoiceStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert failed.status_code == 200, failed.text
    old_task_id = failed.json()["shots"][0]["task_id"]
    assert failed.json()["shots"][0]["status"] == "failed"
    job_b_id = _cancel_and_recreate(workflow_client, idea.id, job_a_id)
    listed_b = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed_b.status_code == 200, listed_b.text
    assert listed_b.json()["shots"][0]["status"] == "missing"
    assert listed_b.json()["shots"][0]["task_id"] is None
    assert listed_b.json()["shots"][0]["error_message"] is None
    retried_old = workflow_client.post(f"/api/v1/voice-generations/{old_task_id}/retry", json={})
    assert retried_old.status_code == 409, retried_old.text
    assert retried_old.json()["detail"]["code"] == "video_production_cancelled"
    restarted_old = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert restarted_old.status_code == 409
    assert restarted_old.json()["detail"]["code"] == "video_production_cancelled"
    assert _VoiceStub.calls == 1
    _VoiceStub.mode = "ok"
    generated = workflow_client.post(f"/api/v1/video-productions/{job_b_id}/voiceovers", json={})
    assert generated.status_code == 200, generated.text
    assert generated.json()["ready_count"] == 1
    assert generated.json()["shots"][0]["status"] == "succeeded"
    new_task_id = generated.json()["shots"][0]["task_id"]
    new_asset_id = generated.json()["shots"][0]["asset_id"]
    assert new_task_id != old_task_id
    assert new_asset_id
    assert _VoiceStub.calls == 2
    listed_a = workflow_client.get(f"/api/v1/video-productions/{job_a_id}/voiceovers")
    assert listed_a.status_code == 200, listed_a.text
    assert listed_a.json()["shots"][0]["task_id"] == old_task_id
    assert listed_a.json()["shots"][0]["status"] == "failed"
    assert listed_a.json()["shots"][0]["asset_id"] is None
    old_retry = workflow_client.post(f"/api/v1/voice-generations/{old_task_id}/retry", json={})
    assert old_retry.status_code == 409
    old_start = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert old_start.status_code == 200, old_start.text
    assert old_start.json()["id"] == new_task_id
    assert old_start.json()["asset_id"] == new_asset_id
    listed_b_again = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed_b_again.json()["shots"][0]["task_id"] == new_task_id
    assert listed_b_again.json()["shots"][0]["asset_id"] == new_asset_id
    assert _VoiceStub.calls == 2
    with Session(workflow_pg.engine) as session:
        old_task = session.get(VoiceGenerationTask, UUID(old_task_id))
        new_task = session.get(VoiceGenerationTask, UUID(new_task_id))
        assert old_task is not None and new_task is not None
        assert old_task.production_job_id == UUID(job_a_id)
        assert new_task.production_job_id == UUID(job_b_id)
        assert old_task.status == "failed"
        assert new_task.status == "succeeded"
        assert new_task.asset_id == UUID(new_asset_id)
        assert old_task.asset_id is None


def test_new_production_job_can_voice_after_cancelled_queued_task(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "取消后重建排队配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job_a = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job_a.status_code == 201, job_a.text
    job_a_id = job_a.json()["id"]
    old_task_id = _insert_voice_task(
        workflow_pg,
        project,
        idea,
        shot,
        status="queued",
        production_job_id=UUID(job_a_id),
    )
    job_b_id = _cancel_and_recreate(workflow_client, idea.id, job_a_id)
    listed_b = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed_b.json()["shots"][0]["status"] == "missing"
    old_start = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert old_start.status_code == 409
    old_retry = workflow_client.post(f"/api/v1/voice-generations/{old_task_id}/retry", json={})
    assert old_retry.status_code == 409
    assert _VoiceStub.calls == 0
    generated = workflow_client.post(f"/api/v1/video-productions/{job_b_id}/voiceovers", json={})
    assert generated.status_code == 200, generated.text
    assert generated.json()["ready_count"] == 1
    assert generated.json()["shots"][0]["status"] == "succeeded"
    assert generated.json()["shots"][0]["task_id"] != old_task_id
    assert _VoiceStub.calls == 1
    with Session(workflow_pg.engine) as session:
        old_task = session.get(VoiceGenerationTask, UUID(old_task_id))
        assert old_task is not None
        assert old_task.status == "failed"
        assert old_task.production_job_id == UUID(job_a_id)
        assert old_task.provider_call_count == 0
        new_task = session.get(VoiceGenerationTask, UUID(generated.json()["shots"][0]["task_id"]))
        assert new_task is not None
        assert new_task.production_job_id == UUID(job_b_id)
        assert new_task.status == "succeeded"


def test_same_job_voiceover_idempotency_still_holds_after_job_scope(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, _shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "同任务幂等配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    first = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert first.status_code == 200, first.text
    second = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert second.status_code == 200, second.text
    assert second.json()["shots"][0]["task_id"] == first.json()["shots"][0]["task_id"]
    assert second.json()["shots"][0]["asset_id"] == first.json()["shots"][0]["asset_id"]
    assert _VoiceStub.calls == 1


def test_cancelled_job_does_not_reuse_or_overwrite_new_job_audio(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "旧任务不能覆盖新配音")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job_a = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_a_id = job_a.json()["id"]
    _VoiceStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    old_task_id = failed.json()["shots"][0]["task_id"]
    job_b_id = _cancel_and_recreate(workflow_client, idea.id, job_a_id)
    _VoiceStub.mode = "ok"
    generated = workflow_client.post(f"/api/v1/video-productions/{job_b_id}/voiceovers", json={})
    assert generated.json()["ready_count"] == 1
    new_asset = generated.json()["shots"][0]["asset_id"]
    blocked_retry = workflow_client.post(f"/api/v1/voice-generations/{old_task_id}/retry", json={})
    blocked_batch = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert blocked_retry.status_code == 409
    assert blocked_batch.status_code == 409
    listed_b = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed_b.json()["shots"][0]["asset_id"] == new_asset
    listed_a = workflow_client.get(f"/api/v1/video-productions/{job_a_id}/voiceovers")
    assert listed_a.json()["shots"][0]["asset_id"] is None
    assert listed_a.json()["shots"][0]["task_id"] == old_task_id
    shot_voice = workflow_client.get(f"/api/v1/shots/{shot['id']}/voice-generations")
    assert shot_voice.json()["asset_id"] == new_asset
    assert _VoiceStub.calls == 2


def test_cross_job_voiceover_concurrency_does_not_duplicate_provider_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "跨任务并发配音")
    settings = _voice_settings(voice_server)
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: settings)
    job_a = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_a_id = job_a.json()["id"]
    _VoiceStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    old_task_id = failed.json()["shots"][0]["task_id"]
    job_b_id = _cancel_and_recreate(workflow_client, idea.id, job_a_id)
    _VoiceStub.mode = "ok"
    results: list[object] = []
    errors: list[BaseException] = []

    def generate_b() -> None:
        session = Session(workflow_pg.engine)
        try:
            results.append(
                generate_job_voiceovers(
                    session,
                    workflow_pg.workspace_id,
                    UUID(job_b_id),
                    VoiceGenerateRequest(),
                    settings=settings,
                )
            )
        except BaseException as exc:
            errors.append(exc)
        finally:
            session.close()

    def retry_old() -> None:
        session = Session(workflow_pg.engine)
        try:
            retry_voice(
                session,
                workflow_pg.workspace_id,
                UUID(old_task_id),
                VoiceRetryRequest(),
                settings=settings,
            )
        except BaseException as exc:
            errors.append(exc)
        finally:
            session.close()

    first = threading.Thread(target=generate_b)
    second = threading.Thread(target=generate_b)
    third = threading.Thread(target=retry_old)
    first.start()
    second.start()
    third.start()
    first.join(20)
    second.join(20)
    third.join(20)
    listed = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed.status_code == 200, listed.text
    assert listed.json()["ready_count"] == 1
    old_retry = workflow_client.post(f"/api/v1/voice-generations/{old_task_id}/retry", json={})
    assert old_retry.status_code == 409
    with Session(workflow_pg.engine) as session:
        succeeded = session.scalar(
            select(func.count())
            .select_from(VoiceGenerationTask)
            .where(
                VoiceGenerationTask.shot_id == UUID(shot["id"]),
                VoiceGenerationTask.status == "succeeded",
            )
        )
        active = session.scalar(
            select(func.count())
            .select_from(VoiceGenerationTask)
            .where(
                VoiceGenerationTask.shot_id == UUID(shot["id"]),
                VoiceGenerationTask.status.in_(("queued", "running")),
            )
        )
    assert int(succeeded or 0) == 1
    assert int(active or 0) == 0
    assert _VoiceStub.calls == 2
    assert results or errors


def test_unbound_queued_task_still_resumes_after_new_production_job(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "未绑定排队兼容")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job_a = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_a_id = job_a.json()["id"]
    task_id = _insert_voice_task(workflow_pg, project, idea, shot, status="queued")
    job_b_id = _cancel_and_recreate(workflow_client, idea.id, job_a_id)
    generated = workflow_client.post(f"/api/v1/video-productions/{job_b_id}/voiceovers", json={})
    assert generated.status_code == 200, generated.text
    assert generated.json()["ready_count"] == 1
    assert generated.json()["shots"][0]["status"] == "succeeded"
    assert _VoiceStub.calls == 1
    shot_voice = workflow_client.get(f"/api/v1/shots/{shot['id']}/voice-generations")
    assert shot_voice.json()["id"] == task_id
    assert shot_voice.json()["status"] == "succeeded"
    blocked = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert blocked.status_code == 409
    assert _VoiceStub.calls == 1


def test_ready_audio_is_reused_by_new_job_without_second_provider_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, _shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "新任务复用有效音频")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job_a = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_a_id = job_a.json()["id"]
    generated = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert generated.json()["ready_count"] == 1
    asset_id = generated.json()["shots"][0]["asset_id"]
    job_b_id = _cancel_and_recreate(workflow_client, idea.id, job_a_id)
    listed = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed.json()["ready_count"] == 1
    assert listed.json()["shots"][0]["asset_id"] == asset_id
    replay = workflow_client.post(f"/api/v1/video-productions/{job_b_id}/voiceovers", json={})
    assert replay.status_code == 200, replay.text
    assert replay.json()["shots"][0]["asset_id"] == asset_id
    blocked = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert blocked.status_code == 409
    assert _VoiceStub.calls == 1


def _change_shot_narration(client: TestClient, shot_id: str, narration: str) -> dict:
    patched = client.patch(f"/api/v1/shots/{shot_id}", json={"narration": narration})
    assert patched.status_code == 200, patched.text
    assert patched.json()["narration"] == narration
    return patched.json()


def test_same_narration_reuses_ready_audio_without_second_provider_call(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "相同旁白复用")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    first = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert first.status_code == 200, first.text
    task_id = first.json()["shots"][0]["task_id"]
    asset_id = first.json()["shots"][0]["asset_id"]
    replay_batch = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    replay_shot = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    listed = workflow_client.get(f"/api/v1/video-productions/{job_id}/voiceovers")
    assert replay_batch.json()["shots"][0]["task_id"] == task_id
    assert replay_batch.json()["shots"][0]["asset_id"] == asset_id
    assert replay_shot.json()["id"] == task_id
    assert listed.json()["ready_count"] == 1
    assert listed.json()["shots"][0]["asset_id"] == asset_id
    assert _VoiceStub.calls == 1


def test_changed_narration_is_not_listed_as_current_success(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "旁白变更列表")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_id = job.json()["id"]
    generated = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    old_task_id = generated.json()["shots"][0]["task_id"]
    old_asset_id = generated.json()["shots"][0]["asset_id"]
    _change_shot_narration(workflow_client, shot["id"], "潮水已经退了。")
    listed = workflow_client.get(f"/api/v1/video-productions/{job_id}/voiceovers")
    assert listed.status_code == 200, listed.text
    assert listed.json()["shots"][0]["narration"] == "潮水已经退了。"
    assert listed.json()["ready_count"] == 0
    assert listed.json()["shots"][0]["status"] == "missing"
    assert listed.json()["shots"][0]["asset_id"] is None
    assert listed.json()["shots"][0]["task_id"] is None
    historical = workflow_client.get(f"/api/v1/voice-generations/{old_task_id}")
    assert historical.status_code == 200, historical.text
    assert historical.json()["status"] == "succeeded"
    assert historical.json()["asset_id"] == old_asset_id
    assert historical.json()["narration"] == shot["narration"]
    shot_latest = workflow_client.get(f"/api/v1/shots/{shot['id']}/voice-generations")
    assert shot_latest.json()["id"] == old_task_id
    assert _VoiceStub.calls == 1


def test_changed_narration_batch_without_confirm_does_not_call_provider(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "旁白变更未确认")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_id = job.json()["id"]
    generated = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    old_task_id = generated.json()["shots"][0]["task_id"]
    _change_shot_narration(workflow_client, shot["id"], "缆绳已经松开。")
    blocked_shot = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert blocked_shot.status_code == 409, blocked_shot.text
    assert blocked_shot.json()["detail"]["code"] == "voice_generation_confirm_required"
    skipped = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["ready_count"] == 0
    assert skipped.json()["shots"][0]["status"] == "missing"
    assert skipped.json()["shots"][0]["asset_id"] is None
    assert _VoiceStub.calls == 1
    with Session(workflow_pg.engine) as session:
        tasks = session.scalar(
            select(func.count()).select_from(VoiceGenerationTask).where(VoiceGenerationTask.shot_id == UUID(shot["id"]))
        )
        old_task = session.get(VoiceGenerationTask, UUID(old_task_id))
        assert old_task is not None
        assert old_task.status == "succeeded"
        assert old_task.narration == shot["narration"]
    assert int(tasks or 0) == 1


def test_changed_narration_confirm_regenerate_creates_new_audio(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "旁白变更确认重配")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_id = job.json()["id"]
    generated = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    old_task_id = generated.json()["shots"][0]["task_id"]
    old_asset_id = generated.json()["shots"][0]["asset_id"]
    new_narration = "灯塔重新亮了。"
    _change_shot_narration(workflow_client, shot["id"], new_narration)
    regenerated = workflow_client.post(
        f"/api/v1/video-productions/{job_id}/voiceovers",
        json={"confirm_regenerate": True},
    )
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["ready_count"] == 1
    new_task_id = regenerated.json()["shots"][0]["task_id"]
    new_asset_id = regenerated.json()["shots"][0]["asset_id"]
    assert new_task_id != old_task_id
    assert new_asset_id != old_asset_id
    assert regenerated.json()["shots"][0]["status"] == "succeeded"
    assert regenerated.json()["shots"][0]["narration"] == new_narration
    listed = workflow_client.get(f"/api/v1/video-productions/{job_id}/voiceovers")
    assert listed.json()["shots"][0]["task_id"] == new_task_id
    assert listed.json()["shots"][0]["asset_id"] == new_asset_id
    replay = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert replay.json()["shots"][0]["task_id"] == new_task_id
    assert replay.json()["shots"][0]["asset_id"] == new_asset_id
    shot_replay = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert shot_replay.json()["id"] == new_task_id
    assert shot_replay.json()["narration"] == new_narration
    assert _VoiceStub.calls == 2
    old_file = workflow_client.get(f"/api/v1/assets/{old_asset_id}/file")
    new_file = workflow_client.get(f"/api/v1/assets/{new_asset_id}/file")
    assert old_file.status_code == 200
    assert new_file.status_code == 200
    stored = list((storage_root / "audio").rglob("*.mp3"))
    assert len(stored) == 2
    with Session(workflow_pg.engine) as session:
        old_task = session.get(VoiceGenerationTask, UUID(old_task_id))
        new_task = session.get(VoiceGenerationTask, UUID(new_task_id))
        old_asset = session.get(Asset, UUID(old_asset_id))
        new_asset = session.get(Asset, UUID(new_asset_id))
        assert old_task is not None and new_task is not None
        assert old_asset is not None and new_asset is not None
        assert old_task.status == "succeeded"
        assert old_task.narration == shot["narration"]
        assert old_task.asset_id == UUID(old_asset_id)
        assert old_task.production_job_id == UUID(job_id)
        assert new_task.status == "succeeded"
        assert new_task.narration == new_narration
        assert new_task.asset_id == UUID(new_asset_id)
        assert new_task.production_job_id == UUID(job_id)
        assert old_asset.status == "active"
        assert new_asset.status == "active"
        assert old_asset.kind == "audio"
        assert new_asset.kind == "audio"


def test_changed_narration_single_shot_confirm_matches_batch(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, _idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "旁白变更单任务")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    first = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    old_task_id = first.json()["id"]
    _change_shot_narration(workflow_client, shot["id"], "船已经靠岸。")
    blocked = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "voice_generation_confirm_required"
    assert _VoiceStub.calls == 1
    regenerated = workflow_client.post(
        f"/api/v1/shots/{shot['id']}/voice-generations",
        json={"confirm_regenerate": True},
    )
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["id"] != old_task_id
    assert regenerated.json()["status"] == "succeeded"
    assert regenerated.json()["narration"] == "船已经靠岸。"
    replay = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert replay.json()["id"] == regenerated.json()["id"]
    assert _VoiceStub.calls == 2


def test_changed_narration_isolated_across_production_jobs(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _project, idea, shot = _ready_shot(workflow_client, workflow_pg, chat_server, monkeypatch, "旁白变更任务隔离")
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    job_a = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    job_a_id = job_a.json()["id"]
    generated = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    old_task_id = generated.json()["shots"][0]["task_id"]
    old_asset_id = generated.json()["shots"][0]["asset_id"]
    _change_shot_narration(workflow_client, shot["id"], "雾已经散尽。")
    job_b_id = _cancel_and_recreate(workflow_client, idea.id, job_a_id)
    listed_b = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed_b.json()["ready_count"] == 0
    assert listed_b.json()["shots"][0]["status"] == "missing"
    assert listed_b.json()["shots"][0]["asset_id"] is None
    skipped = workflow_client.post(f"/api/v1/video-productions/{job_b_id}/voiceovers", json={})
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["ready_count"] == 0
    blocked_shot = workflow_client.post(f"/api/v1/shots/{shot['id']}/voice-generations", json={})
    assert blocked_shot.status_code == 409
    assert blocked_shot.json()["detail"]["code"] == "voice_generation_confirm_required"
    assert _VoiceStub.calls == 1
    regenerated = workflow_client.post(
        f"/api/v1/video-productions/{job_b_id}/voiceovers",
        json={"confirm_regenerate": True},
    )
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["ready_count"] == 1
    new_task_id = regenerated.json()["shots"][0]["task_id"]
    new_asset_id = regenerated.json()["shots"][0]["asset_id"]
    assert new_task_id != old_task_id
    assert new_asset_id != old_asset_id
    listed_a = workflow_client.get(f"/api/v1/video-productions/{job_a_id}/voiceovers")
    assert listed_a.json()["shots"][0]["asset_id"] != new_asset_id
    assert listed_a.json()["shots"][0]["status"] == "missing"
    listed_b_again = workflow_client.get(f"/api/v1/video-productions/{job_b_id}/voiceovers")
    assert listed_b_again.json()["shots"][0]["task_id"] == new_task_id
    assert listed_b_again.json()["shots"][0]["asset_id"] == new_asset_id
    blocked_old = workflow_client.post(f"/api/v1/video-productions/{job_a_id}/voiceovers", json={})
    assert blocked_old.status_code == 409
    assert _VoiceStub.calls == 2
    with Session(workflow_pg.engine) as session:
        old_task = session.get(VoiceGenerationTask, UUID(old_task_id))
        new_task = session.get(VoiceGenerationTask, UUID(new_task_id))
        old_asset = session.get(Asset, UUID(old_asset_id))
        assert old_task is not None and new_task is not None and old_asset is not None
        assert old_task.production_job_id == UUID(job_a_id)
        assert new_task.production_job_id == UUID(job_b_id)
        assert old_task.asset_id == UUID(old_asset_id)
        assert old_task.status == "succeeded"
        assert old_asset.status == "active"
        assert new_task.narration == "雾已经散尽。"
        assert old_task.narration == shot["narration"]

