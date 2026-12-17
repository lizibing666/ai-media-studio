"""Project API tests. Inserts stay inside a rolled-back transaction."""

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import app
from app.models import Project, VideoTask, Workspace


@pytest.fixture
def db_session() -> Iterator[Session]:
    from app.db.session import create_db_engine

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
def client(db_session: Session) -> Iterator[TestClient]:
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


def _slug(prefix: str = "p") -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _create(client: TestClient, slug: str, title: str, status: str = "draft") -> dict:
    response = client.post(
        "/api/v1/projects",
        json={"slug": slug, "title": title, "status": status},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_create_project(client: TestClient) -> None:
    slug = _slug()
    body = _create(client, slug, "海边选题", "active")
    assert body["slug"] == slug
    assert body["title"] == "海边选题"
    assert body["status"] == "active"
    assert body["summary"] is None
    assert body["workspace_id"]


def test_duplicate_slug_returns_409(client: TestClient) -> None:
    slug = _slug()
    _create(client, slug, "第一份")
    response = client.post("/api/v1/projects", json={"slug": slug, "title": "第二份"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "project_slug_conflict"
    listed = client.get("/api/v1/projects", params={"keyword": slug})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_list_pagination(client: TestClient) -> None:
    prefix = uuid4().hex[:8]
    for index in range(3):
        _create(client, f"{prefix}-{index}", f"分页{index}")
    first = client.get("/api/v1/projects", params={"keyword": prefix, "page": 1, "page_size": 2})
    second = client.get("/api/v1/projects", params={"keyword": prefix, "page": 2, "page_size": 2})
    assert first.status_code == 200
    assert first.json()["total"] == 3
    assert len(first.json()["items"]) == 2
    assert second.json()["total"] == 3
    assert len(second.json()["items"]) == 1


def test_status_filter_hides_archived_by_default(client: TestClient) -> None:
    prefix = uuid4().hex[:8]
    draft = _create(client, f"{prefix}-draft", "草稿")
    active = _create(client, f"{prefix}-active", "进行中", "active")
    archived = _create(client, f"{prefix}-done", "待归档")
    archive = client.post(f"/api/v1/projects/{archived['id']}/archive")
    assert archive.status_code == 200
    default_list = client.get("/api/v1/projects", params={"keyword": prefix})
    slugs = {item["slug"] for item in default_list.json()["items"]}
    assert draft["slug"] in slugs
    assert active["slug"] in slugs
    assert archived["slug"] not in slugs
    only_archived = client.get(
        "/api/v1/projects",
        params={"keyword": prefix, "status": "archived"},
    )
    assert [item["id"] for item in only_archived.json()["items"]] == [archived["id"]]


def test_keyword_matches_slug_and_title(client: TestClient) -> None:
    slug = _slug("coast")
    created = _create(client, slug, "晨雾码头")
    _create(client, _slug("other"), "无关标题")
    by_title = client.get("/api/v1/projects", params={"keyword": "码头"})
    by_slug = client.get("/api/v1/projects", params={"keyword": slug})
    assert created["id"] in {item["id"] for item in by_title.json()["items"]}
    assert [item["id"] for item in by_slug.json()["items"]] == [created["id"]]


def test_get_update_and_archive_project(client: TestClient, db_session: Session) -> None:
    created = _create(client, _slug(), "原标题")
    detail = client.get(f"/api/v1/projects/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["title"] == "原标题"
    updated = client.patch(
        f"/api/v1/projects/{created['id']}",
        json={"title": "新标题", "summary": "补充说明"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "新标题"
    assert updated.json()["summary"] == "补充说明"
    assert updated.json()["id"] == created["id"]
    assert updated.json()["workspace_id"] == created["workspace_id"]
    task = VideoTask(
        workspace_id=created["workspace_id"],
        project_id=created["id"],
        title="保留的任务",
        status="draft",
        status_changed_at=datetime.now(UTC),
    )
    db_session.add(task)
    db_session.commit()
    archived = client.post(f"/api/v1/projects/{created['id']}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"
    remaining = db_session.scalar(select(func.count()).select_from(VideoTask))
    assert remaining == 1


def test_repeat_project_archive_keeps_updated_at(client: TestClient, db_session: Session) -> None:
    created = _create(client, _slug(), "重复归档")
    first = client.post(f"/api/v1/projects/{created['id']}/archive")
    assert first.status_code == 200
    assert first.json()["status"] == "archived"
    project = db_session.get(Project, created["id"])
    assert project is not None
    db_session.refresh(project)
    updated_at = project.updated_at
    repeated = client.post(f"/api/v1/projects/{created['id']}/archive")
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "archived"
    assert repeated.json()["title"] == "重复归档"
    db_session.refresh(project)
    assert project.status == "archived"
    assert project.updated_at == updated_at


def test_patch_null_slug_returns_422(client: TestClient) -> None:
    created = _create(client, _slug(), "原标题")
    response = client.patch(f"/api/v1/projects/{created['id']}", json={"slug": None})
    assert response.status_code == 422
    detail = client.get(f"/api/v1/projects/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["slug"] == created["slug"]
    assert detail.json()["title"] == "原标题"


def test_patch_null_title_returns_422(client: TestClient) -> None:
    created = _create(client, _slug(), "原标题")
    response = client.patch(f"/api/v1/projects/{created['id']}", json={"title": None})
    assert response.status_code == 422
    detail = client.get(f"/api/v1/projects/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["slug"] == created["slug"]
    assert detail.json()["title"] == "原标题"


def test_patch_null_summary_clears_summary(client: TestClient) -> None:
    created_response = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": "有摘要", "summary": "原来的摘要"},
    )
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    cleared = client.patch(f"/api/v1/projects/{created['id']}", json={"summary": None})
    assert cleared.status_code == 200
    assert cleared.json()["summary"] is None
    assert cleared.json()["slug"] == created["slug"]
    assert cleared.json()["title"] == "有摘要"
    detail = client.get(f"/api/v1/projects/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["summary"] is None


def _project_state(project: Project) -> dict[str, object]:
    return {
        "id": project.id,
        "workspace_id": project.workspace_id,
        "slug": project.slug,
        "title": project.title,
        "summary": project.summary,
        "status": project.status,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
    }


def test_other_workspace_project_cannot_be_updated_or_archived(
    client: TestClient,
    db_session: Session,
) -> None:
    other = Workspace(slug=_slug("ws"), name="其他工作室", status="active")
    db_session.add(other)
    db_session.flush()
    hidden = Project(
        workspace_id=other.id,
        slug=_slug("hid"),
        title="其他工作区项目",
        summary="保持不变",
        status="active",
    )
    db_session.add(hidden)
    db_session.commit()
    original = _project_state(hidden)

    updated = client.patch(
        f"/api/v1/projects/{hidden.id}",
        json={"slug": _slug("new"), "title": "被改掉", "summary": "被改掉"},
    )
    assert updated.status_code == 404
    assert updated.json()["detail"]["code"] == "project_not_found"
    db_session.refresh(hidden)
    assert _project_state(hidden) == original

    archived = client.post(f"/api/v1/projects/{hidden.id}/archive")
    assert archived.status_code == 404
    assert archived.json()["detail"]["code"] == "project_not_found"
    db_session.refresh(hidden)
    assert _project_state(hidden) == original


def test_missing_project_returns_404(client: TestClient) -> None:
    missing = uuid4()
    assert client.get(f"/api/v1/projects/{missing}").status_code == 404
    assert client.patch(
        f"/api/v1/projects/{missing}",
        json={"title": "不存在"},
    ).status_code == 404
    assert client.post(f"/api/v1/projects/{missing}/archive").status_code == 404


def test_other_workspace_project_is_invisible(client: TestClient, db_session: Session) -> None:
    other = Workspace(slug=_slug("ws"), name="其他工作室", status="active")
    db_session.add(other)
    db_session.flush()
    hidden = Project(
        workspace_id=other.id,
        slug=_slug("hid"),
        title="其他工作区项目",
        status="draft",
    )
    db_session.add(hidden)
    db_session.commit()
    assert client.get(f"/api/v1/projects/{hidden.id}").status_code == 404
    listed = client.get("/api/v1/projects", params={"keyword": hidden.slug})
    assert listed.json()["total"] == 0
    rejected = client.get("/api/v1/projects", params={"workspace_id": str(other.id)})
    assert rejected.status_code == 422
    body_rejected = client.post(
        "/api/v1/projects",
        json={"slug": _slug(), "title": "越权", "workspace_id": str(other.id)},
    )
    assert body_rejected.status_code == 422


def test_database_error_rolls_back(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_flush = Session.flush

    def fail_flush(self: Session, *args, **kwargs):
        real_flush(self, *args, **kwargs)
        raise OperationalError("INSERT", {}, Exception("forced database failure"))

    monkeypatch.setattr(Session, "flush", fail_flush)
    with pytest.raises(OperationalError):
        client.post(
            "/api/v1/projects",
            json={"slug": _slug(), "title": "失败的项目"},
        )
    monkeypatch.undo()
    with db_session.no_autoflush:
        stored = db_session.connection().execute(
            text("SELECT count(*) FROM projects WHERE title = '失败的项目'")
        ).scalar_one()
    assert stored == 0
