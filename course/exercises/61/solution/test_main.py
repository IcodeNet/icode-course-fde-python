"""Tests for step 6.2: the jobs table as an Alembic migration, and a check that the migrations and the models agree.

Every test migrates its own database file in pytest's tmp_path. Alembic runs migrations/env.py, as the command line
does. No test reaches the network.
"""

import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest
from alembic.script import ScriptDirectory

from main import (
    HERE,
    Report,
    add_jobs,
    alembic_config,
    drift,
    find_job,
    make_engine,
    make_sessions,
    migrate,
    newest_revision,
)

NOW = datetime(2026, 12, 28, 3, 12, tzinfo=UTC)
LEAK = Report(room="214", issue="leaking tap in the bathroom", urgency="urgent")


@pytest.fixture
def path(tmp_path):
    return tmp_path / "maintenance.db"


@pytest.fixture
def url(path):
    return f"sqlite+aiosqlite:///{path}"


def tables(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        return sorted(row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'"))


def table_sql(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        return connection.execute("SELECT sql FROM sqlite_master WHERE name = 'jobs'").fetchone()[0]


def revision_in(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        return [row[0] for row in connection.execute("SELECT version_num FROM alembic_version")]


def test_alembic_config_names_the_migrations_and_the_database(url):
    config = alembic_config(url)
    assert config.get_main_option("script_location") == str(HERE / "migrations")
    assert config.get_main_option("sqlalchemy.url") == url


def test_a_percent_sign_in_the_address_survives(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / '100%-full.db'}"
    assert alembic_config(url).get_main_option("sqlalchemy.url") == url


def test_the_migrations_are_one_line_starting_at_0001():
    scripts = ScriptDirectory.from_config(alembic_config("sqlite+aiosqlite:///unused.db"))
    assert scripts.get_heads() == [newest_revision()]
    assert scripts.get_revision("0001").down_revision is None


def test_a_new_database_does_not_match_the_models(url):
    assert [change[0] for change in asyncio.run(drift(url))] == ["add_table"]


def test_after_migrating_the_database_matches_the_models(url, path):
    migrate(url)
    assert asyncio.run(drift(url)) == []
    assert tables(path) == ["alembic_version", "jobs", "sqlite_sequence"]
    assert revision_in(path) == [newest_revision()]


def test_the_migration_keeps_the_rules_that_drift_cannot_see(url, path):
    # Alembic's comparison skips CHECK rules and AUTOINCREMENT, so this test reads the table's own SQL.
    migrate(url)
    sql = table_sql(path)
    assert "AUTOINCREMENT" in sql
    for name in ("urgency_is_known", "status_is_known"):
        assert f"CONSTRAINT {name} CHECK" in sql


def test_the_database_refuses_an_unknown_status_after_migrating(url, path):
    migrate(url)
    with closing(sqlite3.connect(path)) as connection, connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO jobs (room, issue, urgency, guest_in_room, status, reported_at)"
            " VALUES ('214', 'leak', 'urgent', 0, 'lost', '2026-12-28 03:12:00')"
        )


def test_migrating_twice_changes_nothing(url, path):
    migrate(url)
    migrate(url)
    assert revision_in(path) == [newest_revision()]
    assert asyncio.run(drift(url)) == []


def test_going_back_to_base_removes_the_table(url, path):
    migrate(url)
    migrate(url, to="base")
    assert tables(path) == ["alembic_version", "sqlite_sequence"]
    assert revision_in(path) == []


def test_the_step_6_1_code_works_on_a_migrated_database(url):
    migrate(url)

    async def work():
        engine = make_engine(url)
        async with make_sessions(engine)() as session:
            [job] = await add_jobs(session, [LEAK], NOW)
            found = await find_job(session, job.id)
        await engine.dispose()
        return job, found

    job, found = asyncio.run(work())
    assert job.id == "job-0001"
    assert found == job
