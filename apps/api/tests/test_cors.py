"""Local Vite origins must be allowed by the existing CORS whitelist."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app

ALLOWED_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:5174",
    "http://localhost:5174",
]

client = TestClient(app)


def test_default_cors_origins_keep_5173_and_allow_5174(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ALLOWED_ORIGINS
    assert "*" not in settings.cors_origins


@pytest.mark.parametrize("origin", ALLOWED_ORIGINS)
def test_health_allows_local_dev_origins(origin: str) -> None:
    response = client.get("/api/v1/health", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == origin


@pytest.mark.parametrize("origin", ALLOWED_ORIGINS)
def test_preflight_allows_local_dev_origins(origin: str) -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code in {200, 204}
    assert response.headers.get("access-control-allow-origin") == origin


def test_unlisted_origin_is_not_allowed() -> None:
    origin = "http://127.0.0.1:5999"
    response = client.get("/api/v1/health", headers={"Origin": origin})
    assert response.status_code == 200
    allow_origin = response.headers.get("access-control-allow-origin")
    assert allow_origin != origin
    assert allow_origin != "*"
