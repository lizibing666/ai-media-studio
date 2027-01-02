"""Metadata checks for the five business tables. No database connection."""

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

from app.db.base import Base
from app.models import Asset, Project, TaskExecution, VideoTask, Workspace
from app.models.asset import STORAGE_PATH_CHECK
from app.models.task_execution import EXECUTION_TIME_CHECK

EXPECTED_TABLES = {
    "workspaces",
    "projects",
    "video_tasks",
    "task_executions",
    "assets",
    "content_ideas",
    "workflow_definitions",
    "workflow_steps",
    "workflow_instances",
    "workflow_step_runs",
    "artifact_versions",
    "review_records",
    "workflow_step_run_lease_events",
    "shot_breakdowns",
    "script_shots",
    "shot_material_requirements",
    "shot_asset_links",
    "image_generation_tasks",
    "video_production_jobs",
    "voice_generation_tasks",
    "trend_candidates",
    "platform_metrics",
    "publish_packages",
}

DEFERRED_TABLES = {
    "users",
    "workspace_members",
    "research_notes",
    "content_plans",
    "scripts",
    "reviews",
    "publish_jobs",
    "ai_invocations",
    "agent_profiles",
    "prompt_templates",
    "workflow_runs",
    "media_assets",
}


def _checks(table) -> dict[str, str]:
    return {
        constraint.name: str(constraint.sqltext)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }


def _uniques(table) -> set[tuple[str, ...]]:
    return {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }


def _foreign_keys(table) -> dict[str, ForeignKeyConstraint]:
    return {
        constraint.name: constraint
        for constraint in table.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    }


def _indexes(table) -> dict[str, Index]:
    return {index.name: index for index in table.indexes}


def _where_sql(index: Index) -> str:
    return str(index.dialect_options["postgresql"]["where"])


def _index_sql(index: Index) -> str:
    return str(CreateIndex(index).compile(dialect=postgresql.dialect()))


def test_business_tables_are_registered() -> None:
    configure_mappers()
    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert DEFERRED_TABLES.isdisjoint(Base.metadata.tables)


def test_primary_keys_are_uuid_with_database_default() -> None:
    for table_name in EXPECTED_TABLES:
        column = Base.metadata.tables[table_name].c.id
        assert column.primary_key
        assert column.type.__visit_name__ == "UUID"
        assert column.server_default is not None
        assert "gen_random_uuid" in str(column.server_default.arg)


def test_timestamps_are_required_timestamptz() -> None:
    for table_name in EXPECTED_TABLES:
        if table_name == "workflow_step_run_lease_events":
            continue
        table = Base.metadata.tables[table_name]
        for name in ("created_at", "updated_at"):
            column = table.c[name]
            assert column.nullable is False
            assert isinstance(column.type, postgresql.TIMESTAMP) or column.type.timezone is True
            assert column.type.timezone is True
            assert column.server_default is not None


def test_workspace_constraints() -> None:
    table = Workspace.__table__
    assert _uniques(table) == {("slug",)}
    assert "ck_workspaces_status" in _checks(table)
    assert table.c.slug.nullable is False
    assert table.c.name.nullable is False
    assert table.c.status.nullable is False


def test_project_constraints() -> None:
    table = Project.__table__
    assert ("id", "workspace_id") in _uniques(table)
    assert ("workspace_id", "slug") in _uniques(table)
    foreign_key = _foreign_keys(table)["fk_projects_workspace_id"]
    assert foreign_key.match == "SIMPLE"
    assert [column.name for column in foreign_key.columns] == ["workspace_id"]
    assert [element.target_fullname for element in foreign_key.elements] == ["workspaces.id"]
    index = _indexes(table)["ix_projects_workspace_created_at"]
    assert _index_sql(index) == (
        "CREATE INDEX ix_projects_workspace_created_at "
        "ON projects (workspace_id, created_at DESC)"
    )
    checks = _checks(table)
    assert "draft" in checks["ck_projects_status"]
    assert "slug ~" in checks["ck_projects_slug"]
    assert table.c.summary.nullable is True
    assert table.c.workspace_id.nullable is False


