"""The jobs table as migrations: versioned scripts that Alembic runs in order, so the schema can change safely later.

Everything here is synthetic: acme-hotels is an invented hotel group. Run `python main.py`, which migrates a new
maintenance.db in this folder and shows the drift before and after. `alembic upgrade head` migrates from the terminal.
"""

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from pydantic import BaseModel, Field
from sqlalchemy import CheckConstraint, DateTime, Dialect, String, event, select
from sqlalchemy.engine import Connection
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import ConnectionPoolEntry
from sqlalchemy.types import TypeDecorator

from web import JOB_ID, Report, Urgency

# Where the jobs live when you run this file: a SQLite file in this folder. "sqlite+aiosqlite" names the database
# (SQLite) and the driver that talks to it without blocking the event loop (aiosqlite).
DATABASE_URL = "sqlite+aiosqlite:///maintenance.db"
# The folder of this file, where the migrations live, wherever the command is run from.
HERE = Path(__file__).resolve().parent
# A job's life, from the report to the finished work. Step 6.5 puts the moves between them to work.
Status = Literal["reported", "assigned", "in_progress", "done"]
STATUSES: tuple[Status, ...] = ("reported", "assigned", "in_progress", "done")
URGENCIES = ("low", "normal", "urgent")


class UTCDateTime(TypeDecorator[datetime]):
    """A moment in time, stored in UTC. SQLite has no type for a moment with its time zone, so SQLAlchemy's DateTime
    gives back a naive datetime (one with no tzinfo) even when an aware one went in. This type refuses a naive
    datetime on the way in, stores the time in UTC, and gives it back marked as UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("a time stored in the database must carry its time zone")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    """The base of every table class. Base.metadata holds the description of every table."""


def one_of(column: str, values: Sequence[str]) -> CheckConstraint:
    """A rule the database itself enforces: `column` holds one of `values`, and nothing else."""
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"{column}_is_known")


class JobRecord(Base):
    """One row of the jobs table. Mapped[...] gives each column its Python type, which mypy checks."""

    __tablename__ = "jobs"
    # sqlite_autoincrement: a job's number is never used again, even if the newest job were deleted.
    __table_args__ = (one_of("urgency", URGENCIES), one_of("status", STATUSES), {"sqlite_autoincrement": True})

    number: Mapped[int] = mapped_column(primary_key=True)
    room: Mapped[str] = mapped_column(String(3))
    issue: Mapped[str] = mapped_column(String(200))
    urgency: Mapped[str] = mapped_column(String(6))
    guest_in_room: Mapped[bool]
    status: Mapped[str] = mapped_column(String(11), default="reported")
    reported_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Job(BaseModel):
    """A job as the service shows it (step 5.1): its id, its status and the report's fields."""

    id: str = Field(pattern=JOB_ID, examples=["job-0001"])
    status: Status = "reported"
    room: str
    issue: str
    urgency: Urgency
    guest_in_room: bool


def job_id(number: int) -> str:
    """The id that callers see for job number `number`: job-0001 for 1, job-10000 for 10000."""
    return f"job-{number:04d}"


# The largest whole number SQLite stores. A job id whose number is larger names no job, and is never sent to SQLite.
LARGEST_NUMBER = 2**63 - 1


def job_number(job_id: str) -> int:
    """The number in a job id that matches JOB_ID: 1 for job-0001, and 0, which no job has, for a number too large for
    SQLite, so that the answer is 404 Not Found and never a 500."""
    digits = job_id.removeprefix("job-")
    # More digits than the largest number has can name no job. Checked before int(), which refuses more than 4,300.
    if len(digits.lstrip("0")) > len(str(LARGEST_NUMBER)):
        return 0
    number = int(digits)
    return number if number <= LARGEST_NUMBER else 0


def as_job(record: JobRecord) -> Job:
    """The Job that callers see, from a row of the jobs table."""
    return Job.model_validate(
        {
            "id": job_id(record.number),
            "status": record.status,
            "room": record.room,
            "issue": record.issue,
            "urgency": record.urgency,
            "guest_in_room": record.guest_in_room,
        }
    )


