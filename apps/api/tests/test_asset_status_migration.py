"""Asset status column. The live checks use the upgraded database.

The backfill test uses a throwaway database and never downgrades the studio database.
"""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.session import create_db_engine
from app.models import Asset, Project, Workspace

REVISION = "e6b14c9f2a73"
MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "e6b14c9f2a73_add_asset_status.py"
)
ASSET_CONSTRAINTS = {
    "assets_pkey",
    "ck_assets_byte_size",
    "ck_assets_duration_ms",
    "ck_assets_execution_requires_task",
    "ck_assets_kind",
    "ck_assets_origin",
    "ck_assets_status",
    "ck_assets_storage_path",
    "ck_assets_version",
    "ck_assets_shot_key",
    "ck_assets_mime_type",
    "fk_assets_execution_task_workspace",
    "fk_assets_idea_project_workspace",
    "fk_assets_project_workspace",
    "fk_assets_video_task_project_workspace",
    "uq_assets_workspace_storage_path",
    "uq_assets_id_project_workspace",
}
ASSET_INDEXES = {
    "assets_pkey",
    "ix_assets_workspace_project_created_at",
    "ix_assets_workspace_project_idea",
    "uq_assets_project_logical_version",
    "uq_assets_task_logical_version",
    "uq_assets_workspace_storage_path",
    "uq_assets_id_project_workspace",
}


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


def _upgrade_source() -> str:
    source = MIGRATION.read_text(encoding="utf-8")
    return source.split("def upgrade()", 1)[1].split("def downgrade()", 1)[0]


def test_migration_adds_only_asset_status() -> None:
    source = MIGRATION.read_text(encoding="utf-8")
    upgrade = _upgrade_source()
    assert 'revision: str = "e6b14c9f2a73"' in source
    assert 'down_revision: Union[str, Sequence[str], None] = "a2b4954af564"' in source
    assert upgrade.count("add_column") == 1
    assert '"status"' in upgrade
    assert "ck_assets_status" in upgrade
    assert "status IN ('active', 'archived')" in upgrade
    assert "'active'" in upgrade
    for forbidden in ("create_table", "drop_table", "create_index", "drop_index", "drop_column"):
        assert forbidden not in upgrade


def test_alembic_version_is_asset_status_head(db_session: Session) -> None:
    assert db_session.scalar(text("SELECT version_num FROM alembic_version")) in {
        REVISION,
        "9c4e7b2a1d60",
        "b7e4c1a90d25",
        "c8f2a91d4e70",
        "d4a91c70e2b8",
        "e7c2b19a4f31",
        "f3a81c6d2e90",
        "b9d2e4a71c08",
        "g4b91d2c7a10",
    }


