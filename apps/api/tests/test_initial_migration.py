"""Static checks for the initial migration. Does not connect to PostgreSQL."""

from pathlib import Path

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "a2b4954af564_create_core_business_tables.py"
)


def _source() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _upgrade(source: str) -> str:
    return source.split("def upgrade()", 1)[1].split("def downgrade()", 1)[0]


def _downgrade(source: str) -> str:
    return source.split("def downgrade()", 1)[1]


def test_upgrade_creates_tables_in_dependency_order() -> None:
    upgrade = _upgrade(_source())
    positions = [upgrade.index(f"create_table('{name}'") for name in (
        "workspaces",
        "projects",
        "video_tasks",
        "task_executions",
        "assets",
    )]
    assert positions == sorted(positions)


def test_downgrade_drops_tables_in_reverse_order() -> None:
    downgrade = _downgrade(_source())
    positions = [downgrade.index(f"drop_table('{name}'") for name in (
        "assets",
        "task_executions",
        "video_tasks",
        "projects",
        "workspaces",
    )]
    assert positions == sorted(positions)


def test_postgresql_constraints_are_present() -> None:
    source = _source()
    assert source.count("match='SIMPLE'") == 6
    assert "MATCH FULL" not in source
    assert "gen_random_uuid()" in source
    assert "postgresql_where=sa.text(\"status IN ('pending', 'running')\")" in source
    assert "postgresql_where=sa.text('video_task_id IS NOT NULL')" in source
    assert "postgresql_where=sa.text('video_task_id IS NULL')" in source
    assert "sa.literal_column('created_at DESC')" in source
    assert "sa.literal_column('started_at DESC')" in source
    for name in (
        "ck_workspaces_status",
        "ck_projects_status",
        "ck_projects_slug",
        "ck_video_tasks_status",
        "ck_video_tasks_assignee_role",
        "ck_task_executions_attempt_number",
        "ck_task_executions_status",
        "ck_task_executions_trigger",
        "ck_task_executions_times",
        "ck_assets_execution_requires_task",
        "ck_assets_storage_path",
        "ck_assets_kind",
        "ck_assets_origin",
        "ck_assets_version",
        "ck_assets_byte_size",
        "ck_assets_duration_ms",
        "fk_assets_video_task_project_workspace",
        "fk_assets_execution_task_workspace",
        "uq_video_tasks_id_project_workspace",
        "uq_task_executions_id_video_task_workspace",
    ):
        assert name in source
    assert "duration_ms >= 0" in source
    assert "finished_at >= started_at" in source
    assert "chr(92)" in source
