"""Invalid UTF-8 request bodies must stop the request with HTTP 400 (OI-51)."""

import os
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.api.v1 import (
    artifact_versions,
    assets,
    content_ideas,
    executions,
    image_generations,
    projects,
    prompt_files,
    shots,
    tasks,
    video_productions,
    workflow_definitions,
    workflow_instances,
    workflow_step_runs,
)
from app.bootstrap import local_workspace
from app.core.config import get_settings
from app.db.session import get_db
from app.main import create_app
from tests.workflow_factory import add_idea, add_project

INVALID_UTF8 = b'{"title":"\xff\xfe"}'
INVALID_JSON = b"{not json"
JSON_HEADERS = {"content-type": "application/json"}
ENCODING_ERROR = {
    "code": "invalid_body_encoding",
    "message": "Request body is not valid UTF-8.",
}
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
MODULES = (
    artifact_versions,
    assets,
    content_ideas,
    executions,
    image_generations,
    projects,
    prompt_files,
    shots,
    tasks,
    video_productions,
    workflow_definitions,
    workflow_instances,
    workflow_step_runs,
)


def _targets() -> list[tuple[str, str]]:
    targets = []
    for module in MODULES:
        for route in module.router.routes:
            if not isinstance(route, APIRoute):
                continue
            path = f"{get_settings().api_prefix}{route.path}"
            if route.path.endswith("/assets/upload"):
                continue
            for method in route.methods:
                if method in WRITE_METHODS or route.path.startswith("/prompt-files"):
                    targets.append((method, path))
    return sorted(set(targets))


def _concrete(path: str) -> str:
    def fill(match: re.Match[str]) -> str:
        if match.group(1).startswith("prompt_key"):
            return "prompts/writer.md"
        return str(uuid4())

    return re.sub(r"\{([^}]+)\}", fill, path)


TARGETS = _targets()


def _assert_encoding_rejected(response) -> None:
    # Routes with a Pydantic body are stopped by FastAPI's own body parser
    # ("There was an error parsing the body"); routes that read the body by hand
    # return the explicit invalid_body_encoding error. Either way nothing runs.
    assert response.status_code == 400, response.text
    detail = response.json()["detail"]
    assert detail == ENCODING_ERROR or detail == "There was an error parsing the body", response.text


