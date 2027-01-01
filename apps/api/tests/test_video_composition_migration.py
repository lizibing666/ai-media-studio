"""Video composition migration. Uses a throwaway database only."""

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

PREVIOUS_REVISION = "b9d2e4a71c08"
REVISION = "g4b91d2c7a10"
MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "g4b91d2c7a10_add_video_composition.py"
)


def _api_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _temporary_database_url(official_url: str, database_name: str) -> str:
    prefix, separator, database = official_url.rpartition("/")
    if separator != "/" or database.split("?", 1)[0] in {"", database_name}:
        raise RuntimeError("Refusing to build a temporary migration database URL.")
    query = ""
    if "?" in database:
        _, query = database.split("?", 1)
        query = f"?{query}"
    return f"{prefix}/{database_name}{query}"


def _alembic(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: SimpleNamespace(database_url=database_url),
    )
    config = Config(str(_api_root() / "alembic.ini"))
    config.set_main_option("script_location", str(_api_root() / "alembic"))
    config.set_main_option("path_separator", "os")
    return config


def test_composition_migration_is_reversible(monkeypatch: pytest.MonkeyPatch) -> None:
    source = MIGRATION.read_text(encoding="utf-8")
    assert f'revision: str = "{REVISION}"' in source
    assert f'down_revision: Union[str, Sequence[str], None] = "{PREVIOUS_REVISION}"' in source

    official_url = get_settings().database_url
    database_name = f"wf_{uuid4().hex[:16]}"
    temporary_url = _temporary_database_url(official_url, database_name)
    admin = create_engine(official_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    engine = create_engine(temporary_url, poolclass=NullPool)
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        config = _alembic(temporary_url, monkeypatch)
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
                        WHERE table_name = 'video_production_jobs'
                        """
                    )
                )
            }
            assert {
                "composed_asset_id",
                "composition_error",
                "composed_duration_ms",
                "composed_at",
            } <= columns
            status_check = connection.scalar(
                text(
                    """
                    SELECT pg_get_constraintdef(oid)
                    FROM pg_constraint
                    WHERE conname = 'ck_video_production_jobs_status'
                    """
                )
            )
            assert "composing" in status_check
            assert "done" in status_check
            mime_check = connection.scalar(
                text(
                    """
                    SELECT pg_get_constraintdef(oid)
                    FROM pg_constraint
                    WHERE conname = 'ck_assets_mime_type'
                    """
                )
            )
            assert "video/mp4" in mime_check
        command.downgrade(config, PREVIOUS_REVISION)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS_REVISION
            columns = {
                row[0]
                for row in connection.execute(
                    text(
                        """
                        SELECT column_name
                        FROM information_schema.columns
                        WHERE table_name = 'video_production_jobs'
                        """
                    )
                )
            }
            assert "composed_asset_id" not in columns
        command.upgrade(config, REVISION)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(
                text(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = :database_name AND pid <> pg_backend_pid()
                    """
                ),
                {"database_name": database_name},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}" WITH (FORCE)'))
        admin.dispose()
