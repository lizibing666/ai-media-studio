"""Upgrade and downgrade checks for the lease migration on a temporary database."""

from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

PREVIOUS = "9c4e7b2a1d60"
REVISION = "b7e4c1a90d25"


def _api_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _config(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: type("S", (), {"database_url": database_url})(),
    )
    config = Config(str(_api_root() / "alembic.ini"))
    config.set_main_option("script_location", str(_api_root() / "alembic"))
    config.set_main_option("path_separator", "os")
    return config


def _temporary_url(database_name: str) -> str:
    official = get_settings().database_url
    prefix, _, rest = official.partition("://")
    host = rest.split("/", 1)[0]
    return f"{prefix}://{host}/{database_name}"


@pytest.fixture
def lease_database(monkeypatch: pytest.MonkeyPatch):
    official = get_settings().database_url
    name = f"lease_{uuid4().hex[:16]}"
    admin = create_engine(official, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    url = _temporary_url(name)
    engine = create_engine(url, poolclass=NullPool)
    try:
        yield url, engine, monkeypatch
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_lease_migration_upgrade_downgrade_and_active_guard(lease_database) -> None:
    url, engine, monkeypatch = lease_database
    config = _config(url, monkeypatch)
    command.upgrade(config, PREVIOUS)
    command.upgrade(config, REVISION)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        columns = {
            row[0]
            for row in connection.execute(
                text(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_name = 'workflow_step_runs'
                    """
                )
            )
        }
        assert {"lease_required", "lease_generation", "deadline_at"} <= columns
        assert connection.scalar(
            text("SELECT to_regclass('workflow_step_run_lease_events')")
        ) == "workflow_step_run_lease_events"
    command.downgrade(config, PREVIOUS)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        assert connection.scalar(
            text("SELECT to_regclass('workflow_step_run_lease_events')")
        ) is None
    command.upgrade(config, REVISION)
    with engine.begin() as connection:
        workspace_id = connection.scalar(
            text(
                """
                INSERT INTO workspaces (slug, name, status)
                VALUES ('local', '个人工作室', 'active')
                RETURNING id
                """
            )
        )
        project_id = connection.scalar(
            text(
                """
                INSERT INTO projects (workspace_id, slug, title, status)
                VALUES (:workspace_id, 'lease-project', '租约', 'active')
                RETURNING id
                """
            ),
            {"workspace_id": workspace_id},
        )
        idea_id = connection.scalar(
            text(
                """
                INSERT INTO content_ideas (workspace_id, project_id, title, status)
                VALUES (:workspace_id, :project_id, '选题', 'draft')
                RETURNING id
                """
            ),
            {"workspace_id": workspace_id, "project_id": project_id},
        )
        definition_id = connection.scalar(
            text(
                """
                INSERT INTO workflow_definitions (workspace_id, slug, version, title, status)
                VALUES (:workspace_id, 'lease-flow', 1, '模板', 'published')
                RETURNING id
                """
            ),
            {"workspace_id": workspace_id},
        )
        connection.execute(
            text(
                """
                INSERT INTO workflow_steps (
                    workspace_id, workflow_definition_id, position, step_key, title, role, executor_kind
                )
                VALUES (:workspace_id, :definition_id, 1, 'agent-step', '步骤', 'writer', 'agent')
                """
            ),
            {"workspace_id": workspace_id, "definition_id": definition_id},
        )
        step_id = connection.scalar(
            text("SELECT id FROM workflow_steps WHERE workflow_definition_id = :definition_id"),
            {"definition_id": definition_id},
        )
        instance_id = connection.scalar(
            text(
                """
                INSERT INTO workflow_instances (
                    workspace_id, project_id, content_idea_id, workflow_definition_id, status
                )
                VALUES (:workspace_id, :project_id, :idea_id, :definition_id, 'draft')
                RETURNING id
                """
            ),
            {
                "workspace_id": workspace_id,
                "project_id": project_id,
                "idea_id": idea_id,
                "definition_id": definition_id,
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO workflow_step_runs (
                    workspace_id, workflow_instance_id, workflow_definition_id, workflow_step_id,
                    attempt_number, idempotency_key, status, trigger, lease_required
                )
                VALUES (
                    :workspace_id, :instance_id, :definition_id, :step_id,
                    1, 'lease-pending', 'pending', 'manual', true
                )
                """
            ),
            {
                "workspace_id": workspace_id,
                "instance_id": instance_id,
                "definition_id": definition_id,
                "step_id": step_id,
            },
        )
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        command.downgrade(config, PREVIOUS)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert connection.scalar(
            text(
                """
                SELECT COUNT(*)
                FROM information_schema.columns
                WHERE table_name = 'workflow_step_runs' AND column_name = 'lease_required'
                """
            )
        ) == 1


def _seed_run(connection, *, status: str, lease_required: bool, generation: int, started: bool):
    workspace_id = connection.scalar(
        text(
            """
            INSERT INTO workspaces (slug, name, status)
            VALUES ('local', '个人工作室', 'active')
            RETURNING id
            """
        )
    )
    project_id = connection.scalar(
        text(
            """
            INSERT INTO projects (workspace_id, slug, title, status)
            VALUES (:workspace_id, 'lease-project', '租约', 'active')
            RETURNING id
            """
        ),
        {"workspace_id": workspace_id},
    )
    idea_id = connection.scalar(
        text(
            """
            INSERT INTO content_ideas (workspace_id, project_id, title, status)
            VALUES (:workspace_id, :project_id, '选题', 'draft')
            RETURNING id
            """
        ),
        {"workspace_id": workspace_id, "project_id": project_id},
    )
    definition_id = connection.scalar(
        text(
            """
            INSERT INTO workflow_definitions (workspace_id, slug, version, title, status)
            VALUES (:workspace_id, 'lease-flow', 1, '模板', 'published')
            RETURNING id
            """
        ),
        {"workspace_id": workspace_id},
    )
    connection.execute(
        text(
            """
            INSERT INTO workflow_steps (
                workspace_id, workflow_definition_id, position, step_key, title, role, executor_kind
            )
            VALUES (:workspace_id, :definition_id, 1, 'agent-step', '步骤', 'writer', 'agent')
            """
        ),
        {"workspace_id": workspace_id, "definition_id": definition_id},
    )
    step_id = connection.scalar(
        text("SELECT id FROM workflow_steps WHERE workflow_definition_id = :definition_id"),
        {"definition_id": definition_id},
    )
    instance_id = connection.scalar(
        text(
            """
            INSERT INTO workflow_instances (
                workspace_id, project_id, content_idea_id, workflow_definition_id, status, started_at
            )
            VALUES (
                :workspace_id, :project_id, :idea_id, :definition_id,
                CASE WHEN :started THEN 'running' ELSE 'draft' END,
                CASE WHEN :started THEN clock_timestamp() ELSE NULL END
            )
            RETURNING id
            """
        ),
        {
            "workspace_id": workspace_id,
            "project_id": project_id,
            "idea_id": idea_id,
            "definition_id": definition_id,
            "started": started or status != "pending",
        },
    )
    connection.execute(
        text(
            """
            INSERT INTO workflow_step_runs (
                workspace_id, workflow_instance_id, workflow_definition_id, workflow_step_id,
                attempt_number, idempotency_key, status, trigger, started_at, finished_at,
                duration_ms, lease_required, lease_generation, lease_token_hash,
                lease_expires_at, heartbeat_at, deadline_at
            )
            VALUES (
                :workspace_id, :instance_id, :definition_id, :step_id,
                1, 'lease-row', :status, 'manual',
                CASE WHEN :started THEN clock_timestamp() ELSE NULL END,
                CASE WHEN :status IN ('succeeded', 'failed', 'cancelled') THEN clock_timestamp() ELSE NULL END,
                CASE
                    WHEN :status IN ('succeeded', 'failed') THEN 1
                    WHEN :status = 'cancelled' AND :started THEN 1
                    ELSE NULL
                END,
                :lease_required, :generation,
                CASE WHEN :status = 'running' AND :lease_required THEN repeat('a', 64) ELSE NULL END,
                CASE WHEN :status = 'running' AND :lease_required THEN clock_timestamp() + interval '2 minutes' ELSE NULL END,
                CASE WHEN :status = 'running' AND :lease_required THEN clock_timestamp() ELSE NULL END,
                CASE WHEN :status = 'running' AND :lease_required THEN clock_timestamp() + interval '1 hour' ELSE NULL END
            )
            """
        ),
        {
            "workspace_id": workspace_id,
            "instance_id": instance_id,
            "definition_id": definition_id,
            "step_id": step_id,
            "status": status,
            "started": started,
            "lease_required": lease_required,
            "generation": generation,
        },
    )
    return workspace_id


def test_lease_checks_and_terminal_downgrade(lease_database) -> None:
    url, engine, monkeypatch = lease_database
    config = _config(url, monkeypatch)
    command.upgrade(config, REVISION)
    with engine.begin() as connection:
        _seed_run(
            connection,
            status="cancelled",
            lease_required=True,
            generation=1,
            started=True,
        )
    command.downgrade(config, PREVIOUS)
    command.upgrade(config, REVISION)
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE workspaces CASCADE"))
    with engine.connect() as connection:
        transaction = connection.begin()
        with pytest.raises(IntegrityError):
            _seed_run(
                connection,
                status="running",
                lease_required=False,
                generation=1,
                started=True,
            )
        transaction.rollback()
    with engine.begin() as connection:
        workspace_id = _seed_run(
            connection,
            status="cancelled",
            lease_required=True,
            generation=1,
            started=True,
        )
        run_id = connection.scalar(text("SELECT id FROM workflow_step_runs LIMIT 1"))
    with engine.connect() as connection:
        transaction = connection.begin()
        with pytest.raises(IntegrityError):
            connection.execute(
                text(
                    """
                    INSERT INTO workflow_step_run_lease_events (
                        workspace_id, workflow_step_run_id, lease_generation, event, actor
                    )
                    VALUES (:workspace_id, :run_id, 0, 'issued', 'agent')
                    """
                ),
                {"workspace_id": workspace_id, "run_id": run_id},
            )
        transaction.rollback()
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE workspaces CASCADE"))
        _seed_run(
            connection,
            status="running",
            lease_required=True,
            generation=1,
            started=True,
        )
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        command.downgrade(config, PREVIOUS)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
