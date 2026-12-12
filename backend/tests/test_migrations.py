"""Alembic migrations must (a) build the exact schema the models describe, (b) be
reversible, (c) be safe to run from several processes at once."""
import os
import subprocess
import sys

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.core.database import Base
from app.core.migrations import ROOT, alembic_config, assert_database_is_current
from tests.conftest import IS_SQLITE, TEST_DB_URL


@pytest.fixture()
def blank_db(engine):
    def wipe():
        Base.metadata.drop_all(engine)
        with engine.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS alembic_version"))

    wipe()
    yield engine
    wipe()


def _run(engine, fn, *args):
    cfg = alembic_config()
    cfg.attributes["configure_logger"] = False
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        fn(cfg, *args)


def test_single_migration_head():
    # Two heads = two teammates both added a migration on the same parent. Must be merged.
    assert len(ScriptDirectory.from_config(alembic_config()).get_heads()) == 1


def test_migrations_build_exactly_the_model_schema(blank_db):
    _run(blank_db, command.upgrade, "head")
    with blank_db.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    # If this fails you changed a model but forgot:  alembic revision --autogenerate -m "..."
    assert diff == [], diff


def test_downgrade_removes_everything(blank_db):
    _run(blank_db, command.upgrade, "head")
    _run(blank_db, command.downgrade, "base")
    with blank_db.connect() as conn:
        assert "users" not in inspect(conn).get_table_names()


def test_startup_check_refuses_unmigrated_database(blank_db):
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        assert_database_is_current(blank_db)
    _run(blank_db, command.upgrade, "head")
    assert_database_is_current(blank_db)  # no exception


@pytest.mark.skipif(IS_SQLITE, reason="needs real PostgreSQL")
def test_concurrent_upgrades_do_not_race(blank_db):
    env = {**os.environ, "DATABASE_URL": TEST_DB_URL}
    procs = [
        subprocess.Popen([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for _ in range(4)
    ]
    results = [(p.wait(), p.stderr.read().decode()[-300:]) for p in procs]
    assert all(code == 0 for code, _ in results), results
    assert_database_is_current(blank_db)
