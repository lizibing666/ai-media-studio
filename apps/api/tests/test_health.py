import sys

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_runtime_is_python_312() -> None:
    assert sys.version_info[:2] == (3, 12)
    assert not sys.executable.startswith("/usr/bin/python")


def test_health() -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "ai-media-studio-api",
    }


def test_video_task_routes_are_absent() -> None:
    response = client.get("/api/v1/video-tasks")
    assert response.status_code == 404