def _project(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/projects",
        json={"slug": f"utf8-{uuid4().hex[:12]}", "title": "编码项目", "status": "active"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _asset(client: TestClient, project: dict, name: str = "cover.png") -> dict:
    response = client.post(
        f"/api/v1/projects/{project['id']}/assets",
        json={
            "kind": "cover",
            "logical_name": f"poster-{name}",
            "storage_path": f"assets/{project['workspace_id']}/{project['id']}/{name}",
            "byte_size": 12,
            "format": "png",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_every_router_is_covered() -> None:
    prefixes = {
        "/api/v1/artifact-versions",
        "/api/v1/assets",
        "/api/v1/content-ideas",
        "/api/v1/executions",
        "/api/v1/image-generations",
        "/api/v1/projects",
        "/api/v1/prompt-files",
        "/api/v1/shot-breakdowns",
        "/api/v1/shots",
        "/api/v1/tasks",
        "/api/v1/video-productions",
        "/api/v1/workflow-definitions",
        "/api/v1/workflow-instances",
        "/api/v1/workflow-step-runs",
    }
    covered = {prefix for prefix in prefixes if any(path.startswith(prefix) for _m, path in TARGETS)}
    assert covered == prefixes
    assert len(TARGETS) == 51
    assert ("POST", "/api/v1/content-ideas/{idea_id}/scripts/generate") in TARGETS
    assert ("POST", "/api/v1/assets/{asset_id}/submit-review") in TARGETS
    assert ("POST", "/api/v1/artifact-versions/{artifact_id}/shot-breakdown") in TARGETS
    assert ("POST", "/api/v1/video-productions/{job_id}/compose") in TARGETS
    assert ("POST", "/api/v1/projects/{project_id}/assets/upload") not in TARGETS
    assert any(path.endswith("/heartbeat") for _method, path in TARGETS)


@pytest.mark.parametrize(("method", "path"), TARGETS, ids=[f"{m} {p}" for m, p in TARGETS])
def test_every_route_rejects_invalid_utf8_before_lookup(
    workflow_client: TestClient,
    method: str,
    path: str,
) -> None:
    # The target does not exist. A 404 here would mean business logic ran.
    response = workflow_client.request(
        method,
        _concrete(path),
        content=INVALID_UTF8,
        headers=JSON_HEADERS,
    )
    _assert_encoding_rejected(response)


def test_existing_asset_archive_rejects_invalid_utf8_and_keeps_state(
    workflow_client: TestClient,
) -> None:
    project = _project(workflow_client)
    asset = _asset(workflow_client, project)
    url = f"/api/v1/assets/{asset['id']}"

    _assert_encoding_rejected(
        workflow_client.post(f"{url}/archive", content=INVALID_UTF8, headers=JSON_HEADERS)
    )
    after = workflow_client.get(url).json()
    assert after["status"] == "active"
    assert after["updated_at"] == asset["updated_at"]

    archived = workflow_client.post(f"{url}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"


def test_existing_asset_unlink_rejects_invalid_utf8_and_keeps_link(
    workflow_client: TestClient,
) -> None:
    project = _project(workflow_client)
    task = workflow_client.post(f"/api/v1/projects/{project['id']}/tasks", json={"title": "编码任务"})
    assert task.status_code == 201, task.text
    asset = _asset(workflow_client, project, "linked.png")
    url = f"/api/v1/assets/{asset['id']}"
    linked = workflow_client.post(f"{url}/task", json={"video_task_id": task.json()["id"]})
    assert linked.status_code == 200, linked.text
    assert linked.json()["video_task_id"] == task.json()["id"]

    _assert_encoding_rejected(
        workflow_client.request("DELETE", f"{url}/task", content=INVALID_UTF8, headers=JSON_HEADERS)
    )
    assert workflow_client.get(url).json()["video_task_id"] == task.json()["id"]

    unlinked = workflow_client.delete(f"{url}/task")
    assert unlinked.status_code == 200
    assert unlinked.json()["video_task_id"] is None


def test_existing_idea_archive_rejects_invalid_utf8_and_keeps_state(
    workflow_client: TestClient,
    workflow_pg,
) -> None:
    project = add_project(workflow_pg.engine, workflow_pg.workspace_id, title="编码选题项目")
    idea = add_idea(workflow_pg.engine, workflow_pg.workspace_id, project.id, title="编码选题")
    url = f"/api/v1/content-ideas/{idea.id}"
    before = workflow_client.get(url).json()
    assert before["status"] != "archived"

    _assert_encoding_rejected(
        workflow_client.post(f"{url}/archive", content=INVALID_UTF8, headers=JSON_HEADERS)
    )
    after = workflow_client.get(url).json()
    assert after["status"] == before["status"]
    assert after["updated_at"] == before["updated_at"]

    archived = workflow_client.post(f"{url}/archive")
    assert archived.status_code == 200
    assert archived.json()["status"] == "archived"


def test_existing_task_and_definition_commands_reject_invalid_utf8(
    workflow_client: TestClient,
) -> None:
    project = _project(workflow_client)
    task = workflow_client.post(f"/api/v1/projects/{project['id']}/tasks", json={"title": "归档任务"})
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    task_rejected = workflow_client.post(
        f"/api/v1/tasks/{task_id}/archive", content=INVALID_UTF8, headers=JSON_HEADERS
    )
    _assert_encoding_rejected(task_rejected)
    assert task_rejected.json()["detail"] == ENCODING_ERROR
    _assert_encoding_rejected(
        workflow_client.post(f"/api/v1/tasks/{task_id}/archive", content=INVALID_UTF8, headers=JSON_HEADERS)
    )
    assert workflow_client.get(f"/api/v1/tasks/{task_id}").json()["status"] == task.json()["status"]

    definition = workflow_client.post(
        "/api/v1/workflow-definitions",
        json={"slug": f"utf8-{uuid4().hex[:12]}", "title": "编码模板"},
    )
    assert definition.status_code == 201, definition.text
    definition_id = definition.json()["id"]
    for action in ("publish", "archive"):
        _assert_encoding_rejected(
            workflow_client.post(
                f"/api/v1/workflow-definitions/{definition_id}/{action}",
                content=INVALID_UTF8,
                headers=JSON_HEADERS,
            )
        )
    current = workflow_client.get(f"/api/v1/workflow-definitions/{definition_id}").json()
    assert current["status"] == definition.json()["status"]


def test_body_routes_keep_workspace_check_and_valid_json(
    workflow_client: TestClient,
) -> None:
    project = _project(workflow_client)
    workspace_id = str(uuid4())
    rejected = workflow_client.patch(
        f"/api/v1/projects/{project['id']}",
        json={"title": "不该写入", "workspace_id": workspace_id},
    )
    assert rejected.status_code == 422
    updated = workflow_client.patch(f"/api/v1/projects/{project['id']}", json={"title": "合法改名"})
    assert updated.status_code == 200
    assert updated.json()["title"] == "合法改名"

    asset = _asset(workflow_client, project, "body.png")
    bad_workspace = workflow_client.post(
        f"/api/v1/assets/{asset['id']}/archive",
        json={"workspace_id": workspace_id},
    )
    assert bad_workspace.status_code == 422
    assert bad_workspace.json()["detail"]["code"] == "workspace_id_not_allowed"
    assert workflow_client.get(f"/api/v1/assets/{asset['id']}").json()["status"] == "active"


def test_malformed_json_behaviour_is_unchanged(workflow_client: TestClient) -> None:
    project = _project(workflow_client)
    asset = _asset(workflow_client, project, "json.png")
    # Routes without a body model ignored malformed JSON before; OI-51 only covers encoding.
    archived = workflow_client.post(
        f"/api/v1/assets/{asset['id']}/archive",
        content=INVALID_JSON,
        headers=JSON_HEADERS,
    )
    assert archived.status_code == 200
    # Routes with a body model still get FastAPI's validation error.
    invalid = workflow_client.patch(
        f"/api/v1/projects/{project['id']}",
        content=INVALID_JSON,
        headers=JSON_HEADERS,
    )
    assert invalid.status_code == 422


@pytest.fixture
def prompt_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = Path(os.path.realpath(tmp_path)) / "prompts"
    root.mkdir()
    (root / "writer.md").write_text("你好\n", encoding="utf-8")
    monkeypatch.setenv("PROMPT_ROOT", str(root))
    monkeypatch.setattr(
        local_workspace,
        "find_local_workspace",
        lambda session: SimpleNamespace(slug="local"),
    )
    application = create_app()

    def override_db():
        yield None

    application.dependency_overrides[get_db] = override_db
    with TestClient(application) as client:
        yield client


def test_existing_prompt_rejects_invalid_utf8_and_still_reads(prompt_client: TestClient) -> None:
    url = "/api/v1/prompt-files/prompts/writer.md"
    normal = prompt_client.get(url)
    assert normal.status_code == 200
    assert normal.json()["content"] == "你好\n"

    _assert_encoding_rejected(
        prompt_client.request("GET", url, content=INVALID_UTF8, headers=JSON_HEADERS)
    )
    _assert_encoding_rejected(
        prompt_client.request("GET", url, content=b"\xff", headers=JSON_HEADERS)
    )

    forbidden = prompt_client.request(
        "GET", url, content=b'{"prompt_root": "/"}', headers=JSON_HEADERS
    )
    assert forbidden.status_code == 422
    assert forbidden.json()["detail"]["code"] == "prompt_root_not_allowed"
    malformed = prompt_client.request("GET", url, content=INVALID_JSON, headers=JSON_HEADERS)
    assert malformed.status_code == 200
    assert prompt_client.get(url).status_code == 200
