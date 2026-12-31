"""Subtitle generation, FFmpeg compose, and local quality checks."""

from __future__ import annotations

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from tests.workflow_factory import add_idea, add_project

SHOT_JSON = {
    "shots": [
        {
            "sequence_no": 1,
            "narration": "雾还没有散。",
            "visual_description": "清晨码头全景",
            "scene_description": "安静的码头",
            "duration_seconds": 1,
            "shot_type": "全景",
            "material_name": "码头全景图",
            "image_prompt": "清晨码头，薄雾，写实",
        }
    ]
}


class _ChatStub(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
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
    mp3 = b""

    def do_POST(self) -> None:  # noqa: N802
        import base64

        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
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


def _mp3_bytes(directory: Path) -> bytes:
    target = directory / "tone.mp3"
    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.6",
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


def _png_bytes(directory: Path) -> bytes:
    target = directory / "frame.png"
    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=0.1",
            "-frames:v",
            "1",
            str(target),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return target.read_bytes()


@pytest.fixture
def chat_server():
    server, thread = _serve(_ChatStub)
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=2)


@pytest.fixture
def voice_server(tmp_path: Path):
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
    monkeypatch.setattr("app.services.film_production.get_storage_root", lambda: root)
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


def _accept_shot_image(client: TestClient, project_id, idea_id, shot_id, png: bytes) -> str:
    uploaded = client.post(
        f"/api/v1/projects/{project_id}/assets/upload",
        data={"logical_name": "码头全景图", "kind": "material", "content_idea_id": str(idea_id)},
        files={"file": ("frame.png", BytesIO(png), "image/png")},
    )
    assert uploaded.status_code == 201, uploaded.text
    asset_id = uploaded.json()["id"]
    linked = client.post(f"/api/v1/shots/{shot_id}/assets", json={"asset_id": asset_id})
    assert linked.status_code == 200, linked.text
    submitted = client.post(f"/api/v1/assets/{asset_id}/submit-review", json={})
    assert submitted.status_code == 200, submitted.text
    artifact_id = submitted.json()["review_artifact_id"]
    reviewed = client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={"decision": "approve", "comment": "画面可用", "apply": True, "reviewer_role": "reviewer"},
    )
    assert reviewed.status_code == 201, reviewed.text
    return asset_id


def _ready_film_job(
    client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    monkeypatch,
    tmp_path: Path,
    title: str,
    *,
    with_image: bool = True,
    with_voice: bool = True,
):
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _chat_settings(chat_server))
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    monkeypatch.setattr("app.api.v1.film_productions.get_settings", lambda: _voice_settings(voice_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title=title)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title=f"{title}选题")
    script = _accept_script(client, idea.id)
    breakdown = client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert breakdown.status_code == 200, breakdown.text
    shot = breakdown.json()["shots"][0]
    if with_image:
        _accept_shot_image(client, project.id, idea.id, shot["id"], _png_bytes(tmp_path))
    job = client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert job.status_code == 201, job.text
    if with_voice:
        voiced = client.post(f"/api/v1/video-productions/{job.json()['id']}/voiceovers", json={})
        assert voiced.status_code == 200, voiced.text
        assert voiced.json()["ready_count"] == 1
    return job.json()


def test_compose_requires_accepted_images_and_voice(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    job = _ready_film_job(
        workflow_client,
        workflow_pg,
        chat_server,
        voice_server,
        monkeypatch,
        tmp_path,
        "缺素材成片",
        with_image=False,
        with_voice=False,
    )
    blocked = workflow_client.post(f"/api/v1/video-productions/{job['id']}/compose", json={})
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["code"] == "film_materials_incomplete"


def test_subtitles_and_compose_export_qc_passed_film(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = _ready_film_job(
        workflow_client,
        workflow_pg,
        chat_server,
        voice_server,
        monkeypatch,
        tmp_path,
        "成片导出项目",
    )
    missing = workflow_client.get(f"/api/v1/video-productions/{job['id']}/subtitles")
    assert missing.status_code == 404
    subtitles = workflow_client.post(f"/api/v1/video-productions/{job['id']}/subtitles", json={})
    assert subtitles.status_code == 200, subtitles.text
    assert subtitles.json()["cue_count"] == 1
    assert "雾还没有散。" in subtitles.json()["body"]
    replay = workflow_client.post(f"/api/v1/video-productions/{job['id']}/subtitles", json={})
    assert replay.json()["id"] == subtitles.json()["id"]
    composed = workflow_client.post(f"/api/v1/video-productions/{job['id']}/compose", json={})
    assert composed.status_code == 200, composed.text
    body = composed.json()
    assert body["status"] == "succeeded"
    assert body["qc_status"] == "passed"
    assert body["visual_style"] == "documentary_motion"
    assert body["output_asset_id"]
    video = workflow_client.get(f"/api/v1/assets/{body['output_asset_id']}/file")
    assert video.status_code == 200
    assert video.headers["content-type"].startswith("video/mp4")
    target = tmp_path / "out.mp4"
    target.write_bytes(video.content)
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(target)],
        text=True,
    )
    kinds = {item.get("codec_type") for item in json.loads(probe)["streams"]}
    assert "video" in kinds and "audio" in kinds
    srt_asset = workflow_client.get(f"/api/v1/assets/{subtitles.json()['asset_id']}/file")
    assert srt_asset.status_code == 200
    assert "雾还没有散。" in srt_asset.content.decode("utf-8")
    if "subtitle" in kinds:
        extracted = tmp_path / "extracted.srt"
        subprocess.check_call(
            ["ffmpeg", "-y", "-i", str(target), "-map", "0:s:0", str(extracted)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert "雾还没有散。" in extracted.read_text(encoding="utf-8")
    else:
        raw = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                "0.2",
                "-i",
                str(target),
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "pipe:1",
            ]
        )
        width, height = 1280, 720
        assert len(raw) == width * height * 3
        bottom = raw[(height - 90) * width * 3 :]
        white = sum(
            1
            for index in range(0, len(bottom), 3)
            if bottom[index] > 200 and bottom[index + 1] > 200 and bottom[index + 2] > 200
        )
        assert white > 50
    again = workflow_client.post(f"/api/v1/video-productions/{job['id']}/compose", json={})
    assert again.json()["id"] == body["id"]
    assembled = workflow_client.post(f"/api/v1/video-productions/{job['id']}/assemble", json={})
    assert assembled.status_code == 200, assembled.text
    assert assembled.json()["compose"]["output_asset_id"] == body["output_asset_id"]
    files = list(storage_root.joinpath("videos").rglob("*.mp4"))
    assert files