def switch_on_foreign_keys(connection: DBAPIConnection, record: ConnectionPoolEntry) -> None:
    """SQLite checks foreign keys (a column that must name a row of another table) only when each connection asks."""
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def make_engine(url: str = DATABASE_URL) -> AsyncEngine:
    """An async engine for `url`, whose every new connection runs switch_on_foreign_keys.

    Use create_async_engine, then sqlalchemy.event.listen on engine.sync_engine for the "connect" event: the
    listener runs on the driver's own connection, so it is a plain function, not async.
    """
    engine = create_async_engine(url)
    event.listen(engine.sync_engine, "connect", switch_on_foreign_keys)
    return engine


def make_sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """A factory of sessions on `engine`, with expire_on_commit=False.

    By default a commit expires every object the session holds, so reading job.room afterwards loads it again. In
    async mode that load cannot happen silently, and raises MissingGreenlet; with expire_on_commit=False the values
    read before the commit stay usable.
    """
    return async_sessionmaker(engine, expire_on_commit=False)


async def create_tables(engine: AsyncEngine) -> None:
    """Make every table in Base.metadata that does not exist yet, with no migration history: for a quick test
    database only. A real database gets its tables from migrate()."""
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def add_jobs(session: AsyncSession, reports: Sequence[Report], now: datetime) -> list[Job]:
    """Record each report as a new job, reported at `now`, all in one transaction: every job is saved, or none.

    Inside `async with session.begin():`, add one JobRecord per report and flush, which sends the inserts and gives
    each record its number; the block commits when it ends, and rolls back if anything in it raises. Return the jobs
    in the order of the reports.
    """
    async with session.begin():
        records = [
            JobRecord(
                room=report.room,
                issue=report.issue,
                urgency=report.urgency,
                guest_in_room=report.guest_in_room,
                reported_at=now,
            )
            for report in reports
        ]
        session.add_all(records)
        await session.flush()
    return [as_job(record) for record in records]


async def find_job(session: AsyncSession, job_id: str) -> Job | None:
    """The job with this id, or None. session.get looks a row up by its primary key, here its number."""
    record = await session.get(JobRecord, job_number(job_id))
    return None if record is None else as_job(record)


async def open_jobs(session: AsyncSession) -> list[Job]:
    """Every job whose status is not "done", oldest first: by number, since numbers only go up."""
    query = select(JobRecord).where(JobRecord.status != "done").order_by(JobRecord.number)
    return [as_job(record) for record in await session.scalars(query)]


def alembic_config(url: str) -> Config:
    """Alembic's settings in code, for `url`: what alembic.ini gives the command line.

    Make an empty Config() and set two main options: "script_location", the migrations folder next to this file
    (HERE / "migrations"), and "sqlalchemy.url", `url` with every "%" written "%%", since Alembic's settings treat
    "%" as the start of a variable.
    """
    config = Config()
    config.set_main_option("script_location", str(HERE / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def migrate(url: str, to: str = "head") -> None:
    """Bring the database at `url` to the revision `to`: "head" is the newest, "base" is before the first.

    Moving to "base" goes back (alembic.command.downgrade); any other revision goes forward (alembic.command.upgrade).
    Alembic runs env.py, which starts its own event loop, so call this from plain code, never from inside async code.
    """
    config = alembic_config(url)
    if to == "base":
        command.downgrade(config, "base")
    else:
        command.upgrade(config, to)


def differences(connection: Connection) -> list[Any]:
    """What would change to make the database on `connection` match Base.metadata: Alembic's autogenerate list."""
    return list(compare_metadata(MigrationContext.configure(connection), Base.metadata))


async def drift(url: str) -> list[Any]:
    """Every difference between the database at `url` and the models: [] when the migrations and the models agree.

    Make an engine with make_engine, open a connection with `async with engine.connect()`, and run differences
    through connection.run_sync, since Alembic's comparison is plain, not async code. Dispose of the engine at the
    end, whatever happens.
    """
    engine = make_engine(url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(differences)
    finally:
        await engine.dispose()


def newest_revision() -> str | None:
    """The newest revision among the migration files, such as "0001": what "head" means today."""
    return ScriptDirectory.from_config(alembic_config(DATABASE_URL)).get_current_head()


def demo() -> None:
    print("before migrating:", [change[0] for change in asyncio.run(drift(DATABASE_URL))])
    migrate(DATABASE_URL)
    print("after migrating:", asyncio.run(drift(DATABASE_URL)), "at revision", newest_revision())


if __name__ == "__main__":
    demo()
