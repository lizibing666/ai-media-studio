"""Video production jobs, readiness, cancel, and FFmpeg composition."""

from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Asset, VideoProductionJob, VideoTask, VoiceGenerationTask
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


@pytest.fixture
def stub_server():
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
    monkeypatch.setattr("app.services.video_production.get_storage_root", lambda: root)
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
    assert client.post(f"/api/v1/artifact-versions/{artifact_id}/submit", json={}).status_code == 200
    reviewed = client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={"decision": "approve", "comment": "可以通过", "apply": True, "reviewer_role": "reviewer"},
    )
    assert reviewed.status_code == 201, reviewed.text
    return client.get(f"/api/v1/artifact-versions/{artifact_id}").json()


def _ready_breakdown(client: TestClient, workflow_pg, stub_server, monkeypatch, title: str):
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title=title)
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title=f"{title}选题")
    script = _accept_script(client, idea.id)
    breakdown = client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert breakdown.status_code == 200, breakdown.text
    return project, idea, script, breakdown.json()


def _accept_shot_image(client: TestClient, project_id, idea_id, shot_id, name: str) -> str:
    uploaded = client.post(
        f"/api/v1/projects/{project_id}/assets/upload",
        data={"logical_name": name, "kind": "material", "content_idea_id": str(idea_id)},
        files={"file": (f"{name}.png", BytesIO(PNG), "image/png")},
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


def test_create_requires_accepted_script_and_breakdown(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="未就绪项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="未就绪选题")
    missing_script = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert missing_script.status_code == 422
    assert missing_script.json()["detail"]["code"] == "script_not_accepted"
    script = _accept_script(workflow_client, idea.id)
    missing_breakdown = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert missing_breakdown.status_code == 422
    assert missing_breakdown.json()["detail"]["code"] == "shot_breakdown_required"
    readiness = workflow_client.get(f"/api/v1/content-ideas/{idea.id}/video-production-readiness")
    assert readiness.status_code == 200
    assert readiness.json()["can_create"] is False
    assert "shot_breakdown_required" in readiness.json()["blockers"]
    monkeypatch.setattr("app.api.v1.shots.get_settings", lambda: _settings(stub_server))
    created = workflow_client.post(f"/api/v1/artifact-versions/{script['id']}/shot-breakdown", json={})
    assert created.status_code == 200, created.text


def test_blocked_job_becomes_ready_after_accepted_images(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, _script, breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "成片项目"
    )
    created = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/video-productions",
        json={"title": "晨雾码头成片"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "blocked"
    assert body["shot_count"] == 2
    assert body["accepted_shot_count"] == 0
    assert body["video_task_id"]
    replay = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert replay.status_code == 201
    assert replay.json()["id"] == body["id"]
    for index, shot in enumerate(breakdown["shots"], start=1):
        _accept_shot_image(workflow_client, project.id, idea.id, shot["id"], f"shot-{index}")
    live = workflow_client.get(f"/api/v1/video-productions/{body['id']}")
    assert live.status_code == 200, live.text
    assert live.json()["status"] == "ready"
    refreshed = workflow_client.post(f"/api/v1/video-productions/{body['id']}/refresh", json={})
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["status"] == "ready"
    assert refreshed.json()["accepted_shot_count"] == 2
    listed = workflow_client.get(f"/api/v1/projects/{project.id}/video-productions")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    with Session(workflow_pg.engine) as session:
        task = session.get(VideoTask, body["video_task_id"])
        assert task is not None
        assert task.status == "draft"
        job = session.scalar(select(VideoProductionJob).where(VideoProductionJob.id == body["id"]))
        assert job is not None
        assert job.status == "ready"


def test_archived_accepted_image_blocks_ready_job(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, _script, breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "归档图片项目"
    )
    created = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert created.status_code == 201, created.text
    asset_ids = []
    for index, shot in enumerate(breakdown["shots"], start=1):
        asset_ids.append(_accept_shot_image(workflow_client, project.id, idea.id, shot["id"], f"arch-{index}"))
    ready = workflow_client.get(f"/api/v1/video-productions/{created.json()['id']}")
    assert ready.json()["status"] == "ready"
    archived = workflow_client.post(f"/api/v1/assets/{asset_ids[0]}/archive", json={})
    assert archived.status_code == 200, archived.text
    blocked = workflow_client.get(f"/api/v1/video-productions/{created.json()['id']}")
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["status"] == "blocked"
    assert blocked.json()["accepted_shot_count"] == 1


def test_cancel_hides_job_and_allows_a_new_one(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _project, idea, _script, _breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "取消项目"
    )
    created = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert created.status_code == 201, created.text
    cancelled = workflow_client.post(f"/api/v1/video-productions/{created.json()['id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    with Session(workflow_pg.engine) as session:
        task = session.get(VideoTask, created.json()["video_task_id"])
        assert task is not None
        assert task.status == "cancelled"
    blocked = workflow_client.post(f"/api/v1/video-productions/{created.json()['id']}/refresh", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "video_production_cancelled"
    again = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert again.status_code == 201, again.text
    assert again.json()["id"] != created.json()["id"]
    missing = workflow_client.get(f"/api/v1/video-productions/{uuid4()}")
    assert missing.status_code == 404
    rejected = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/video-productions",
        json={"workspace_id": str(uuid4())},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "workspace_id_not_allowed"
    cancelled_again = workflow_client.post(
        f"/api/v1/video-productions/{again.json()['id']}/cancel",
        json={},
    )
    assert cancelled_again.status_code == 200, cancelled_again.text
    blank = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/video-productions",
        json={"title": "   "},
    )
    assert blank.status_code == 422
    assert blank.json()["detail"]["code"] == "video_production_title_invalid"


def test_writes_use_workflow_lock_order(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.video_production as production

    _project, idea, _script, _breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "锁顺序项目"
    )
    calls: list[str] = []
    real_write = production.workflow_write
    real_project = production.lock_project
    real_idea = production.lock_content_idea

    def spy_write(session):
        calls.append("workflow_write")
        return real_write(session)

    def spy_project(*args, **kwargs):
        calls.append("project")
        return real_project(*args, **kwargs)

    def spy_idea(*args, **kwargs):
        calls.append("content_idea")
        return real_idea(*args, **kwargs)

    monkeypatch.setattr(production, "workflow_write", spy_write)
    monkeypatch.setattr(production, "lock_project", spy_project)
    monkeypatch.setattr(production, "lock_content_idea", spy_idea)
    created = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert created.status_code == 201, created.text
    assert calls[:3] == ["workflow_write", "project", "content_idea"]
    calls.clear()
    refreshed = workflow_client.post(f"/api/v1/video-productions/{created.json()['id']}/refresh", json={})
    assert refreshed.status_code == 200, refreshed.text
    assert calls[:3] == ["workflow_write", "project", "content_idea"]
    calls.clear()
    cancelled = workflow_client.post(f"/api/v1/video-productions/{created.json()['id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    assert calls[:3] == ["workflow_write", "project", "content_idea"]


def test_archived_project_or_idea_cannot_create(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del storage_root
    project, idea, _script, breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "归档就绪项目"
    )
    for shot in breakdown["shots"]:
        _accept_shot_image(workflow_client, project.id, idea.id, shot["id"], f"ready-{shot['sequence_no']}")
    ready = workflow_client.get(f"/api/v1/content-ideas/{idea.id}/video-production-readiness")
    assert ready.status_code == 200, ready.text
    assert ready.json()["can_create"] is True
    archived_idea = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/archive")
    assert archived_idea.status_code == 200, archived_idea.text
    idea_readiness = workflow_client.get(f"/api/v1/content-ideas/{idea.id}/video-production-readiness")
    assert idea_readiness.status_code == 200, idea_readiness.text
    assert idea_readiness.json()["can_create"] is False
    assert "content_idea_archived" in idea_readiness.json()["blockers"]
    idea_create = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert idea_create.status_code == 422
    assert idea_create.json()["detail"]["code"] == "content_idea_archived"

    project2, idea2, _script2, breakdown2 = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "归档项目本身"
    )
    for shot in breakdown2["shots"]:
        _accept_shot_image(workflow_client, project2.id, idea2.id, shot["id"], f"proj-{shot['sequence_no']}")
    archived_project = workflow_client.post(f"/api/v1/projects/{project2.id}/archive")
    assert archived_project.status_code == 200, archived_project.text
    project_readiness = workflow_client.get(f"/api/v1/content-ideas/{idea2.id}/video-production-readiness")
    assert project_readiness.status_code == 200, project_readiness.text
    assert project_readiness.json()["can_create"] is False
    assert "project_archived" in project_readiness.json()["blockers"]
    project_create = workflow_client.post(f"/api/v1/content-ideas/{idea2.id}/video-productions", json={})
    assert project_create.status_code == 422
    assert project_create.json()["detail"]["code"] == "project_archived"


def test_list_filters_cancelled_and_paginates_in_sql(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.video_production as production

    project, idea, _script, _breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "分页项目"
    )
    first = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert first.status_code == 201, first.text
    cancelled = workflow_client.post(f"/api/v1/video-productions/{first.json()['id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    second = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert second.status_code == 201, second.text
    cancelled_again = workflow_client.post(f"/api/v1/video-productions/{second.json()['id']}/cancel", json={})
    assert cancelled_again.status_code == 200, cancelled_again.text
    active = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert active.status_code == 201, active.text

    presented: list[str] = []
    real_present = production.present_job

    def spy_present(session, job):
        presented.append(str(job.id))
        return real_present(session, job)

    monkeypatch.setattr(production, "present_job", spy_present)
    listed = workflow_client.get(
        f"/api/v1/projects/{project.id}/video-productions",
        params={"page": 1, "page_size": 1},
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 1
    assert len(body["items"]) == 1
    assert body["items"][0]["id"] == active.json()["id"]
    assert presented == [active.json()["id"]]

    presented.clear()
    cancelled_page = workflow_client.get(
        f"/api/v1/projects/{project.id}/video-productions",
        params={"status": "cancelled", "page": 1, "page_size": 1},
    )
    assert cancelled_page.status_code == 200, cancelled_page.text
    cancelled_body = cancelled_page.json()
    assert cancelled_body["total"] == 2
    assert len(cancelled_body["items"]) == 1
    assert cancelled_body["items"][0]["status"] == "cancelled"
    assert len(presented) == 1


def test_empty_shot_breakdown_requires_shots(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _project, idea, _script, breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "空镜头项目"
    )
    created = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert created.status_code == 201, created.text
    for shot in breakdown["shots"]:
        deleted = workflow_client.delete(f"/api/v1/shots/{shot['id']}")
        assert deleted.status_code == 200, deleted.text
    readiness = workflow_client.get(f"/api/v1/content-ideas/{idea.id}/video-production-readiness")
    assert readiness.status_code == 200, readiness.text
    assert readiness.json()["can_create"] is False
    assert readiness.json()["shot_count"] == 0
    assert readiness.json()["blockers"] == ["shot_breakdown_required"]
    blocked_create = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert blocked_create.status_code == 201
    assert blocked_create.json()["id"] == created.json()["id"]
    refreshed = workflow_client.post(f"/api/v1/video-productions/{created.json()['id']}/refresh", json={})
    assert refreshed.status_code == 422
    assert refreshed.json()["detail"]["code"] == "shot_breakdown_required"
    cancelled = workflow_client.post(f"/api/v1/video-productions/{created.json()['id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    create_after_cancel = workflow_client.post(f"/api/v1/content-ideas/{idea.id}/video-productions", json={})
    assert create_after_cancel.status_code == 422
    assert create_after_cancel.json()["detail"]["code"] == "shot_breakdown_required"


def _seed_voiceover(
    workflow_pg,
    storage_root: Path,
    *,
    workspace_id,
    project_id,
    idea_id,
    job_id,
    shot: dict,
    frequency: int,
) -> None:
    asset_id = uuid4()
    relative = f"audio/{workspace_id}/{project_id}/{asset_id}.mp3"
    target = storage_root.joinpath(*relative.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", f"sine=frequency={frequency}:duration=1.5",
            "-ac", "1", "-ar", "24000", "-b:a", "64k", str(target),
        ]
    )
    payload = target.read_bytes()
    with Session(workflow_pg.engine) as session:
        session.add(
            Asset(
                id=asset_id,
                workspace_id=workspace_id,
                project_id=project_id,
                kind="audio",
                logical_name=f"voice-{shot['shot_key']}",
                version=1,
                storage_path=relative,
                byte_size=len(payload),
                format="mp3",
                origin="generate",
                status="active",
                checksum_sha256=hashlib.sha256(payload).hexdigest(),
                duration_ms=1500,
                content_idea_id=idea_id,
                shot_key=shot["shot_key"],
                mime_type="audio/mpeg",
            )
        )
        session.add(
            VoiceGenerationTask(
                workspace_id=workspace_id,
                project_id=project_id,
                content_idea_id=idea_id,
                shot_id=shot["id"],
                production_job_id=job_id,
                status="succeeded",
                narration=shot["narration"],
                speaker="stub-speaker",
                provider="local-stub",
                model="stub-model",
                asset_id=asset_id,
                retry_count=0,
                provider_call_count=1,
            )
        )
        session.commit()


def test_compose_requires_images_and_voiceovers_then_renders_mp4(
    workflow_client: TestClient,
    workflow_pg,
    stub_server,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, idea, _script, breakdown = _ready_breakdown(
        workflow_client, workflow_pg, stub_server, monkeypatch, "合成项目"
    )
    created = workflow_client.post(
        f"/api/v1/content-ideas/{idea.id}/video-productions", json={}
    )
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]

    not_ready = workflow_client.post(
        f"/api/v1/video-productions/{job_id}/compose", json={}
    )
    assert not_ready.status_code == 422, not_ready.text
    assert not_ready.json()["detail"]["code"] == "composition_not_ready"
    assert "shot_1_image_missing" in not_ready.json()["detail"]["blockers"]

    for index, shot in enumerate(breakdown["shots"], start=1):
        _accept_shot_image(
            workflow_client, project.id, idea.id, shot["id"], f"compose-{index}"
        )
    still_missing_voice = workflow_client.post(
        f"/api/v1/video-productions/{job_id}/compose", json={}
    )
    assert still_missing_voice.status_code == 422
    assert "shot_1_voiceover_missing" in still_missing_voice.json()["detail"]["blockers"]

    for index, shot in enumerate(breakdown["shots"], start=1):
        _seed_voiceover(
            workflow_pg,
            storage_root,
            workspace_id=workflow_pg.workspace_id,
            project_id=project.id,
            idea_id=idea.id,
            job_id=job_id,
            shot=shot,
            frequency=300 + index * 60,
        )

    composed = workflow_client.post(
        f"/api/v1/video-productions/{job_id}/compose", json={}
    )
    assert composed.status_code == 200, composed.text
    body = composed.json()
    assert body["status"] == "done"
    assert body["composed_asset_id"]
    assert body["composition_error"] is None
    assert body["composed_duration_ms"] >= 3000

    composition = workflow_client.get(f"/api/v1/video-productions/{job_id}/composition")
    assert composition.status_code == 200, composition.text
    assert composition.json()["status"] == "done"
    assert composition.json()["composed_asset_id"] == body["composed_asset_id"]

    with Session(workflow_pg.engine) as session:
        asset = session.get(Asset, body["composed_asset_id"])
        assert asset is not None
        assert asset.kind == "video"
        assert asset.origin == "ffmpeg"
        assert asset.mime_type == "video/mp4"
        rendered = storage_root.joinpath(*asset.storage_path.split("/"))
        assert rendered.is_file() and rendered.stat().st_size > 10_000
        probe = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=p=0",
                str(rendered),
            ],
            text=True,
        ).strip()
        assert probe == "1080,1920"
