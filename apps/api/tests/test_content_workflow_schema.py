"""6D-3A schema tests. Behavioral checks use a temporary database.

The studio database is only read to confirm it stays on the previous head.
"""

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateIndex

from app.core.config import get_settings
from app.models import (
    ArtifactVersion,
    Asset,
    ContentIdea,
    Project,
    ReviewRecord,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStep,
    WorkflowStepRun,
    Workspace,
)
from app.models.content_checks import PROMPT_KEY_CHECK

PREVIOUS_REVISION = "e6b14c9f2a73"
REVISION = "9c4e7b2a1d60"
MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "9c4e7b2a1d60_create_content_workflow_tables.py"
)
NEW_TABLES = (
    "workflow_definitions",
    "workflow_steps",
    "content_ideas",
    "workflow_instances",
    "workflow_step_runs",
    "artifact_versions",
    "review_records",
)
OLD_TABLES = ("workspaces", "projects", "video_tasks", "task_executions", "assets")
OLD_ASSET_CONSTRAINTS = {
    "assets_pkey",
    "ck_assets_byte_size",
    "ck_assets_duration_ms",
    "ck_assets_execution_requires_task",
    "ck_assets_kind",
    "ck_assets_origin",
    "ck_assets_status",
    "ck_assets_storage_path",
    "ck_assets_version",
    "fk_assets_execution_task_workspace",
    "fk_assets_project_workspace",
    "fk_assets_video_task_project_workspace",
    "uq_assets_workspace_storage_path",
}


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


def _upgrade(database_url: str, revision: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: SimpleNamespace(database_url=database_url),
    )
    config = Config(str(_api_root() / "alembic.ini"))
    config.set_main_option("script_location", str(_api_root() / "alembic"))
    config.set_main_option("path_separator", "os")
    command.upgrade(config, revision)


def _downgrade(database_url: str, revision: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.config.get_settings",
        lambda: SimpleNamespace(database_url=database_url),
    )
    config = Config(str(_api_root() / "alembic.ini"))
    config.set_main_option("script_location", str(_api_root() / "alembic"))
    config.set_main_option("path_separator", "os")
    command.downgrade(config, revision)


