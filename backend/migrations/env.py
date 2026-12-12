"""Alembic environment. The database URL comes from the app settings (DATABASE_URL),
never from alembic.ini, so there is exactly one place to configure it."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.auth import models  # noqa: F401  (registers tables on Base.metadata)
from app.core.config import get_settings
from app.core.database import Base

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Arbitrary constant. Two `alembic upgrade head` running at the same moment (e.g. two
# containers starting together) take turns instead of racing to create the same table.
_PG_LOCK_KEY = 727_274_001


def run_migrations_offline() -> None:
    context.configure(
        url=get_settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _migrate(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Tests (and scripts) can hand us an open connection.
    external = config.attributes.get("connection")
    if external is not None:
        _migrate(external)
        return

    engine = create_engine(get_settings().database_url, poolclass=pool.NullPool)
    # The lock lives on its OWN connection so it can't interfere with migration transactions.
    lock_conn = engine.connect() if engine.dialect.name == "postgresql" else None
    try:
        if lock_conn is not None:
            lock_conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _PG_LOCK_KEY})
        with engine.connect() as connection:
            _migrate(connection)
    finally:
        if lock_conn is not None:
            lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _PG_LOCK_KEY})
            lock_conn.close()
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
