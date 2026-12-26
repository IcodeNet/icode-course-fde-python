"""What the Module 6 lessons say about SQLAlchemy, aiosqlite, SQLite, Alembic, zoneinfo, Pydantic, PyYAML and
coverage, checked against the installed libraries. Each test names the step whose lesson makes the claim. They run
offline, on databases in pytest's tmp_path."""

import asyncio
import importlib.resources
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi import Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import CheckConstraint, Column, DateTime, Integer, MetaData, String, Table, create_engine, select
from sqlalchemy.exc import StatementError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.orm.exc import StaleDataError

LONDON = ZoneInfo("Europe/London")
# When a lazy load fails with MissingGreenlet, SQLAlchemy leaves a cursor coroutine that nobody awaits.
pytestmark = pytest.mark.filterwarnings("ignore:coroutine 'Connection.cursor' was never awaited:RuntimeWarning")


class Base(DeclarativeBase):
    pass


class Thing(Base):
    __tablename__ = "things"

    number: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}


def run(work, url):
    async def go():
        engine = create_async_engine(url)
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            return await work(engine)
        finally:
            await engine.dispose()

    return asyncio.run(go())


@pytest.fixture
def url(tmp_path):
    return f"sqlite+aiosqlite:///{tmp_path / 'claims.db'}"


# Step 6.1


def test_sqlite_gives_back_a_naive_datetime_even_with_timezone_true(url):
    async def work(engine):
        async with async_sessionmaker(engine)() as session:
            session.add(Thing(name="tap", at=datetime(2026, 12, 28, 3, 12, tzinfo=UTC)))
            await session.commit()
        async with async_sessionmaker(engine)() as session:
            return (await session.scalars(select(Thing.at))).one()

    assert run(work, url).tzinfo is None


def test_reading_a_value_after_a_commit_in_async_mode_raises_missing_greenlet_by_default(url):
    async def work(engine):
        async with async_sessionmaker(engine)() as session:
            thing = Thing(name="tap")
            session.add(thing)
            await session.commit()
            with pytest.raises(StatementError, match="MissingGreenlet"):
                thing.name  # noqa: B018
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            thing = Thing(name="tap")
            session.add(thing)
            await session.commit()
            return thing.name

    assert run(work, url) == "tap"


def test_sqlite_checks_foreign_keys_only_when_the_connection_asks(tmp_path):
    with closing(sqlite3.connect(tmp_path / "keys.db")) as connection, connection:
        connection.execute("CREATE TABLE jobs (number INTEGER PRIMARY KEY)")
        connection.execute("CREATE TABLE events (job INTEGER REFERENCES jobs (number))")
        connection.execute("INSERT INTO events VALUES (42)")
        connection.commit()
        # The setting has no effect inside a transaction, which is why make_engine sets it as each connection opens.
        connection.execute("PRAGMA foreign_keys=ON")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO events VALUES (43)")


@pytest.mark.parametrize(("autoincrement", "next_number"), [(False, 2), (True, 3)])
def test_without_autoincrement_sqlite_uses_the_newest_number_again(tmp_path, autoincrement, next_number):
    with closing(sqlite3.connect(tmp_path / "numbers.db")) as connection, connection:
        keyword = " AUTOINCREMENT" if autoincrement else ""
        connection.execute(f"CREATE TABLE jobs (number INTEGER PRIMARY KEY{keyword}, room TEXT)")
        connection.executemany("INSERT INTO jobs (room) VALUES (?)", [("214",), ("312",)])
        connection.execute("DELETE FROM jobs WHERE number = 2")
        cursor = connection.execute("INSERT INTO jobs (room) VALUES ('101')")
        assert cursor.lastrowid == next_number


# Step 6.2


def test_alembics_comparison_does_not_see_check_rules(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'checks.db'}")
    without = MetaData()
    Table("jobs", without, Column("number", Integer, primary_key=True), Column("status", String(11)))
    without.create_all(engine)
    with_rule = MetaData()
    Table(
        "jobs",
        with_rule,
        Column("number", Integer, primary_key=True),
        Column("status", String(11)),
        CheckConstraint("status IN ('reported', 'done')", name="status_is_known"),
    )
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), with_rule) == []
    engine.dispose()