def test_cancelled_job_cannot_assemble(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    job = _ready_film_job(
        workflow_client,
        workflow_pg,
        chat_server,
        voice_server,
        monkeypatch,
        tmp_path,
        "取消后不能成片",
    )
    cancelled = workflow_client.post(f"/api/v1/video-productions/{job['id']}/cancel", json={})
    assert cancelled.status_code == 200
    blocked = workflow_client.post(f"/api/v1/video-productions/{job['id']}/assemble", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "video_production_cancelled"
    blocked_subtitles = workflow_client.post(f"/api/v1/video-productions/{job['id']}/subtitles", json={})
    assert blocked_subtitles.status_code == 409
    assert blocked_subtitles.json()["detail"]["code"] == "video_production_cancelled"
    blocked_compose = workflow_client.post(f"/api/v1/video-productions/{job['id']}/compose", json={})
    assert blocked_compose.status_code == 409
    assert blocked_compose.json()["detail"]["code"] == "video_production_cancelled"
    missing = workflow_client.get(f"/api/v1/video-productions/{job['id']}/subtitles")
    assert missing.status_code == 404


def test_archived_idea_or_project_cannot_assemble(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    job = _ready_film_job(
        workflow_client,
        workflow_pg,
        chat_server,
        voice_server,
        monkeypatch,
        tmp_path,
        "归档选题不能成片",
    )
    archived_idea = workflow_client.post(f"/api/v1/content-ideas/{job['content_idea_id']}/archive")
    assert archived_idea.status_code == 200, archived_idea.text
    for path in ("assemble", "subtitles", "compose"):
        blocked = workflow_client.post(f"/api/v1/video-productions/{job['id']}/{path}", json={})
        assert blocked.status_code == 422, blocked.text
        assert blocked.json()["detail"]["code"] == "content_idea_archived"

    project_job = _ready_film_job(
        workflow_client,
        workflow_pg,
        chat_server,
        voice_server,
        monkeypatch,
        tmp_path,
        "归档项目不能成片",
    )
    archived_project = workflow_client.post(f"/api/v1/projects/{project_job['project_id']}/archive")
    assert archived_project.status_code == 200, archived_project.text
    for path in ("assemble", "subtitles", "compose"):
        blocked = workflow_client.post(f"/api/v1/video-productions/{project_job['id']}/{path}", json={})
        assert blocked.status_code == 422, blocked.text
        assert blocked.json()["detail"]["code"] == "project_archived"


def test_film_writes_use_workflow_lock_order(
    workflow_client: TestClient,
    workflow_pg,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    import app.services.film_production as film

    job = _ready_film_job(
        workflow_client,
        workflow_pg,
        chat_server,
        voice_server,
        monkeypatch,
        tmp_path,
        "成片锁顺序",
        with_voice=True,
    )
    calls: list[str] = []
    real_write = film.workflow_write
    real_project = film.lock_project
    real_idea = film.lock_content_idea

    def spy_write(session):
        calls.append("workflow_write")
        return real_write(session)

    def spy_project(*args, **kwargs):
        calls.append("project")
        return real_project(*args, **kwargs)

    def spy_idea(*args, **kwargs):
        calls.append("content_idea")
        return real_idea(*args, **kwargs)

    monkeypatch.setattr(film, "workflow_write", spy_write)
    monkeypatch.setattr(film, "lock_project", spy_project)
    monkeypatch.setattr(film, "lock_content_idea", spy_idea)
    assembled = workflow_client.post(f"/api/v1/video-productions/{job['id']}/assemble", json={})
    assert assembled.status_code == 200, assembled.text
    assert calls[:3] == ["workflow_write", "project", "content_idea"]
