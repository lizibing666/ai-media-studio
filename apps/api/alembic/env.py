import time
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings
from app.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
settings = get_settings()
if settings.database_url:
    config.set_main_option("sqlalchemy.url", settings.database_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        # Never hang forever waiting on a lock left by a stuck process:
        # fail fast so the caller can log and retry.
        connection.exec_driver_sql("SET lock_timeout = '10s'")
        connection.exec_driver_sql("SET statement_timeout = '120s'")
        connection.commit()
        # Serialize migrations across processes with an advisory lock,
        # but only wait ~30s: a stale holder must not hang startup.
        deadline = time.monotonic() + 30
        while True:
            got = connection.exec_driver_sql(
                "SELECT pg_try_advisory_lock(727272727)"
            ).scalar()
            connection.commit()
            if got:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    "migration advisory lock held by another process "
                    "for over 30s; stale backend connection suspected"
                )
            time.sleep(1)
        try:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
        finally:
            connection.exec_driver_sql("SELECT pg_advisory_unlock(727272727)")
            connection.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