# Step 6.3


def test_each_connection_to_a_memory_database_has_a_database_of_its_own():
    first, second = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
    first.execute("CREATE TABLE jobs (number INTEGER)")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        second.execute("SELECT * FROM jobs")
    first.close()
    second.close()


def test_sqlite_makes_an_empty_file_when_it_opens_one_that_does_not_exist(tmp_path):
    connection = sqlite3.connect(tmp_path / "new.db")
    connection.close()
    assert (tmp_path / "new.db").exists()


# Step 6.5


def test_fastapi_runs_a_dependency_once_per_request_however_many_ask_for_it():
    calls = []

    def role():
        calls.append(1)
        return "manager"

    app = FastAPI(dependencies=[Depends(role)])

    @app.get("/jobs")
    async def jobs(who: str = Depends(role)) -> dict[str, str]:
        return {"who": who}

    import httpx

    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://claims.test") as client:
            return (await client.get("/jobs")).json()

    assert asyncio.run(go()) == {"who": "manager"}
    assert len(calls) == 1


# Step 6.6


def test_version_id_col_refuses_an_update_from_a_stale_copy(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'versions.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Thing(name="tap"))
        session.commit()
    with Session(engine, expire_on_commit=False) as first, Session(engine) as second:
        stale = first.get(Thing, 1)
        first.commit()
        fresh = second.get(Thing, 1)
        fresh.name = "leak"
        second.commit()
        assert fresh.version == 2
        stale.name = "drip"
        with pytest.raises(StaleDataError):
            first.commit()
    engine.dispose()


# Step 6.7


def test_the_clocks_in_london_change_at_one_in_the_morning_utc_in_2026():
    for before, after, offset in (
        (datetime(2026, 3, 29, 0, 59), datetime(2026, 3, 29, 1, 0), 1),
        (datetime(2026, 10, 25, 0, 59), datetime(2026, 10, 25, 1, 0), 0),
    ):
        first = before.replace(tzinfo=UTC).astimezone(LONDON).utcoffset()
        second = after.replace(tzinfo=UTC).astimezone(LONDON).utcoffset()
        assert first != second
        assert second == timedelta(hours=offset)


def test_tzdata_carries_europe_london_for_computers_without_their_own():
    assert importlib.resources.files("tzdata.zoneinfo.Europe").joinpath("London").is_file()


def test_pydantic_writes_an_offset_of_zero_as_z():
    class At(BaseModel):
        at: datetime

    assert At(at=datetime(2026, 12, 28, 3, 12, tzinfo=LONDON)).model_dump_json() == '{"at":"2026-12-28T03:12:00Z"}'
    assert At(at=datetime(2026, 7, 14, 9, 15, tzinfo=LONDON)).model_dump_json() == '{"at":"2026-07-14T09:15:00+01:00"}'


# Step 6.8


def test_pyyaml_reads_a_bare_on_as_true():
    assert yaml.safe_load("on:\n  push:\n") == {True: {"push": None}}


SERVICE_STEP = Path(__file__).resolve().parents[1] / "course" / "exercises" / "67" / "solution"


def coverage_of_main(tmp_path, concurrency):
    """Step 6.8's service tests, measured with `concurrency`: the percentage of main.py that coverage saw run."""
    config = tmp_path / f"{concurrency}.toml"
    names = ", ".join(f'"{name}"' for name in concurrency.split(","))
    config.write_text(f"[tool.coverage.run]\nconcurrency = [{names}]\n", encoding="utf-8")
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_service.py", "--cov=main"]
    command += [f"--cov-config={config}", "--cov-report=term", f"--basetemp={tmp_path / concurrency}"]
    result = subprocess.run(command, cwd=SERVICE_STEP, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout[-2000:]
    [row] = [line for line in result.stdout.splitlines() if line.startswith("main.py")]
    return int(row.split()[-1].rstrip("%"))


def test_coverage_needs_greenlet_concurrency_to_follow_sqlalchemys_async_mode(tmp_path):
    # Without greenlet, coverage loses the lines of ours that run after SQLAlchemy switches greenlets.
    assert coverage_of_main(tmp_path, "thread") + 5 <= coverage_of_main(tmp_path, "greenlet,thread")
