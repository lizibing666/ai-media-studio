"""Local image upload, file serving, and reused human review."""

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.session import create_db_engine, get_db
from app.main import app
from app.services.asset_files import detect_image, validate_image_upload

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)
SVG = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_db_engine()
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        if outer.is_active:
            outer.rollback()
        connection.close()
        engine.dispose()


@pytest.fixture
def storage_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "storage"
    for name in ("projects", "audio", "videos", "covers", "assets"):
        (root / name).mkdir(parents=True)
    monkeypatch.setattr("app.services.assets.get_storage_root", lambda: root)
    monkeypatch.setattr("app.services.asset_files.get_storage_root", lambda: root)
    monkeypatch.setattr("app.api.v1.assets.get_storage_root", lambda: root)
    return root


@pytest.fixture
def client(db_session: Session, storage_root: Path) -> Iterator[TestClient]:
    del storage_root

    def override_db() -> Iterator[Session]:
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _slug() -> str:
    return f"p02-{uuid4().hex[:10]}"


def _project(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": "图片项目", "status": "active"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _idea(client: TestClient, project_id: str) -> dict:
    response = client.post(
        f"/api/v1/projects/{project_id}/content-ideas",
        json={"title": "图片选题", "status": "active"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _accept_script(client: TestClient, idea_id: str) -> dict:
    created = client.post(
        f"/api/v1/content-ideas/{idea_id}/artifact-versions",
        json={
            "artifact_type": "script",
            "artifact_key": "episode",
            "title": "已审脚本",
            "content_format": "plain_text",
            "body": "镜头一：工作室桌面。",
        },
    )
    assert created.status_code == 201, created.text
    artifact_id = created.json()["id"]
    submitted = client.post(f"/api/v1/artifact-versions/{artifact_id}/submit", json={})
    assert submitted.status_code == 200, submitted.text
    reviewed = client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={
            "decision": "approve",
            "comment": None,
            "apply": True,
            "reviewer_role": "reviewer",
        },
    )
    assert reviewed.status_code == 201, reviewed.text
    return submitted.json()


def _upload(
    client: TestClient,
    project_id: str,
    *,
    name: str = "shot.png",
    payload: bytes = PNG,
    content_type: str = "image/png",
    logical_name: str = "镜头图",
    idea_id: str | None = None,
    shot_key: str | None = None,
):
    data = {"logical_name": logical_name, "kind": "material"}
    if idea_id:
        data["content_idea_id"] = idea_id
    if shot_key:
        data["shot_key"] = shot_key
    return client.post(
        f"/api/v1/projects/{project_id}/assets/upload",
        data=data,
        files={"file": (name, BytesIO(payload), content_type)},
    )


def test_detect_image_accepts_png_and_rejects_svg() -> None:
    assert detect_image(PNG) == ("image/png", "png")
    with pytest.raises(Exception):
        detect_image(SVG)


def test_validate_rejects_extension_mismatch() -> None:
    with pytest.raises(Exception):
        validate_image_upload(filename="shot.jpg", content_type="image/jpeg", payload=PNG)


def test_upload_stores_file_and_returns_preview(client: TestClient, storage_root: Path) -> None:
    project = _project(client)
    response = _upload(client, project["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["origin"] == "upload"
    assert body["mime_type"] == "image/png"
    assert body["preview_available"] is True
    assert body["review_status"] is None
    stored = storage_root / body["storage_path"]
    assert stored.is_file()
    assert stored.read_bytes() == PNG
    preview = client.get(f"/api/v1/assets/{body['id']}/file")
    assert preview.status_code == 200
    assert preview.content == PNG
    assert preview.headers["content-type"].startswith("image/png")
    listed = client.get(f"/api/v1/projects/{project['id']}/assets")
    assert listed.json()["items"][0]["id"] == body["id"]


def test_upload_rejects_svg_and_does_not_write(client: TestClient, storage_root: Path) -> None:
    project = _project(client)
    response = _upload(
        client,
        project["id"],
        name="bad.svg",
        payload=SVG,
        content_type="image/svg+xml",
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "asset_file_invalid"
    assert list((storage_root / "assets").rglob("*")) == []


def test_upload_rejects_workspace_id(client: TestClient) -> None:
    project = _project(client)
    response = client.post(
        f"/api/v1/projects/{project['id']}/assets/upload",
        data={"logical_name": "镜头图", "kind": "material", "workspace_id": project["workspace_id"]},
        files={"file": ("shot.png", BytesIO(PNG), "image/png")},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "workspace_id_not_allowed"


def test_review_reuses_artifact_queue(client: TestClient) -> None:
    project = _project(client)
    idea = _idea(client, project["id"])
    _accept_script(client, idea["id"])
    uploaded = _upload(client, project["id"], idea_id=idea["id"], shot_key="shot-01")
    assert uploaded.status_code == 201, uploaded.text
    asset = uploaded.json()
    assert asset["content_idea_id"] == idea["id"]
    assert asset["shot_key"] == "shot-01"
    submitted = client.post(f"/api/v1/assets/{asset['id']}/submit-review", json={})
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["review_status"] == "submitted"
    artifact_id = submitted.json()["review_artifact_id"]
    detail = client.get(f"/api/v1/artifact-versions/{artifact_id}")
    assert detail.json()["artifact_type"] == "shot_image"
    assert detail.json()["asset_id"] == asset["id"]
    assert detail.json()["status"] == "submitted"
    approved = client.post(
        f"/api/v1/artifact-versions/{artifact_id}/reviews",
        json={
            "decision": "approve",
            "comment": "可用",
            "apply": True,
            "reviewer_role": "reviewer",
        },
    )
    assert approved.status_code == 201, approved.text
    after = client.get(f"/api/v1/assets/{asset['id']}")
    assert after.json()["review_status"] == "accepted"


def test_submit_requires_accepted_script(client: TestClient) -> None:
    project = _project(client)
    idea = _idea(client, project["id"])
    uploaded = _upload(client, project["id"], idea_id=idea["id"])
    assert uploaded.status_code == 201, uploaded.text
    blocked = client.post(f"/api/v1/assets/{uploaded.json()['id']}/submit-review", json={})
    assert blocked.status_code == 422
    assert blocked.json()["detail"]["code"] == "asset_script_required"


def test_image_status_does_not_expose_secrets(client: TestClient) -> None:
    response = client.get("/api/v1/ai/image-status")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"configured", "provider", "model"}
    assert "key" not in str(body).lower()