def test_database_status_column_matches_model(db_session: Session) -> None:
    column = db_session.execute(
        text(
            """
            SELECT data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'assets'
              AND column_name = 'status'
            """
        )
    ).one()
    assert column.data_type == "text"
    assert column.is_nullable == "NO"
    assert column.column_default == "'active'::text"
    names = set(
        db_session.scalars(
            text(
                """
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = 'public.assets'::regclass
                """
            )
        )
    )
    assert names == ASSET_CONSTRAINTS
    indexes = set(
        db_session.scalars(
            text(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public' AND tablename = 'assets'
                """
            )
        )
    )
    assert indexes == ASSET_INDEXES
    definition = db_session.scalar(
        text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'ck_assets_status'")
    )
    assert definition is not None
    assert "active" in definition
    assert "archived" in definition


def test_new_asset_defaults_to_active(db_session: Session) -> None:
    workspace = db_session.scalar(select(Workspace).where(Workspace.slug == "local"))
    assert workspace is not None
    project = Project(
        workspace_id=workspace.id,
        slug=f"asset-{uuid4().hex[:10]}",
        title="默认状态",
        status="active",
    )
    db_session.add(project)
    db_session.flush()
    asset = Asset(
        workspace_id=workspace.id,
        project_id=project.id,
        kind="material",
        logical_name="default",
        version=1,
        storage_path=f"projects/{uuid4().hex}.txt",
        byte_size=4,
        format="txt",
        origin="manual",
    )
    db_session.add(asset)
    db_session.flush()
    assert asset.status == "active"


def test_database_default_fills_omitted_status(db_session: Session) -> None:
    workspace = db_session.scalar(select(Workspace).where(Workspace.slug == "local"))
    assert workspace is not None
    project = Project(
        workspace_id=workspace.id,
        slug=f"asset-{uuid4().hex[:10]}",
        title="数据库默认",
        status="active",
    )
    db_session.add(project)
    db_session.flush()
    status = db_session.scalar(
        text(
            """
            INSERT INTO assets (
                workspace_id, project_id, kind, logical_name, version,
                storage_path, byte_size, format, origin
            ) VALUES (
                :workspace_id, :project_id, 'material', 'omitted', 1,
                :storage_path, 2, 'txt', 'manual'
            )
            RETURNING status
            """
        ),
        {
            "workspace_id": workspace.id,
            "project_id": project.id,
            "storage_path": f"projects/{uuid4().hex}.txt",
        },
    )
    assert status == "active"


def test_database_rejects_invalid_asset_status(db_session: Session) -> None:
    workspace = db_session.scalar(select(Workspace).where(Workspace.slug == "local"))
    assert workspace is not None
    project = Project(
        workspace_id=workspace.id,
        slug=f"asset-{uuid4().hex[:10]}",
        title="非法状态",
        status="active",
    )
    db_session.add(project)
    db_session.flush()
    asset = Asset(
        workspace_id=workspace.id,
        project_id=project.id,
        kind="material",
        logical_name="bad",
        version=1,
        storage_path=f"projects/{uuid4().hex}.txt",
        byte_size=1,
        format="txt",
        origin="manual",
        status="active",
    )
    db_session.add(asset)
    db_session.flush()
    asset.status = "deleted"
    with pytest.raises(IntegrityError) as caught:
        with db_session.begin_nested():
            db_session.flush()
    assert "ck_assets_status" in str(caught.value)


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


def _asset_shape(connection) -> tuple[list[tuple], list[tuple], list[tuple]]:
    columns = connection.execute(
        text(
            """
            SELECT column_name, data_type, is_nullable,
                   coalesce(column_default, '') AS column_default
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'assets'
            ORDER BY ordinal_position
            """
        )
    ).all()
    indexes = connection.execute(
        text(
            """
            SELECT indexname, indexdef
            FROM pg_indexes
            WHERE schemaname = 'public' AND tablename = 'assets'
            ORDER BY indexname
            """
        )
    ).all()
    constraints = connection.execute(
        text(
            """
            SELECT conname, contype, pg_get_constraintdef(oid) AS definition
            FROM pg_constraint
            WHERE conrelid = 'public.assets'::regclass
            ORDER BY conname
            """
        )
    ).all()
    return list(columns), list(indexes), list(constraints)


def _upgrade_temporary(database_url: str, revision: str) -> None:
    config = Config(str(_api_root() / "alembic.ini"))
    config.set_main_option("script_location", str(_api_root() / "alembic"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, revision)


def test_existing_asset_becomes_active_when_migration_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    official_url = get_settings().database_url
    official = create_engine(official_url, poolclass=NullPool)
    try:
        with official.connect() as connection:
            official_revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
    finally:
        official.dispose()
    assert official_revision in {
        REVISION,
        "9c4e7b2a1d60",
        "b7e4c1a90d25",
        "c8f2a91d4e70",
        "d4a91c70e2b8",
        "e7c2b19a4f31",
        "f3a81c6d2e90",
        "b9d2e4a71c08",
        "g4b91d2c7a10",
    }

    database_name = f"migtest_{uuid4().hex[:16]}"
    temporary_url = _temporary_database_url(official_url, database_name)
    admin = create_engine(official_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    temporary = create_engine(temporary_url, poolclass=NullPool)
    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: SimpleNamespace(database_url=temporary_url),
    )
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        _upgrade_temporary(temporary_url, "a2b4954af564")
        with temporary.begin() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "a2b4954af564"
            assert (
                connection.scalar(
                    text(
                        """
                        SELECT count(*)
                        FROM information_schema.columns
                        WHERE table_schema = 'public'
                          AND table_name = 'assets'
                          AND column_name = 'status'
                        """
                    )
                )
                == 0
            )
            workspace_id = connection.scalar(
                text(
                    """
                    INSERT INTO workspaces (slug, name, status)
                    VALUES ('migtest', '迁移测试', 'active')
                    RETURNING id
                    """
                )
            )
            project_id = connection.scalar(
                text(
                    """
                    INSERT INTO projects (workspace_id, slug, title, status)
                    VALUES (:workspace_id, 'legacy', '迁移前项目', 'active')
                    RETURNING id
                    """
                ),
                {"workspace_id": workspace_id},
            )
            original = connection.execute(
                text(
                    """
                    INSERT INTO assets (
                        workspace_id, project_id, kind, logical_name, version,
                        storage_path, byte_size, format, origin
                    ) VALUES (
                        :workspace_id, :project_id, 'material', 'legacy', 1,
                        'projects/legacy.txt', 7, 'txt', 'manual'
                    )
                    RETURNING id, workspace_id, project_id, video_task_id, task_execution_id,
                              kind, logical_name, version, storage_path, byte_size, format,
                              origin, checksum_sha256, duration_ms
                    """
                ),
                {"workspace_id": workspace_id, "project_id": project_id},
            ).one()
            before_columns, before_indexes, before_constraints = _asset_shape(connection)
        _upgrade_temporary(temporary_url, REVISION)
        with temporary.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
            stored = connection.execute(
                text(
                    """
                    SELECT id, workspace_id, project_id, video_task_id, task_execution_id,
                           kind, logical_name, version, storage_path, byte_size, format,
                           origin, checksum_sha256, duration_ms, status
                    FROM assets
                    WHERE id = :asset_id
                    """
                ),
                {"asset_id": original.id},
            ).one()
            assert stored.status == "active"
            assert tuple(stored[:-1]) == tuple(original)
            after_columns, after_indexes, after_constraints = _asset_shape(connection)
        assert [column for column in after_columns if column.column_name != "status"] == before_columns
        status_column = next(column for column in after_columns if column.column_name == "status")
        assert status_column.data_type == "text"
        assert status_column.is_nullable == "NO"
        assert status_column.column_default == "'active'::text"
        assert after_indexes == before_indexes
        assert {row.conname for row in after_constraints} == {
            row.conname for row in before_constraints
        } | {"ck_assets_status"}
        before_by_name = {row.conname: (row.contype, row.definition) for row in before_constraints}
        for row in after_constraints:
            if row.conname == "ck_assets_status":
                assert row.contype == "c"
                assert "active" in row.definition
                assert "archived" in row.definition
            else:
                assert (row.contype, row.definition) == before_by_name[row.conname]
        foreign_keys = [row for row in after_constraints if row.contype == "f"]
        assert [row.conname for row in foreign_keys] == [
            "fk_assets_execution_task_workspace",
            "fk_assets_project_workspace",
            "fk_assets_video_task_project_workspace",
        ]
    finally:
        temporary.dispose()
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
        restored = create_engine(official_url, poolclass=NullPool)
        try:
            with restored.connect() as connection:
                assert (
                    connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                    == official_revision
                )
        finally:
            restored.dispose()
