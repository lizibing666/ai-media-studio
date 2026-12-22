"""CHECK text shared by the content workflow models and migration.

Python string escapes are chosen so PostgreSQL receives the SQL expression from
the architecture document. A single ``\\.`` here is one backslash in SQL.
"""

PROMPT_KEY_CHECK = """
prompt_key IS NULL
OR (
    char_length(prompt_key) <= 512
    AND prompt_key ~ '^prompts(/[a-z0-9][a-z0-9_-]*)+\\.(md|txt)$'
)
"""

STEP_KEY_CHECK = "step_key <> '' AND step_key !~ '[/\\\\]'"

LEASE_STATE_CHECK = """
(
    status = 'running'
    AND lease_required
    AND lease_generation >= 1
    AND lease_token_hash IS NOT NULL
    AND lease_expires_at IS NOT NULL
    AND heartbeat_at IS NOT NULL
    AND deadline_at IS NOT NULL
    AND lease_expires_at <= deadline_at
)
OR (
    status = 'running'
    AND NOT lease_required
    AND lease_generation = 0
    AND lease_token_hash IS NULL
    AND lease_expires_at IS NULL
    AND heartbeat_at IS NULL
    AND deadline_at IS NULL
)
OR (
    status = 'pending'
    AND lease_generation = 0
    AND lease_token_hash IS NULL
    AND lease_expires_at IS NULL
    AND heartbeat_at IS NULL
    AND deadline_at IS NULL
)
OR (
    status IN ('succeeded', 'failed', 'cancelled')
    AND lease_token_hash IS NULL
    AND lease_expires_at IS NULL
    AND heartbeat_at IS NULL
    AND deadline_at IS NULL
    AND (
        (NOT lease_required AND lease_generation = 0)
        OR (lease_required AND lease_generation = 0 AND status = 'cancelled')
        OR (lease_required AND lease_generation >= 1)
    )
)
"""

ARTIFACT_KEY_CHECK = "artifact_key <> '' AND artifact_key !~ '[/\\\\]'"

INSTANCE_TIME_CHECK = """
(
    status = 'draft'
    AND started_at IS NULL
    AND finished_at IS NULL
)
OR (
    status = 'running'
    AND started_at IS NOT NULL
    AND finished_at IS NULL
)
OR (
    status IN ('succeeded', 'failed')
    AND started_at IS NOT NULL
    AND finished_at IS NOT NULL
    AND finished_at >= started_at
)
OR (
    status = 'cancelled'
    AND finished_at IS NOT NULL
    AND (started_at IS NULL OR finished_at >= started_at)
)
"""

STEP_RUN_TIME_CHECK = """
(duration_ms IS NULL OR duration_ms >= 0)
AND (
    started_at IS NULL
    OR finished_at IS NULL
    OR finished_at >= started_at
)
AND (
    (
        status = 'pending'
        AND started_at IS NULL
        AND finished_at IS NULL
        AND duration_ms IS NULL
    )
    OR (
        status = 'running'
        AND started_at IS NOT NULL
        AND finished_at IS NULL
        AND duration_ms IS NULL
    )
    OR (
        status IN ('succeeded', 'failed')
        AND started_at IS NOT NULL
        AND finished_at IS NOT NULL
        AND duration_ms IS NOT NULL
    )
    OR (
        status = 'cancelled'
        AND finished_at IS NOT NULL
        AND (
            (started_at IS NULL AND duration_ms IS NULL)
            OR (started_at IS NOT NULL AND duration_ms IS NOT NULL)
        )
    )
)
"""

REVIEW_SOURCE_SHAPE_CHECK = """
(
    source_step_run_id IS NULL
    AND workflow_instance_id IS NULL
)
OR (
    source_step_run_id IS NOT NULL
    AND workflow_instance_id IS NOT NULL
)
"""