def _official_revision() -> str:
    engine = create_engine(get_settings().database_url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    finally:
        engine.dispose()


class TemporaryDatabase:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        self.official_url = get_settings().database_url
        self.official_revision = _official_revision()
        self.database_name = f"wf_{uuid4().hex[:16]}"
        self.url = _temporary_database_url(self.official_url, self.database_name)
        self.admin = create_engine(
            self.official_url,
            poolclass=NullPool,
            isolation_level="AUTOCOMMIT",
        )

    def create(self) -> None:
        with self.admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{self.database_name}"'))

    def drop(self) -> None:
        with self.admin.connect() as connection:
            connection.execute(
                text(
                    """
                    SELECT pg_terminate_backend(pid)
                    FROM pg_stat_activity
                    WHERE datname = :database_name AND pid <> pg_backend_pid()
                    """
                ),
                {"database_name": self.database_name},
            )
            connection.execute(text(f'DROP DATABASE IF EXISTS "{self.database_name}" WITH (FORCE)'))
        self.admin.dispose()
        assert _official_revision() == self.official_revision


@pytest.fixture(scope="module")
def workflow_url(request: pytest.FixtureRequest) -> Iterator[str]:
    monkeypatch = pytest.MonkeyPatch()
    request.addfinalizer(monkeypatch.undo)
    temporary = TemporaryDatabase(monkeypatch)
    temporary.create()
    try:
        _upgrade(temporary.url, "d4a91c70e2b8", monkeypatch)
        yield temporary.url
    finally:
        temporary.drop()


@pytest.fixture
def db_session(workflow_url: str) -> Iterator[Session]:
    engine = create_engine(workflow_url, poolclass=NullPool)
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


def _reject(session: Session, constraint_name: str, build) -> None:
    with pytest.raises(IntegrityError) as caught:
        with session.begin_nested():
            build()
            session.flush()
    assert constraint_name in str(caught.value)


def _workspace(session: Session, slug: str | None = None) -> Workspace:
    workspace = Workspace(
        slug=slug or f"ws-{uuid4().hex[:8]}",
        name="工作区",
        status="active",
    )
    session.add(workspace)
    session.flush()
    return workspace


def _project(session: Session, workspace: Workspace, slug: str | None = None) -> Project:
    project = Project(
        workspace_id=workspace.id,
        slug=slug or f"p-{uuid4().hex[:8]}",
        title="项目",
        status="active",
    )
    session.add(project)
    session.flush()
    return project


def _idea(session: Session, project: Project, title: str = "选题") -> ContentIdea:
    idea = ContentIdea(
        workspace_id=project.workspace_id,
        project_id=project.id,
        title=title,
        status="active",
    )
    session.add(idea)
    session.flush()
    return idea


def _definition(
    session: Session,
    workspace: Workspace,
    *,
    slug: str = "writer-flow",
    version: int = 1,
    status: str = "draft",
) -> WorkflowDefinition:
    definition = WorkflowDefinition(
        workspace_id=workspace.id,
        slug=slug,
        version=version,
        title="写作流程",
        status=status,
    )
    session.add(definition)
    session.flush()
    return definition


def _step(
    session: Session,
    definition: WorkflowDefinition,
    *,
    position: int = 1,
    step_key: str = "draft",
    prompt_key: str | None = "prompts/writer.md",
) -> WorkflowStep:
    step = WorkflowStep(
        workspace_id=definition.workspace_id,
        workflow_definition_id=definition.id,
        position=position,
        step_key=step_key,
        title="起草",
        role="writer",
        prompt_key=prompt_key,
    )
    session.add(step)
    session.flush()
    return step


def _instance(
    session: Session,
    idea: ContentIdea,
    definition: WorkflowDefinition,
    *,
    status: str = "draft",
) -> WorkflowInstance:
    instance = WorkflowInstance(
        workspace_id=idea.workspace_id,
        project_id=idea.project_id,
        content_idea_id=idea.id,
        workflow_definition_id=definition.id,
        status=status,
        started_at=datetime.now(timezone.utc) if status == "running" else None,
    )
    session.add(instance)
    session.flush()
    return instance


def _run(
    session: Session,
    instance: WorkflowInstance,
    step: WorkflowStep,
    *,
    attempt_number: int = 1,
    idempotency_key: str = "attempt-1",
    status: str = "pending",
    trigger: str = "manual",
) -> WorkflowStepRun:
    started_at = None
    finished_at = None
    duration_ms = None
    if status in {"running", "succeeded", "failed", "cancelled"}:
        started_at = datetime.now(timezone.utc)
    if status in {"succeeded", "failed"}:
        finished_at = started_at
        duration_ms = 1
    run = WorkflowStepRun(
        workspace_id=instance.workspace_id,
        workflow_instance_id=instance.id,
        workflow_definition_id=instance.workflow_definition_id,
        workflow_step_id=step.id,
        attempt_number=attempt_number,
        idempotency_key=idempotency_key,
        status=status,
        trigger=trigger,
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=duration_ms,
        prompt_key="prompts/writer.md",
    )
    session.add(run)
    session.flush()
    return run


def _artifact(
    session: Session,
    idea: ContentIdea,
    *,
    artifact_type: str = "script",
    artifact_key: str = "main",
    version: int = 1,
    instance: WorkflowInstance | None = None,
    step_run: WorkflowStepRun | None = None,
    asset: Asset | None = None,
    parent: ArtifactVersion | None = None,
    artifact_id: UUID | None = None,
) -> ArtifactVersion:
    artifact = ArtifactVersion(
        id=artifact_id or uuid4(),
        workspace_id=idea.workspace_id,
        project_id=idea.project_id,
        content_idea_id=idea.id,
        workflow_instance_id=None if instance is None else instance.id,
        producing_step_run_id=None if step_run is None else step_run.id,
        artifact_type=artifact_type,
        artifact_key=artifact_key,
        version=version,
        title="稿件",
        content_format=None if asset is not None and False else "markdown",
        body="正文",
        asset_id=None if asset is None else asset.id,
        parent_version_id=None if parent is None else parent.id,
        status="draft",
    )
    session.add(artifact)
    session.flush()
    return artifact


def _asset(session: Session, project: Project) -> Asset:
    asset = Asset(
        workspace_id=project.workspace_id,
        project_id=project.id,
        kind="material",
        logical_name=f"note-{uuid4().hex[:8]}",
        version=1,
        storage_path=f"projects/{uuid4().hex}.txt",
        byte_size=4,
        format="txt",
        origin="manual",
    )
    session.add(asset)
    session.flush()
    return asset


def _review(
    session: Session,
    artifact: ArtifactVersion,
    *,
    reviewer_kind: str = "human",
    workflow_instance_id: UUID | None = None,
    source_step_run_id: UUID | None = None,
    project_id: UUID | None = None,
    workspace_id: UUID | None = None,
    decision: str = "approve",
    comment: str | None = None,
) -> ReviewRecord:
    record = ReviewRecord(
        workspace_id=artifact.workspace_id if workspace_id is None else workspace_id,
        project_id=artifact.project_id if project_id is None else project_id,
        artifact_version_id=artifact.id,
        workflow_instance_id=workflow_instance_id,
        decision=decision,
        comment=comment,
        reviewer_kind=reviewer_kind,
        reviewer_role="reviewer",
        reviewer_ref="local",
        source_step_run_id=source_step_run_id,
    )
    session.add(record)
    session.flush()
    return record


def test_migration_declares_previous_head_and_asset_precheck() -> None:
    source = MIGRATION.read_text(encoding="utf-8")
    assert f"revision: str = '{REVISION}'" in source
    assert f"down_revision: Union[str, Sequence[str], None] = '{PREVIOUS_REVISION}'" in source
    upgrade = source.split("def upgrade()", 1)[1].split("def _require_assets_identity_unique()", 1)[0]
    positions = [
        upgrade.index(marker)
        for marker in (
            "create_table('workflow_definitions'",
            "create_table('workflow_steps'",
            "create_table('content_ideas'",
            "_require_assets_identity_unique()",
            "create_unique_constraint('uq_assets_id_project_workspace'",
            "create_table('workflow_instances'",
            "create_table('workflow_step_runs'",
            "create_table('artifact_versions'",
            "create_table('review_records'",
        )
    ]
    assert positions == sorted(positions)
    historical = _api_root() / "alembic" / "versions"
    for name in (
        "a2b4954af564_create_core_business_tables.py",
        "e6b14c9f2a73_add_asset_status.py",
    ):
        old_source = (historical / name).read_text(encoding="utf-8")
        assert REVISION not in old_source
        assert "content_ideas" not in old_source
    assert r"\.(md|txt)" in PROMPT_KEY_CHECK
    assert r"\\.(md|txt)" not in PROMPT_KEY_CHECK


def test_metadata_declares_composite_foreign_keys_and_partial_indexes() -> None:
    definition_fk = _named(WorkflowDefinition.__table__, "fk_workflow_definitions_workspace")
    assert definition_fk.ondelete == "RESTRICT"
    assert definition_fk.match == "SIMPLE"
    step_fk = _named(WorkflowStep.__table__, "fk_workflow_steps_definition_workspace")
    assert [column.name for column in step_fk.columns] == [
        "workflow_definition_id",
        "workspace_id",
    ]
    instance_idea = _named(WorkflowInstance.__table__, "fk_workflow_instances_idea_project_workspace")
    assert [column.name for column in instance_idea.columns] == [
        "content_idea_id",
        "project_id",
        "workspace_id",
    ]
    run_fks = {
        "fk_workflow_step_runs_instance_definition_workspace": [
            "workflow_instance_id",
            "workflow_definition_id",
            "workspace_id",
        ],
        "fk_workflow_step_runs_step_definition_workspace": [
            "workflow_step_id",
            "workflow_definition_id",
            "workspace_id",
        ],
    }
    for name, columns in run_fks.items():
        constraint = _named(WorkflowStepRun.__table__, name)
        assert constraint.ondelete == "RESTRICT"
        assert [column.name for column in constraint.columns] == columns
    asset_fk = _named(ArtifactVersion.__table__, "fk_artifact_versions_asset_project_workspace")
    assert [element.target_fullname for element in asset_fk.elements] == [
        "assets.id",
        "assets.project_id",
        "assets.workspace_id",
    ]
    parent_fk = _named(ArtifactVersion.__table__, "fk_artifact_versions_parent_logical_workspace")
    assert [column.name for column in parent_fk.columns] == [
        "parent_version_id",
        "content_idea_id",
        "artifact_type",
        "artifact_key",
        "workspace_id",
    ]
    review_names = {
        "fk_review_records_version_project_workspace": [
            "artifact_version_id",
            "project_id",
            "workspace_id",
        ],
        "fk_review_records_instance_project_workspace": [
            "workflow_instance_id",
            "project_id",
            "workspace_id",
        ],
        "fk_review_records_step_run_instance_workspace": [
            "source_step_run_id",
            "workflow_instance_id",
            "workspace_id",
        ],
    }
    for name, columns in review_names.items():
        constraint = _named(ReviewRecord.__table__, name)
        assert constraint.match == "SIMPLE"
        assert constraint.ondelete == "RESTRICT"
        assert [column.name for column in constraint.columns] == columns
    published = _index(WorkflowDefinition.__table__, "uq_workflow_definitions_one_published")
    active = _index(WorkflowStepRun.__table__, "uq_workflow_step_runs_one_active")
    assert published.unique is True
    assert active.unique is True
    dialect = postgresql.dialect()
    assert "WHERE status = 'published'" in str(CreateIndex(published).compile(dialect=dialect))
    assert "WHERE status IN ('pending', 'running')" in str(CreateIndex(active).compile(dialect=dialect))
    assert ("id", "project_id", "workspace_id") in _unique_sets(Asset.__table__)
    prompt_sql = _check_sql(WorkflowStep.__table__, "ck_workflow_steps_prompt_key")
    assert prompt_sql == _check_sql(WorkflowStepRun.__table__, "ck_workflow_step_runs_prompt_key")
    assert r"\.(md|txt)" in prompt_sql


def _named(table, name):
    return next(constraint for constraint in table.foreign_key_constraints if constraint.name == name)


def _index(table, name):
    return next(index for index in table.indexes if index.name == name)


def _unique_sets(table) -> set[tuple[str, ...]]:
    from sqlalchemy import UniqueConstraint

    return {
        tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }


def _check_sql(table, name) -> str:
    from sqlalchemy import CheckConstraint

    constraint = next(
        item for item in table.constraints if isinstance(item, CheckConstraint) and item.name == name
    )
    return str(constraint.sqltext)


def test_same_workspace_graph_can_be_saved(db_session: Session) -> None:
    workspace = _workspace(db_session)
    project = _project(db_session, workspace)
    idea = _idea(db_session, project)
    definition = _definition(db_session, workspace)
    step = _step(db_session, definition)
    other_step = _step(db_session, definition, position=2, step_key="review", prompt_key=None)
    instance = _instance(db_session, idea, definition, status="running")
    first = _run(db_session, instance, step, status="failed", attempt_number=1, idempotency_key="one")
    first.finished_at = first.started_at
    first.duration_ms = 5
    db_session.flush()
    second = _run(
        db_session,
        instance,
        step,
        status="running",
        attempt_number=2,
        idempotency_key="two",
        trigger="retry",
    )
    parallel = _run(
        db_session,
        instance,
        other_step,
        status="running",
        attempt_number=1,
        idempotency_key="other",
    )
    asset = _asset(db_session, project)
    parent = _artifact(db_session, idea, instance=instance, step_run=second)
    child = _artifact(
        db_session,
        idea,
        version=2,
        instance=instance,
        step_run=second,
        asset=asset,
        parent=parent,
    )
    report = _artifact(
        db_session,
        idea,
        artifact_type="research_report",
        artifact_key="main",
        version=1,
    )
    review = _review(
        db_session,
        child,
        reviewer_kind="ai",
        workflow_instance_id=instance.id,
        source_step_run_id=second.id,
    )
    assert child.parent_version_id == parent.id
    assert report.artifact_type == "research_report"
    assert review.source_step_run_id == second.id
    assert parallel.status == "running"
    assert step.executor_kind == "manual"


def test_cross_workspace_and_cross_project_links_are_rejected(db_session: Session) -> None:
    left = _workspace(db_session, "left-ws")
    right = _workspace(db_session, "right-ws")
    left_project = _project(db_session, left, "left-project")
    right_project = _project(db_session, left, "right-project")
    other_project = _project(db_session, right, "other-project")
    idea = _idea(db_session, left_project)
    other_idea = _idea(db_session, right_project)
    foreign_idea = _idea(db_session, other_project)
    definition = _definition(db_session, left)
    other_definition = _definition(db_session, right, slug="other-flow")
    second_definition = _definition(db_session, left, slug="planner-flow")
    step = _step(db_session, definition)
    other_step = _step(db_session, other_definition)
    mismatched_step = _step(db_session, second_definition, step_key="plan")
    instance = _instance(db_session, idea, definition)

    _reject(
        db_session,
        "fk_content_ideas_project_workspace",
        lambda: db_session.add(
            ContentIdea(
                workspace_id=left.id,
                project_id=other_project.id,
                title="跨区",
                status="active",
            )
        ),
    )
    _reject(
        db_session,
        "fk_workflow_instances_idea_project_workspace",
        lambda: db_session.add(
            WorkflowInstance(
                workspace_id=left.id,
                project_id=left_project.id,
                content_idea_id=other_idea.id,
                workflow_definition_id=definition.id,
                status="draft",
            )
        ),
    )
    _reject(
        db_session,
        "fk_workflow_instances_definition_workspace",
        lambda: db_session.add(
            WorkflowInstance(
                workspace_id=right.id,
                project_id=other_project.id,
                content_idea_id=foreign_idea.id,
                workflow_definition_id=definition.id,
                status="draft",
            )
        ),
    )
    _reject(
        db_session,
        "fk_workflow_step_runs_step_definition_workspace",
        lambda: _run(db_session, instance, mismatched_step),
    )
    _reject(
        db_session,
        "fk_workflow_steps_definition_workspace",
        lambda: db_session.add(
            WorkflowStep(
                workspace_id=right.id,
                workflow_definition_id=definition.id,
                position=1,
                step_key="draft",
                title="跨区步骤",
                role="writer",
            )
        ),
    )
    assert other_step.workspace_id == right.id


def test_review_foreign_keys_close_project_and_ai_source(db_session: Session) -> None:
    workspace = _workspace(db_session)
    project_a = _project(db_session, workspace, "project-a")
    project_b = _project(db_session, workspace, "project-b")
    idea_a = _idea(db_session, project_a)
    idea_b = _idea(db_session, project_b)
    definition = _definition(db_session, workspace)
    step = _step(db_session, definition)
    instance_a = _instance(db_session, idea_a, definition, status="running")
    instance_b = _instance(db_session, idea_b, definition, status="running")
    run_a = _run(db_session, instance_a, step, status="running")
    run_b = _run(db_session, instance_b, step, status="running", idempotency_key="b-run")
    artifact = _artifact(db_session, idea_a, instance=instance_a, step_run=run_a)
    saved = _review(db_session, artifact)
    assert saved.workflow_instance_id is None
    assert saved.source_step_run_id is None
    _review(
        db_session,
        artifact,
        reviewer_kind="ai",
        workflow_instance_id=instance_a.id,
        source_step_run_id=run_a.id,
    )
    _reject(
        db_session,
        "ck_review_records_ai_source",
        lambda: _review(db_session, artifact, reviewer_kind="ai"),
    )
    _reject(
        db_session,
        "fk_review_records_version_project_workspace",
        lambda: _review(db_session, artifact, project_id=project_b.id),
    )
    _reject(
        db_session,
        "fk_review_records_instance_project_workspace",
        lambda: _review(
            db_session,
            artifact,
            reviewer_kind="ai",
            workflow_instance_id=instance_b.id,
            source_step_run_id=run_b.id,
        ),
    )
    _reject(
        db_session,
        "ck_review_records_source_shape",
        lambda: _review(db_session, artifact, source_step_run_id=run_a.id),
    )


def test_step_run_active_index_idempotency_and_status(db_session: Session) -> None:
    workspace = _workspace(db_session)
    project = _project(db_session, workspace)
    idea = _idea(db_session, project)
    definition = _definition(db_session, workspace)
    step = _step(db_session, definition)
    instance = _instance(db_session, idea, definition, status="running")
    running = _run(db_session, instance, step, status="running")
    _reject(
        db_session,
        "uq_workflow_step_runs_one_active",
        lambda: _run(
            db_session,
            instance,
            step,
            status="pending",
            attempt_number=2,
            idempotency_key="second",
        ),
    )
    running.status = "failed"
    running.finished_at = running.started_at
    running.duration_ms = 1
    db_session.flush()
    _run(
        db_session,
        instance,
        step,
        status="succeeded",
        attempt_number=2,
        idempotency_key="second",
    )
    db_session.flush()
    _reject(
        db_session,
        "uq_workflow_step_runs_idempotency",
        lambda: _run(
            db_session,
            instance,
            step,
            status="failed",
            attempt_number=3,
            idempotency_key="second",
        ),
    )
    with pytest.raises(IntegrityError) as paused:
        with db_session.begin_nested():
            _run(
                db_session,
                instance,
                step,
                status="paused",
                attempt_number=4,
                idempotency_key="paused",
            )
            db_session.flush()
    message = str(paused.value)
    assert "ck_workflow_step_runs_status" in message or "ck_workflow_step_runs_lease_state" in message
    status_check = db_session.connection().execute(
        text(
            """
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conname = 'ck_workflow_step_runs_status'
            """
        )
    ).scalar_one()
    assert "paused" not in status_check
    assert "succeeded" in status_check
    assert "ck_workflow_step_runs_status" in _constraint_names(db_session.connection(), "workflow_step_runs")


def test_artifact_versions_sources_and_parent(db_session: Session) -> None:
    workspace = _workspace(db_session)
    other_workspace = _workspace(db_session, "asset-other")
    project = _project(db_session, workspace)
    other_project = _project(db_session, workspace, "other-asset-project")
    foreign_project = _project(db_session, other_workspace, "foreign-asset-project")
    idea = _idea(db_session, project)
    definition = _definition(db_session, workspace)
    step = _step(db_session, definition)
    instance = _instance(db_session, idea, definition, status="running")
    other_instance = _instance(db_session, _idea(db_session, other_project), definition, status="running")
    run = _run(db_session, instance, step, status="running")
    other_run = _run(
        db_session,
        other_instance,
        step,
        status="running",
        idempotency_key="other-source",
    )
    asset = _asset(db_session, project)
    other_asset = _asset(db_session, other_project)
    foreign_asset = _asset(db_session, foreign_project)
    first = _artifact(db_session, idea, instance=instance, step_run=run, asset=asset)
    second = _artifact(db_session, idea, version=2, parent=first)
    third_id = uuid4()
    third = _artifact(db_session, idea, version=3, parent=first, artifact_id=third_id)
    assert second.version == 2
    assert third.parent_version_id == first.id
    _reject(
        db_session,
        "uq_artifact_versions_logical",
        lambda: _artifact(db_session, idea, version=1),
    )
    _reject(
        db_session,
        "fk_artifact_versions_parent_logical_workspace",
        lambda: _artifact(
            db_session,
            idea,
            artifact_key="alt",
            version=2,
            parent=first,
        ),
    )
    self_id = uuid4()
    _reject(
        db_session,
        "ck_artifact_versions_parent_not_self",
        lambda: db_session.add(
            ArtifactVersion(
                id=self_id,
                workspace_id=idea.workspace_id,
                project_id=idea.project_id,
                content_idea_id=idea.id,
                artifact_type="script",
                artifact_key="self",
                version=1,
                title="自引用",
                content_format="markdown",
                body="正文",
                parent_version_id=self_id,
                status="draft",
            )
        ),
    )
    _reject(
        db_session,
        "fk_artifact_versions_asset_project_workspace",
        lambda: _artifact(db_session, idea, artifact_key="cross-project", asset=other_asset),
    )
    _reject(
        db_session,
        "fk_artifact_versions_asset_project_workspace",
        lambda: _artifact(db_session, idea, artifact_key="cross-workspace", asset=foreign_asset),
    )
    _reject(
        db_session,
        "fk_artifact_versions_step_run_instance_workspace",
        lambda: _artifact(
            db_session,
            idea,
            artifact_key="wrong-run",
            instance=instance,
            step_run=other_run,
        ),
    )
    assert db_session.get(ArtifactVersion, first.id) is not None


@pytest.mark.parametrize(
    ("prompt_key", "accepted"),
    [
        ("prompts/writer.md", True),
        ("prompts/a/b/c.txt", True),
        (None, True),
        ("prompts/../secret.md", False),
        ("prompts\\foo.md", False),
        ("/prompts/foo.md", False),
        ("prompts//foo.md", False),
        ("other/ok.md", False),
        ("prompts/foo.md\n", False),
        ("prompts/" + ("a" * 502) + ".md", False),
    ],
)
def test_prompt_key_check(db_session: Session, prompt_key: str | None, accepted: bool) -> None:
    workspace = _workspace(db_session)
    definition = _definition(db_session, workspace, slug=f"s-{uuid4().hex[:8]}")
    if accepted:
        step = _step(db_session, definition, prompt_key=prompt_key)
        assert step.prompt_key == prompt_key
        return
    _reject(
        db_session,
        "ck_workflow_steps_prompt_key",
        lambda: _step(db_session, definition, prompt_key=prompt_key),
    )


def test_prompt_key_constraint_text_matches_postgresql(db_session: Session) -> None:
    definition = db_session.scalar(
        text(
            """
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conname = 'ck_workflow_steps_prompt_key'
            """
        )
    )
    run_definition = db_session.scalar(
        text(
            """
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conname = 'ck_workflow_step_runs_prompt_key'
            """
        )
    )
    assert definition == run_definition
    assert r"\.(md|txt)" in definition
    assert r"\\.(md|txt)" not in definition
    assert "^prompts(" in definition
    assert "char_length" in definition


def test_upgrade_downgrade_preserves_existing_business_tables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    official_revision = _official_revision()
    assert official_revision in {
        PREVIOUS_REVISION,
        REVISION,
        "b7e4c1a90d25",
        "c8f2a91d4e70",
        "d4a91c70e2b8",
        "e7c2b19a4f31",
        "f3a81c6d2e90",
        "b9d2e4a71c08",
        "c4a8e21d90b3",
    }
    temporary = TemporaryDatabase(monkeypatch)
    temporary.create()
    engine = create_engine(temporary.url, poolclass=NullPool)
    try:
        _upgrade(temporary.url, PREVIOUS_REVISION, monkeypatch)
        with engine.begin() as connection:
            workspace_id = connection.execute(
                text(
                    """
                    INSERT INTO workspaces (slug, name, status)
                    VALUES ('legacy', '原工作区', 'active')
                    RETURNING id
                    """
                )
            ).scalar_one()
            project_id = connection.execute(
                text(
                    """
                    INSERT INTO projects (workspace_id, slug, title, status)
                    VALUES (:workspace_id, 'legacy', '原项目', 'active')
                    RETURNING id
                    """
                ),
                {"workspace_id": workspace_id},
            ).scalar_one()
            connection.execute(
                text(
                    """
                    INSERT INTO assets (
                        workspace_id, project_id, kind, logical_name, version,
                        storage_path, byte_size, format, origin
                    ) VALUES (
                        :workspace_id, :project_id, 'material', 'legacy', 1,
                        'projects/legacy.txt', 3, 'txt', 'manual'
                    )
                    """
                ),
                {"workspace_id": workspace_id, "project_id": project_id},
            )
            before_columns = _columns(connection)
            before_constraints = _constraint_names(connection, "assets")
        _upgrade(temporary.url, REVISION, monkeypatch)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
            assert _table_names(connection).issuperset(NEW_TABLES)
            assert _columns(connection) == before_columns
            assert _constraint_names(connection, "assets") == before_constraints | {
                "uq_assets_id_project_workspace"
            }
            asset_index = connection.scalar(
                text(
                    """
                    SELECT indexdef FROM pg_indexes
                    WHERE schemaname = 'public'
                      AND indexname = 'uq_assets_id_project_workspace'
                    """
                )
            )
            assert "id, project_id, workspace_id" in asset_index
            assert connection.scalar(text("SELECT count(*) FROM assets")) == 1
            for table_name in NEW_TABLES:
                assert _constraint_names(connection, table_name)
                _assert_column_nullability(connection, table_name)
            active = connection.scalar(
                text(
                    """
                    SELECT indexdef FROM pg_indexes
                    WHERE indexname = 'uq_workflow_step_runs_one_active'
                    """
                )
            )
            assert "WHERE" in active
            assert "pending" in active
        _downgrade(temporary.url, PREVIOUS_REVISION, monkeypatch)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS_REVISION
            assert _table_names(connection).isdisjoint(NEW_TABLES)
            assert _constraint_names(connection, "assets") == OLD_ASSET_CONSTRAINTS
            assert connection.scalar(text("SELECT count(*) FROM assets")) == 1
            assert _columns(connection) == before_columns
        _upgrade(temporary.url, REVISION, monkeypatch)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
            assert connection.scalar(text("SELECT count(*) FROM assets")) == 1
    finally:
        engine.dispose()
        temporary.drop()


def _table_names(connection) -> set[str]:
    return set(
        connection.scalars(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                """
            )
        )
    )


def _columns(connection) -> dict[str, list[tuple]]:
    rows = connection.execute(
        text(
            """
            SELECT table_name, column_name, data_type, is_nullable,
                   coalesce(column_default, '')
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = ANY(:tables)
            ORDER BY table_name, ordinal_position
            """
        ),
        {"tables": list(OLD_TABLES)},
    ).all()
    grouped: dict[str, list[tuple]] = {name: [] for name in OLD_TABLES}
    for row in rows:
        grouped[row.table_name].append(tuple(row[1:]))
    return grouped


def _constraint_names(connection, table_name: str) -> set[str]:
    return set(
        connection.scalars(
            text(
                """
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = CAST(:table_name AS regclass)
                """
            ),
            {"table_name": f"public.{table_name}"},
        )
    )


def _assert_column_nullability(connection, table_name: str) -> None:
    rows = connection.execute(
        text(
            """
            SELECT column_name, is_nullable, data_type
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = :table_name
            """
        ),
        {"table_name": table_name},
    ).all()
    by_name = {row.column_name: row for row in rows}
    assert by_name["id"].is_nullable == "NO"
    assert by_name["workspace_id"].is_nullable == "NO"
    assert by_name["id"].data_type == "uuid"
    if table_name == "review_records":
        assert by_name["project_id"].is_nullable == "NO"
        assert by_name["workflow_instance_id"].is_nullable == "YES"
        assert by_name["source_step_run_id"].is_nullable == "YES"
    if table_name == "artifact_versions":
        assert by_name["workflow_instance_id"].is_nullable == "YES"
        assert by_name["asset_id"].is_nullable == "YES"
        assert by_name["parent_version_id"].is_nullable == "YES"