def test_video_task_composite_unique_and_foreign_key() -> None:
    table = VideoTask.__table__
    assert ("id", "workspace_id") in _uniques(table)
    assert ("id", "project_id", "workspace_id") in _uniques(table)
    foreign_key = _foreign_keys(table)["fk_video_tasks_project_workspace"]
    assert foreign_key.match == "SIMPLE"
    assert [column.name for column in foreign_key.columns] == ["project_id", "workspace_id"]
    assert [element.target_fullname for element in foreign_key.elements] == [
        "projects.id",
        "projects.workspace_id",
    ]
    assert _indexes(table)["ix_video_tasks_workspace_status"].expressions is not None
    assert _index_sql(_indexes(table)["ix_video_tasks_project_created_at"]) == (
        "CREATE INDEX ix_video_tasks_project_created_at "
        "ON video_tasks (project_id, created_at DESC)"
    )
    checks = _checks(table)
    assert "queued" in checks["ck_video_tasks_status"]
    assert "reviewer" in checks["ck_video_tasks_assignee_role"]
    assert "media" in str(table.c.assignee_role.server_default.arg)
    assert table.c.status_changed_at.nullable is False
    assert table.c.status_changed_at.type.timezone is True


def test_task_execution_active_index_and_time_check() -> None:
    table = TaskExecution.__table__
    assert ("video_task_id", "attempt_number") in _uniques(table)
    assert ("id", "video_task_id", "workspace_id") in _uniques(table)
    foreign_key = _foreign_keys(table)["fk_task_executions_video_task_workspace"]
    assert foreign_key.match == "SIMPLE"
    assert [element.target_fullname for element in foreign_key.elements] == [
        "video_tasks.id",
        "video_tasks.workspace_id",
    ]
    active = _indexes(table)["uq_task_executions_one_active"]
    assert active.unique is True
    assert [column.name for column in active.columns] == ["workspace_id", "video_task_id"]
    where_sql = _where_sql(active)
    assert "pending" in where_sql
    assert "running" in where_sql
    assert _index_sql(_indexes(table)["ix_task_executions_workspace_status_started"]) == (
        "CREATE INDEX ix_task_executions_workspace_status_started "
        "ON task_executions (workspace_id, status, started_at DESC)"
    )
    checks = _checks(table)
    assert "attempt_number > 0" in checks["ck_task_executions_attempt_number"]
    for status in ("pending", "running", "succeeded", "failed", "cancelled"):
        assert status in checks["ck_task_executions_status"]
        assert status in checks["ck_task_executions_times"]
    time_sql = checks["ck_task_executions_times"]
    assert "duration_ms >= 0" in time_sql
    assert "finished_at >= started_at" in time_sql
    assert "started_at IS NULL" in time_sql
    assert "started_at IS NOT NULL" in time_sql
    assert "duration_ms IS NULL" in time_sql
    assert "duration_ms IS NOT NULL" in time_sql
    assert EXECUTION_TIME_CHECK.strip() in time_sql
    assert table.c.started_at.nullable is True
    assert table.c.finished_at.nullable is True
    assert table.c.duration_ms.nullable is True
    assert table.c.prompt_sha256.type.length == 64
    assert table.c.prompt_sha256.nullable is True


