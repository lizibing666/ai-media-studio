"""Opt-in PostgreSQL for 6D-3B workflow tests.

The fixture starts a private PostgreSQL 16.16 container. It has no data volume,
uses a high port, and creates only a temporary ``wf6d3b_`` database. Tests that
do not request ``workflow_pg`` do not start it. This module never calls Alembic
and never opens the studio database URL.
"""

from __future__ import annotations

import re
import socket
import subprocess
import time
from collections.abc import Iterator
from secrets import token_hex
from types import SimpleNamespace
from urllib.parse import urlparse
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import Workspace

_IMAGE = "postgres:16.16-alpine3.25"
_DB_NAME = re.compile(r"wf6d3b_[0-9a-f]{16}")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    if port == 5432 or port < 1024:
        raise RuntimeError("refusing a privileged or studio database port")
    return port


def _docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        check=False,
        capture_output=True,
        text=True,
    )


def _wait_ready(engine, deadline: float) -> str:
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with engine.connect() as connection:
                version = connection.execute(text("select version()")).scalar_one()
            if "PostgreSQL 16.16" not in version:
                raise RuntimeError(version)
            return version
        except Exception as exc:
            last = exc
            time.sleep(0.25)
    raise RuntimeError(f"throwaway postgres did not become ready: {last}")


def _assert_isolated(url: str, database: str) -> None:
    parsed = urlparse(url.replace("postgresql+psycopg", "postgresql", 1))
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("throwaway postgres must listen on localhost")
    if parsed.port == 5432 or parsed.port is None or parsed.port < 1024:
        raise RuntimeError("throwaway postgres must use a high port")
    if parsed.path.lstrip("/") != database or _DB_NAME.fullmatch(database) is None:
        raise RuntimeError("throwaway database name is not an isolated wf6d3b_ name")
    studio = get_settings().database_url
    if studio and url == studio:
        raise RuntimeError("throwaway database URL matches the studio database")


@pytest.fixture(scope="session")
def workflow_pg():
    port = _free_port()
    database = f"wf6d3b_{token_hex(8)}"
    name = f"wf6d3b-b21-{port}"
    url = f"postgresql+psycopg://wf_b21@127.0.0.1:{port}/{database}"
    _assert_isolated(url, database)
    started = _docker(
        "run",
        "--rm",
        "-d",
        "--name",
        name,
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "-e",
        "POSTGRES_USER=wf_b21",
        "-e",
        f"POSTGRES_DB={database}",
        "-p",
        f"127.0.0.1:{port}:5432",
        _IMAGE,
    )
    if started.returncode != 0:
        raise RuntimeError(started.stderr.strip() or started.stdout.strip())
    engine = create_engine(url, poolclass=NullPool)
    try:
        version = _wait_ready(engine, time.monotonic() + 40)
        with engine.connect() as connection:
            current = connection.execute(text("select current_database()")).scalar_one()
        if current != database:
            raise RuntimeError(current)
        Base.metadata.create_all(engine)
        session = Session(engine)
        try:
            session.add(Workspace(slug="local", name="个人工作室", status="active"))
            session.commit()
            workspace_id = session.scalar(select(Workspace.id).where(Workspace.slug == "local"))
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
        if not isinstance(workspace_id, UUID):
            raise RuntimeError("local workspace was not created")
        yield SimpleNamespace(
            engine=engine,
            url=url,
            version=version,
            database=database,
            container=name,
            workspace_id=workspace_id,
        )
    finally:
        engine.dispose()
        _docker("rm", "-f", name)


@pytest.fixture
def workflow_client(workflow_pg) -> Iterator[TestClient]:
    engine = workflow_pg.engine

    def override_db() -> Iterator[Session]:
        session = Session(engine)
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
