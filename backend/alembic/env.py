"""Alembic environment.

Uses the synchronous psycopg DSN: Alembic's migration runner is blocking, and
mixing it with asyncpg adds an event-loop layer for no benefit. The application
itself still uses asyncpg at runtime.
"""

from __future__ import annotations

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# Importing the aggregate package registers every mapped class on the shared
# metadata, which is what autogenerate compares against.
from app.core.config import settings
from app.models import Base

config = context.config
config.set_main_option("sqlalchemy.url", settings.SYNC_DATABASE_URL)

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def include_object(object_, name, type_, reflected, compare_to) -> bool:
    """Exclude objects Alembic should not manage.

    The trigram index on ``courses.title_fa`` depends on the ``pg_trgm``
    extension and is created explicitly in the initial migration; letting
    autogenerate manage it produces spurious drop/create pairs on every run.
    """
    if type_ == "index" and name == "ix_courses_title_trgm":
        return False
    return True


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting — for reviewing a change set."""
    context.configure(
        url=settings.SYNC_DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Apply migrations against a live database."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # Detect column type changes, not just additions and removals.
            compare_type=True,
            compare_server_default=True,
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