def test_asset_ownership_foreign_keys_use_match_simple() -> None:
    table = Asset.__table__
    project_fk = _foreign_keys(table)["fk_assets_project_workspace"]
    task_fk = _foreign_keys(table)["fk_assets_video_task_project_workspace"]
    execution_fk = _foreign_keys(table)["fk_assets_execution_task_workspace"]
    assert project_fk.match == "SIMPLE"
    assert task_fk.match == "SIMPLE"
    assert execution_fk.match == "SIMPLE"
    assert [element.target_fullname for element in project_fk.elements] == [
        "projects.id",
        "projects.workspace_id",
    ]
    assert [column.name for column in task_fk.columns] == [
        "video_task_id",
        "project_id",
        "workspace_id",
    ]
    assert [element.target_fullname for element in task_fk.elements] == [
        "video_tasks.id",
        "video_tasks.project_id",
        "video_tasks.workspace_id",
    ]
    assert [column.name for column in execution_fk.columns] == [
        "task_execution_id",
        "video_task_id",
        "workspace_id",
    ]
    assert [element.target_fullname for element in execution_fk.elements] == [
        "task_executions.id",
        "task_executions.video_task_id",
        "task_executions.workspace_id",
    ]
    assert table.c.video_task_id.nullable is True
    assert table.c.task_execution_id.nullable is True
    assert table.c.project_id.nullable is False
    checks = _checks(table)
    assert (
        checks["ck_assets_execution_requires_task"]
        == "task_execution_id IS NULL OR video_task_id IS NOT NULL"
    )
    path_sql = checks["ck_assets_storage_path"]
    assert "storage_path <> ''" in path_sql
    assert "storage_path !~ '^/'" in path_sql
    assert "chr(92)" in path_sql
    assert "\\.\\." in path_sql or r"\.\." in path_sql
    assert STORAGE_PATH_CHECK.strip() in path_sql
    assert ("workspace_id", "storage_path") in _uniques(table)
    assert ("id", "project_id", "workspace_id") in _uniques(table)
    task_version = _indexes(table)["uq_assets_task_logical_version"]
    project_version = _indexes(table)["uq_assets_project_logical_version"]
    assert task_version.unique is True
    assert project_version.unique is True
    assert "video_task_id IS NOT NULL" in _where_sql(task_version)
    assert "video_task_id IS NULL" in _where_sql(project_version)
    assert _index_sql(_indexes(table)["ix_assets_workspace_project_created_at"]) == (
        "CREATE INDEX ix_assets_workspace_project_created_at "
        "ON assets (workspace_id, project_id, created_at DESC)"
    )
    assert table.c.byte_size.nullable is False
    assert table.c.checksum_sha256.nullable is True
    assert table.c.checksum_sha256.type.length == 64
    assert table.c.status.nullable is False
    assert "active" in str(table.c.status.server_default.arg)
    assert checks["ck_assets_status"] == "status IN ('active', 'archived')"


def test_relationships_follow_foreign_keys() -> None:
    configure_mappers()
    assert Project.workspace.property.mapper.class_ is Workspace
    assert VideoTask.project.property.mapper.class_ is Project
    assert TaskExecution.video_task.property.mapper.class_ is VideoTask
    assert Asset.project.property.mapper.class_ is Project
    assert Asset.video_task.property.mapper.class_ is VideoTask
    assert Asset.task_execution.property.mapper.class_ is TaskExecution
    assert VideoTask.executions.property.mapper.class_ is TaskExecution
    assert Project.video_tasks.property.mapper.class_ is VideoTask
    assert Project.assets.property.mapper.class_ is Asset
    assert Workspace.projects.property.mapper.class_ is Project


def test_postgresql_ddl_keeps_partial_indexes_and_match_simple() -> None:
    dialect = postgresql.dialect()
    execution_ddl = str(CreateTable(TaskExecution.__table__).compile(dialect=dialect))
    asset_ddl = str(CreateTable(Asset.__table__).compile(dialect=dialect))
    assert "MATCH FULL" not in execution_ddl
    assert "MATCH FULL" not in asset_ddl
    assert "MATCH SIMPLE" in asset_ddl
    assert "ck_task_executions_times" in execution_ddl
    assert "gen_random_uuid" in execution_ddl
    active_sql = str(
        CreateIndex(_indexes(TaskExecution.__table__)["uq_task_executions_one_active"]).compile(
            dialect=dialect
        )
    )
    assert "CREATE UNIQUE INDEX" in active_sql
    assert "WHERE status IN ('pending', 'running')" in active_sql
    task_asset_sql = str(
        CreateIndex(_indexes(Asset.__table__)["uq_assets_task_logical_version"]).compile(
            dialect=dialect
        )
    )
    project_asset_sql = str(
        CreateIndex(_indexes(Asset.__table__)["uq_assets_project_logical_version"]).compile(
            dialect=dialect
        )
    )
    assert "WHERE video_task_id IS NOT NULL" in task_asset_sql
    assert "WHERE video_task_id IS NULL" in project_asset_sql
