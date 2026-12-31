"""Zero-paid end-to-end film acceptance. Local stubs and uploaded stills only."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from types import SimpleNamespace

from app.core.config import Settings
from app.services.film_production import choose_visual_style
from tests.test_film_production import _accept_script, _mp3_bytes, _png_bytes

TWO_SHOTS = {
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
        },
        {
            "sequence_no": 2,
            "narration": "船还没有靠岸。",
            "visual_description": "近处缆绳特写",
            "scene_description": "码头缆桩",
            "duration_seconds": 1,
            "shot_type": "特写",
            "material_name": "缆绳特写图",
            "image_prompt": "码头缆绳，薄雾，写实",
        },
    ]
}


class _ChatStub(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = json.dumps(
            {"choices": [{"message": {"content": json.dumps(TWO_SHOTS, ensure_ascii=False)}}]},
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
        import base64

        type(self).calls += 1
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        if type(self).mode == "http500":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":"failed"}')
            return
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


def _patch_providers(monkeypatch, chat_server, voice_server) -> None:
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _chat_settings(chat_server))
    monkeypatch.setattr("app.api.v1.voice_generations.get_settings", lambda: _voice_settings(voice_server))
    monkeypatch.setattr("app.api.v1.film_productions.get_settings", lambda: _voice_settings(voice_server))


def _accept_shot_image(client: TestClient, project_id, idea_id, shot_id, png: bytes, name: str) -> str:
    uploaded = client.post(
        f"/api/v1/projects/{project_id}/assets/upload",
        data={"logical_name": name, "kind": "material", "content_idea_id": str(idea_id)},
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


def _create_topic_chain(client: TestClient, chat_server, voice_server, monkeypatch, tmp_path: Path, title: str):
    _patch_providers(monkeypatch, chat_server, voice_server)
    slug = f"film-acc-{uuid4().hex[:10]}"
    project = client.post(
        "/api/v1/projects",
        json={"slug": slug, "title": title, "status": "active"},
    )
    assert project.status_code == 201, project.text
    idea = client.post(
        f"/api/v1/projects/{project.json()['id']}/content-ideas",
        json={"title": f"{title}选题", "brief": "零付费成片验收", "status": "active"},
    )
    assert idea.status_code == 201, idea.text
    script = _accept_script(client, idea.json()["id"])
    breakdown = client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert breakdown.status_code == 200, breakdown.text
    shots = breakdown.json()["shots"]
    assert len(shots) == 2
    png = _png_bytes(tmp_path)
    for shot in shots:
        _accept_shot_image(
            client,
            project.json()["id"],
            idea.json()["id"],
            shot["id"],
            png,
            shot["requirement"]["name"],
        )
    job = client.post(f"/api/v1/content-ideas/{idea.json()['id']}/video-productions", json={})
    assert job.status_code == 201, job.text
    assert job.json()["status"] == "ready"
    return {
        "project": project.json(),
        "idea": idea.json(),
        "script": script,
        "shots": shots,
        "job": job.json(),
    }


def _probe(path: Path) -> dict:
    return json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
            text=True,
        )
    )


def _stream_duration(probe: dict, kind: str) -> float:
    for item in probe.get("streams") or []:
        if item.get("codec_type") == kind and item.get("duration"):
            return float(item["duration"])
    return float((probe.get("format") or {}).get("duration") or 0)


def _assert_playable_synced_film(path: Path, *, min_duration: float) -> dict:
    assert path.is_file() and path.stat().st_size > 0
    probe = _probe(path)
    kinds = {item.get("codec_type") for item in probe.get("streams") or []}
    assert "video" in kinds and "audio" in kinds
    format_name = str((probe.get("format") or {}).get("format_name") or "")
    assert "mp4" in format_name
    duration = float((probe.get("format") or {}).get("duration") or 0)
    assert duration >= min_duration
    video_duration = _stream_duration(probe, "video")
    audio_duration = _stream_duration(probe, "audio")
    assert abs(video_duration - audio_duration) <= 0.25
    assert abs(duration - min_duration) <= 0.35 or duration >= min_duration
    decode = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert decode.returncode == 0, decode.stderr
    return probe


def _save_evidence(name: str, payload: bytes | str) -> Path | None:
    root = os.environ.get("FILM_ACCEPTANCE_DIR", "").strip()
    if not root:
        return None
    target = Path(root)
    target.mkdir(parents=True, exist_ok=True)
    path = target / name
    if isinstance(payload, bytes):
        path.write_bytes(payload)
    else:
        path.write_text(payload, encoding="utf-8")
    return path


def test_topic_to_export_zero_paid_acceptance(
    workflow_client: TestClient,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chain = _create_topic_chain(
        workflow_client, chat_server, voice_server, monkeypatch, tmp_path, "成片验收项目"
    )
    job_id = chain["job"]["id"]
    voiced = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert voiced.status_code == 200, voiced.text
    assert voiced.json()["ready_count"] == 2
    assembled = workflow_client.post(f"/api/v1/video-productions/{job_id}/assemble", json={})
    assert assembled.status_code == 200, assembled.text
    body = assembled.json()
    assert body["subtitles"]["cue_count"] == 2
    assert "雾还没有散。" in body["subtitles"]["body"]
    assert "船还没有靠岸。" in body["subtitles"]["body"]
    compose = body["compose"]
    assert compose["status"] == "succeeded"
    assert compose["qc_status"] == "passed"
    video = workflow_client.get(f"/api/v1/assets/{compose['output_asset_id']}/file")
    assert video.status_code == 200
    assert video.headers["content-type"].startswith("video/mp4")
    target = tmp_path / "acceptance-film.mp4"
    target.write_bytes(video.content)
    probe = _assert_playable_synced_film(target, min_duration=1.8)
    film_duration = float((probe.get("format") or {}).get("duration") or 0)
    assert abs(film_duration - 2.0) <= 0.35
    srt = workflow_client.get(f"/api/v1/assets/{body['subtitles']['asset_id']}/file")
    assert srt.status_code == 200
    srt_text = srt.content.decode("utf-8")
    assert "雾还没有散。" in srt_text and "船还没有靠岸。" in srt_text
    assert "00:00:02,000" in srt_text
    assert abs(film_duration - 2.0) <= 0.35
    kinds = {item.get("codec_type") for item in probe.get("streams") or []}
    if "subtitle" not in kinds:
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
        bottom = raw[(height - 90) * width * 3 :]
        white = sum(
            1
            for index in range(0, len(bottom), 3)
            if bottom[index] > 200 and bottom[index + 1] > 200 and bottom[index + 2] > 200
        )
        assert white > 50
    files = list(storage_root.joinpath("videos").rglob("*.mp4"))
    assert files
    evidence = {
        "project_id": chain["project"]["id"],
        "idea_id": chain["idea"]["id"],
        "job_id": job_id,
        "compose": compose,
        "probe": {
            "duration": (probe.get("format") or {}).get("duration"),
            "size": (probe.get("format") or {}).get("size"),
            "streams": [
                {
                    "codec_type": item.get("codec_type"),
                    "codec_name": item.get("codec_name"),
                    "duration": item.get("duration"),
                    "width": item.get("width"),
                    "height": item.get("height"),
                }
                for item in probe.get("streams") or []
            ],
        },
        "srt": srt_text,
        "paid_api_called": False,
        "product_acceptance": False,
    }
    _save_evidence("acceptance-film.mp4", video.content)
    _save_evidence("acceptance-film.srt", srt_text)
    _save_evidence("acceptance-evidence.json", json.dumps(evidence, ensure_ascii=False, indent=2))
    frame = tmp_path / "acceptance-frame.png"
    subprocess.check_call(
        ["ffmpeg", "-y", "-ss", "0.2", "-i", str(target), "-frames:v", "1", str(frame)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    _save_evidence("acceptance-frame.png", frame.read_bytes())


def test_incomplete_materials_fail_before_export(
    workflow_client: TestClient,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _patch_providers(monkeypatch, chat_server, voice_server)
    project = workflow_client.post(
        "/api/v1/projects",
        json={"slug": f"film-miss-{uuid4().hex[:10]}", "title": "缺素材验收", "status": "active"},
    )
    idea = workflow_client.post(
        f"/api/v1/projects/{project.json()['id']}/content-ideas",
        json={"title": "缺素材选题", "brief": "失败路径", "status": "active"},
    )
    script = _accept_script(workflow_client, idea.json()["id"])
    breakdown = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert breakdown.status_code == 200, breakdown.text
    job = workflow_client.post(f"/api/v1/content-ideas/{idea.json()['id']}/video-productions", json={})
    assert job.status_code == 201, job.text
    blocked = workflow_client.post(f"/api/v1/video-productions/{job.json()['id']}/assemble", json={})
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["code"] in {"film_materials_incomplete", "film_voice_incomplete"}


def test_cancelled_topic_job_cannot_export(
    workflow_client: TestClient,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    chain = _create_topic_chain(
        workflow_client, chat_server, voice_server, monkeypatch, tmp_path, "取消验收项目"
    )
    job_id = chain["job"]["id"]
    voiced = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert voiced.status_code == 200, voiced.text
    cancelled = workflow_client.post(f"/api/v1/video-productions/{job_id}/cancel", json={})
    assert cancelled.status_code == 200
    blocked = workflow_client.post(f"/api/v1/video-productions/{job_id}/assemble", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "video_production_cancelled"


def test_voice_failure_retry_then_export(
    workflow_client: TestClient,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    chain = _create_topic_chain(
        workflow_client, chat_server, voice_server, monkeypatch, tmp_path, "配音重试验收"
    )
    shot_id = chain["shots"][0]["id"]
    _VoiceStub.mode = "http500"
    failed = workflow_client.post(f"/api/v1/shots/{shot_id}/voice-generations", json={})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "failed"
    blocked = workflow_client.post(f"/api/v1/video-productions/{chain['job']['id']}/assemble", json={})
    assert blocked.status_code == 422
    _VoiceStub.mode = "ok"
    retried = workflow_client.post(f"/api/v1/voice-generations/{failed.json()['id']}/retry", json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "succeeded"
    voiced = workflow_client.post(f"/api/v1/video-productions/{chain['job']['id']}/voiceovers", json={})
    assert voiced.status_code == 200, voiced.text
    assert voiced.json()["ready_count"] == 2
    assembled = workflow_client.post(f"/api/v1/video-productions/{chain['job']['id']}/assemble", json={})
    assert assembled.status_code == 200, assembled.text
    assert assembled.json()["compose"]["qc_status"] == "passed"


def test_corrupt_audio_compose_fails_then_retry_succeeds(
    workflow_client: TestClient,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chain = _create_topic_chain(
        workflow_client, chat_server, voice_server, monkeypatch, tmp_path, "合成重试验收"
    )
    job_id = chain["job"]["id"]
    voiced = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert voiced.status_code == 200, voiced.text
    asset_id = voiced.json()["shots"][0]["asset_id"]
    asset = workflow_client.get(f"/api/v1/assets/{asset_id}")
    assert asset.status_code == 200, asset.text
    audio_path = storage_root / asset.json()["storage_path"]
    original = audio_path.read_bytes()
    audio_path.write_bytes(b"not-an-audio-file")
    failed = workflow_client.post(f"/api/v1/video-productions/{job_id}/compose", json={})
    assert failed.status_code == 500
    assert failed.json()["detail"]["code"] == "film_compose_failed"
    audio_path.write_bytes(original)
    retried = workflow_client.post(f"/api/v1/video-productions/{job_id}/assemble", json={})
    assert retried.status_code == 200, retried.text
    video = workflow_client.get(f"/api/v1/assets/{retried.json()['compose']['output_asset_id']}/file")
    assert video.status_code == 200
    target = tmp_path / "retry-film.mp4"
    target.write_bytes(video.content)
    _assert_playable_synced_film(target, min_duration=1.8)
    _save_evidence("retry-film.mp4", video.content)


def _shot_text(**kwargs: str) -> SimpleNamespace:
    payload = {"visual_description": "", "scene_description": "", "image_prompt": ""}
    payload.update(kwargs)
    return SimpleNamespace(**payload)


def test_visual_style_follows_shot_keywords() -> None:
    assert choose_visual_style([_shot_text(visual_description="清晨码头全景")]) == "documentary_motion"
    assert choose_visual_style([_shot_text(image_prompt="科技芯片界面")]) == "tech_3d"
    assert choose_visual_style([_shot_text(scene_description="卡通角色")]) == "character_2d3d"


def _long_mp3_bytes(directory: Path) -> bytes:
    target = directory / "long-tone.mp3"
    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.4",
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


def test_voice_longer_than_shot_sets_film_duration(
    workflow_client: TestClient,
    chat_server,
    voice_server,
    storage_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    _VoiceStub.mp3 = _long_mp3_bytes(tmp_path)
    chain = _create_topic_chain(
        workflow_client, chat_server, voice_server, monkeypatch, tmp_path, "长配音验收"
    )
    job_id = chain["job"]["id"]
    voiced = workflow_client.post(f"/api/v1/video-productions/{job_id}/voiceovers", json={})
    assert voiced.status_code == 200, voiced.text
    assembled = workflow_client.post(f"/api/v1/video-productions/{job_id}/assemble", json={})
    assert assembled.status_code == 200, assembled.text
    srt_body = assembled.json()["subtitles"]["body"]
    last_end = srt_body.strip().splitlines()[-2].split(" --> ")[1]
    hours, minutes, rest = last_end.split(":")
    seconds, millis = rest.split(",")
    subtitle_seconds = int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000
    assert subtitle_seconds > 2.0
    video = workflow_client.get(f"/api/v1/assets/{assembled.json()['compose']['output_asset_id']}/file")
    assert video.status_code == 200
    target = tmp_path / "long-voice-film.mp4"
    target.write_bytes(video.content)
    probe = _assert_playable_synced_film(target, min_duration=2.6)
    film_duration = float((probe.get("format") or {}).get("duration") or 0)
    assert abs(film_duration - subtitle_seconds) <= 0.35
    _save_evidence("long-voice-film.mp4", video.content)
