"""The maintenance service with a job's life: set statuses, moves that are refused, and what staff and the duty manager
may each do.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run `python main.py`, which calls the service in memory on a new database in a temporary folder. To serve it, run
`alembic upgrade head` once, set the three keys (step 2.3), then run `uvicorn main:create_app --factory`.
"""

import asyncio
import hashlib
import pathlib
import secrets
import tempfile
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

import httpx
import structlog
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path, Request, Response, Security, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import CheckConstraint, DateTime, Dialect, String, event, select
from sqlalchemy.engine import Connection
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import ConnectionPoolEntry
from sqlalchemy.types import TypeDecorator

from rota import PER_SECOND, RateLimit, RotaError, RotaService, rota_client
from web import (
    JOB_ID,
    KEY_HEADER,
    MAX_BODY,
    NO_KEY,
    NO_SUCH_JOB,
    Health,
    Report,
    Urgency,
    configure_logging,
    log,
    log_requests,
    place_in_queue,
    request_id_header,
    unexpected_failure,
    unprocessable,
    validation_failed,
)

# Where the jobs live when you run this file: a SQLite file in this folder. "sqlite+aiosqlite" names the database
# (SQLite) and the driver that talks to it without blocking the event loop (aiosqlite).
DATABASE_URL = "sqlite+aiosqlite:///maintenance.db"
# The folder of this file, where the migrations live, wherever the command is run from.
HERE = pathlib.Path(__file__).resolve().parent
# A job's life, from the report to the finished work. Step 6.5 puts the moves between them to work.
Status = Literal["reported", "assigned", "in_progress", "done"]
STATUSES: tuple[Status, ...] = ("reported", "assigned", "in_progress", "done")
# Who is calling, from the key they send: a member of staff, or the duty manager.
Role = Literal["staff", "manager"]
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
    # The caller's Idempotency-Key, when it sent one, and the fingerprint of the report it came with (migration 0002).
    # unique=True with index=True makes a unique index, ix_jobs_idempotency_key: the database refuses a second job with
    # the same key, whichever request gets there first. SQLite lets any number of rows have no key (NULL).
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    report_hash: Mapped[str | None] = mapped_column(String(64))
    # The engineer the duty manager gave the job to, while it is assigned or in progress (migration 0003).
    assigned_to: Mapped[str | None] = mapped_column(String(60))


class Job(BaseModel):
    """A job as the service shows it (step 5.1): its id, its status and the report's fields."""

    id: str = Field(pattern=JOB_ID, examples=["job-0001"])
    status: Status = "reported"
    room: str
    issue: str
    urgency: Urgency
    guest_in_room: bool
    assigned_to: str | None = None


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
            "assigned_to": record.assigned_to,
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


class KeyReused(Exception):
    """An Idempotency-Key that came with a different report before: a bug in the caller, never a repeat."""


def report_hash(report: Report) -> str:
    """The fingerprint of a report: the SHA-256 of report.model_dump_json(), as 64 hexadecimal digits.

    The report is hashed after validation, so two copies that differ only where the rules tidy them, such as
    "URGENT" and "urgent" or spaces around the issue, have the same fingerprint, and count as the same report.
    """
    return hashlib.sha256(report.model_dump_json().encode()).hexdigest()


async def record_report(session: AsyncSession, report: Report, key: str | None, now: datetime) -> tuple[Job, bool]:
    """Record `report` as a job, once for each Idempotency-Key, and say whether this call made it: (job, True) for a
    new job, (job, False) for a repeat.

    With no key, every call makes a new job, with add_jobs. With a key, insert first and look second: inside
    `async with session.begin():` add a JobRecord with the key and report_hash(report). When the unique index refuses
    it with IntegrityError (the block has already rolled back), select the job that has the key. None means the
    insert failed for another reason: raise the IntegrityError again. A different report_hash raises KeyReused.
    Otherwise it is the same report sent again: give back that job, and False.
    """
    if key is None:
        [job] = await add_jobs(session, [report], now)
        return job, True
    record = JobRecord(
        room=report.room,
        issue=report.issue,
        urgency=report.urgency,
        guest_in_room=report.guest_in_room,
        reported_at=now,
        idempotency_key=key,
        report_hash=report_hash(report),
    )
    try:
        async with session.begin():
            session.add(record)
    except IntegrityError:
        first = await session.scalar(select(JobRecord).where(JobRecord.idempotency_key == key))
        if first is None:
            raise
        if first.report_hash != record.report_hash:
            raise KeyReused from None
        return as_job(first), False
    return as_job(record), True


# Who may move a job from one status to another. A move that is not here is refused for everybody.
ANYONE: frozenset[Role] = frozenset({"staff", "manager"})
MANAGER_ONLY: frozenset[Role] = frozenset({"manager"})
MOVES: dict[tuple[Status, Status], frozenset[Role]] = {
    ("reported", "assigned"): MANAGER_ONLY,
    # Give the job to another engineer.
    ("assigned", "assigned"): MANAGER_ONLY,
    # Take the engineer off the job, and put it back in the queue.
    ("assigned", "reported"): MANAGER_ONLY,
    ("assigned", "in_progress"): ANYONE,
    ("in_progress", "done"): ANYONE,
}
# An engineer's name: letters, spaces, full stops, apostrophes and hyphens, such as "Robin O'Neill-Example".
ENGINEER = r"^[A-Za-z][A-Za-z .'-]*$"


class Move(BaseModel):
    """The body of PATCH /jobs/{job_id}: the status the job should have, and the engineer when it is assigned."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)

    status: Status
    engineer: str | None = Field(default=None, min_length=2, max_length=60, pattern=ENGINEER, validate_default=True)

    @field_validator("engineer")
    @classmethod
    def engineer_when_assigned(cls, engineer: str | None, info: ValidationInfo) -> str | None:
        # An engineer is needed to assign a job, and only then. A status that failed its own rule is not in info.data.
        if "status" in info.data and (engineer is not None) != (info.data["status"] == "assigned"):
            raise PydanticCustomError("engineer_needed", "an engineer is needed to assign a job, and only then")
        return engineer


class WrongMove(Exception):
    """A move that MOVES does not list, such as from reported straight to done."""

    def __init__(self, current: Status, target: Status) -> None:
        super().__init__(f"a job that is {current} cannot become {target}")


class NotAllowed(Exception):
    """A move that MOVES lists, made by a role it does not allow."""


def check_move(current: Status, target: Status, role: Role) -> None:
    """Refuse a move that is not allowed: WrongMove(current, target) when MOVES has no entry for (current, target),
    and NotAllowed when it has one and `role` is not in it. A move that exists says nothing secret, so the first
    question is whether it exists at all, for everybody; the second is who may make it."""
    allowed = MOVES.get((current, target))
    if allowed is None:
        raise WrongMove(current, target)
    if role not in allowed:
        raise NotAllowed


def as_status(value: str) -> Status:
    """The column's text as a Status. The CHECK rule means the database holds nothing else."""
    for status_ in STATUSES:
        if value == status_:
            return status_
    raise ValueError(f"unknown status {value!r}")


async def move_job(session: AsyncSession, job_id: str, move: Move, role: Role) -> Job | None:
    """Move the job to move.status for a caller with `role`, in one transaction, and give back the job as it is now;
    None when no job has this id.

    Inside `async with session.begin():` read the record by its number, check_move from its status, then set the
    status. Assigning sets assigned_to to move.engineer; going back to "reported" clears it; starting and finishing
    keep it. An error raised in the block rolls the transaction back, so a refused move changes nothing.
    """
    async with session.begin():
        record = await session.get(JobRecord, job_number(job_id))
        if record is None:
            return None
        check_move(as_status(record.status), move.status, role)
        record.status = move.status
        if move.status == "assigned":
            record.assigned_to = move.engineer
        elif move.status == "reported":
            record.assigned_to = None
    return as_job(record)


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


# The service: settings, dependencies, endpoints and the app, as in Module 5, with a database where the store was.

# The longest /ready waits for the database, in seconds: a probe that hangs is worse than one that says no.
READY_TIMEOUT = 1.0
# The words of the 503 Service Unavailable answer when the database cannot be used.
DATABASE_DOWN = "the service could not use its database"
# The header that makes a report safe to repeat, and what a key must look like: 8 to 64 letters, digits or "-",
# such as a UUID, f68aba57-e8b0-422a-8e5a-f227ea49df54 (step 4.5).
KEY_FOR_REPEATS = "Idempotency-Key"
PLAIN_KEY = r"^[A-Za-z0-9-]{8,64}$"
# The problem in the 422 Unprocessable Content answer when a key comes back with a different report.
KEY_REUSED = "was sent before with a different report"
# The words of the 403 Forbidden answer: the caller's key is right, and its role may not make this move.
ONLY_THE_MANAGER = "only the duty manager can make this move"


class Queue(BaseModel):
    """The answer to GET /jobs: every open job, in the order the duty manager deals with them."""

    jobs: list[Job]


class OnShift(BaseModel):
    """The answer to GET /on-shift/{day}: the engineers on shift that day."""

    day: date
    engineers: list[str]


class Settings(BaseSettings):
    """What the service needs to start, from environment variables named ACME_<FIELD> or from .env (step 2.3)."""

    model_config = SettingsConfigDict(env_prefix="ACME_", extra="ignore", hide_input_in_errors=True)

    # The keys that callers send in X-API-Key, one for each role. At least 16 characters, so they cannot be guessed.
    staff_api_key: SecretStr = Field(min_length=16)
    manager_api_key: SecretStr = Field(min_length=16)
    # The key that the rota system gives this service.
    rota_api_key: SecretStr = Field(min_length=1)
    # Where the jobs live. The default is a file next to where the service starts; a team sets its own.
    database_url: str = DATABASE_URL

    @model_validator(mode="after")
    def keys_differ(self) -> "Settings":
        # With one key for both, every member of staff could act as the duty manager.
        if self.staff_api_key.get_secret_value() == self.manager_api_key.get_secret_value():
            raise ValueError("the staff key and the manager key must differ")
        return self


def load_settings() -> Settings:
    """The settings from the environment and .env, or a stop at start-up that names each problem, never a value."""
    try:
        return Settings(_env_file=".env")
    except ValidationError as error:
        names = sorted(
            {f"ACME_{str(detail['loc'][0]).upper()}" for detail in error.errors(include_input=False) if detail["loc"]}
        )
        if not names:
            names = ["ACME_STAFF_API_KEY and ACME_MANAGER_API_KEY to two different keys"]
        raise SystemExit(f"The service cannot start: set {', '.join(names)} (step 2.3)") from None


# The dependencies. Each endpoint names what it needs, and a test replaces any of them with app.dependency_overrides.
# The session factory, the settings and the rota client are made at start-up, in the lifespan.


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    return sessions


def get_rota(request: Request) -> RotaService:
    rota: RotaService = request.app.state.rota
    return rota


def get_now() -> datetime:
    """The time now, in UTC. A test replaces it with a fixed time."""
    return datetime.now(UTC)


async def get_session(
    sessions: Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)],
) -> AsyncIterator[AsyncSession]:
    """One session for one request: open it from `sessions` with `async with`, and yield it. Code after the yield
    runs once the endpoint is done, so the `async with` closes the session, and hands its connection back to the
    engine's pool, at the end of every request, whether it succeeded or not."""
    async with sessions() as session:
        yield session


Session = Annotated[AsyncSession, Depends(get_session)]

# The key check, as in step 5.2, now with two keys: the key a caller sends says which role it has.
API_KEY = APIKeyHeader(name=KEY_HEADER, auto_error=False, description="The key that acme-hotels gives each role.")


async def caller_role(
    key: Annotated[str | None, Security(API_KEY)], settings: Annotated[Settings, Depends(get_settings)]
) -> Role:
    """The role of the caller whose X-API-Key header is `key`: "manager" for settings.manager_api_key, "staff" for
    settings.staff_api_key, and otherwise 401 Unauthorized with the detail NO_KEY and WWW-Authenticate: APIKey.

    Compare the key with both keys, as bytes with secrets.compare_digest, every time, and only then decide: stopping
    at the first match would make a manager's request quicker than a member of staff's, and the time would tell an
    attacker something about which key they hold.
    """
    # A missing key is compared as empty bytes, which never match: both keys have at least 16 characters.
    sent = (key or "").encode()
    is_manager = secrets.compare_digest(sent, settings.manager_api_key.get_secret_value().encode())
    is_staff = secrets.compare_digest(sent, settings.staff_api_key.get_secret_value().encode())
    if is_manager:
        return "manager"
    if is_staff:
        return "staff"
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=NO_KEY, headers={"WWW-Authenticate": "APIKey"})


Caller = Annotated[Role, Depends(caller_role)]

# Every endpoint on this router needs one of the two keys. FastAPI runs caller_role once per request, even when an
# endpoint names it again to read the role.
router = APIRouter(dependencies=[Security(caller_role)])


@router.post(
    "/reports",
    status_code=status.HTTP_201_CREATED,
    response_model=Job,
    responses={422: {"description": "The report is not valid, or its Idempotency-Key came with another report"}},
)
async def report_a_problem(
    report: Report,
    response: Response,
    session: Session,
    now: Annotated[datetime, Depends(get_now)],
    idempotency_key: Annotated[str | None, Header(alias=KEY_FOR_REPEATS, pattern=PLAIN_KEY)] = None,
) -> Job | JSONResponse:
    """Record a report with record_report. A new job and a repeat get the same kind of answer: 201 Created, the job
    as it is now (a repeat after a move shows the move), and its Location, since a caller that repeats a request
    because the first answer was lost needs that job. Log
    "job_reported" for a new job and "report_repeated" for a repeat, each with the job's id only. KeyReused is 422
    Unprocessable Content, from web.unprocessable, with one error: the field KEY_FOR_REPEATS and the problem
    KEY_REUSED."""
    try:
        job, made = await record_report(session, report, idempotency_key, now)
    except KeyReused:
        return unprocessable([{"field": KEY_FOR_REPEATS, "problem": KEY_REUSED}])
    response.headers["Location"] = f"/jobs/{job.id}"
    if made:
        log.info("job_reported", job=job.id, room=job.room, urgency=job.urgency)
    else:
        log.info("report_repeated", job=job.id)
    return job


@router.get("/jobs/{job_id}", response_model=Job, responses={404: {"description": "No job has this id"}})
async def get_job(job_id: Annotated[str, Path(pattern=JOB_ID)], session: Session) -> Job:
    """One job, by its id, with find_job; HTTPException 404 Not Found with the detail NO_SUCH_JOB when there is none."""
    job = await find_job(session, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_SUCH_JOB)
    return job


@router.patch(
    "/jobs/{job_id}",
    response_model=Job,
    responses={
        403: {"description": "Only the duty manager can make this move"},
        404: {"description": "No job has this id"},
        409: {"description": "A job with this status cannot make this move"},
    },
)
async def change_status(
    job_id: Annotated[str, Path(pattern=JOB_ID)], move: Move, session: Session, role: Caller
) -> Job:
    """Move a job with move_job, and answer the job as it is now. No job is 404 Not Found with NO_SUCH_JOB.
    WrongMove is 409 Conflict, with the WrongMove's words as the detail: the job's state does not allow the move.
    NotAllowed is 403 Forbidden with ONLY_THE_MANAGER: the key is right, and its role may not do this. Log "job_moved"
    with the job's id, the status it has now and the caller's role, never the engineer's name."""
    try:
        job = await move_job(session, job_id, move, role)
    except WrongMove as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from None
    except NotAllowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=ONLY_THE_MANAGER) from None
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_SUCH_JOB)
    log.info("job_moved", job=job.id, status=job.status, role=role)
    return job


@router.get("/jobs", response_model=Queue)
async def queue(session: Session) -> Queue:
    """Every open job (open_jobs, oldest first), sorted by place_in_queue(job.urgency, job.guest_in_room). sorted()
    keeps equal places in the order they come, so jobs with the same place stay oldest first."""
    jobs = await open_jobs(session)
    return Queue(jobs=sorted(jobs, key=lambda job: place_in_queue(job.urgency, job.guest_in_room)))


@router.get(
    "/on-shift/{day}",
    response_model=OnShift,
    responses={503: {"description": "The rota system could not answer; the detail says why"}},
)
async def on_shift(day: date, rota: Annotated[RotaService, Depends(get_rota)]) -> OnShift:
    """The engineers on shift on `day`, from the rota system, or 503 Service Unavailable with the reason (step 5.2)."""
    try:
        engineers = await rota.engineers(day)
    except RotaError as error:
        log.warning("rota_failed", reason=str(error))
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from None
    return OnShift(day=day, engineers=engineers)


async def database_failed(request: Request, error: Exception) -> JSONResponse:
    """The database could not be used: it cannot be opened, it is locked for too long, or a table is missing. Answer
    503 Service Unavailable with {"detail": DATABASE_DOWN}, which tells the caller to try again later, and log the
    error's type only: a database's message can quote the SQL and the values in it."""
    log.warning("database_failed", error=type(error).__name__)
    return JSONResponse(
        {"detail": DATABASE_DOWN}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE, headers=request_id_header()
    )


async def database_ready(sessions: async_sessionmaker[AsyncSession], timeout: float = READY_TIMEOUT) -> bool:
    """True when a session from `sessions` can read the jobs table within `timeout` seconds, and False otherwise.

    Inside `async with asyncio.timeout(timeout):`, open a session and run select(JobRecord.number).limit(1): it reads
    at most one row, so it is cheap, and it fails when the file cannot be opened or has no jobs table, as a database
    that nobody has migrated has not. Catch SQLAlchemyError and TimeoutError and give False; let any other error out.
    The timeout stops our wait, not the query: aiosqlite's thread for the connection keeps waiting on a locked
    database for up to SQLite's own busy timeout, 5 seconds by default, before it gives up.
    """
    try:
        async with asyncio.timeout(timeout), sessions() as session:
            await session.execute(select(JobRecord.number).limit(1))
    except (SQLAlchemyError, TimeoutError):
        return False
    return True


# The health checks need no key: whatever runs the service asks them every few seconds.
health_router = APIRouter()


@health_router.get("/health", response_model=Health)
async def health() -> Health:
    """Liveness, as in step 5.5: always 200 OK with status "ok", and it checks nothing else."""
    return Health(status="ok")


@health_router.get(
    "/ready", response_model=Health, responses={503: {"description": "Not ready, or the database cannot be used"}}
)
async def ready(request: Request, response: Response) -> Health:
    """Readiness: 200 OK with status "ready" while request.app.state.ready is true and database_ready says yes for
    request.app.state.sessions; otherwise 503 Service Unavailable with status "not ready". Check app.state.ready
    first: before start-up there is no session factory to ask."""
    if request.app.state.ready and await database_ready(request.app.state.sessions):
        return Health(status="ready")
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Health(status="not ready")


def create_app() -> FastAPI:
    """The service. At start-up (the lifespan) it reads its settings, makes the engine and the session factory for
    the database, opens one rota client and becomes ready; at shutdown it stops being ready, closes the rota client
    and disposes of the engine, which closes its connections. It never makes tables: `alembic upgrade head` does."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not structlog.is_configured():
            configure_logging()
        app.state.settings = load_settings()
        engine = make_engine(app.state.settings.database_url)
        app.state.sessions = make_sessions(engine)
        try:
            async with rota_client(app.state.settings.rota_api_key) as client:
                app.state.rota = RotaService(client, RateLimit(PER_SECOND))
                app.state.ready = True
                log.info("service_started")
                yield
                app.state.ready = False
                log.info("service_stopping")
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Acme Riverside Hotel maintenance service",
        version="0.6.5",
        lifespan=lifespan,
        exception_handlers={
            RequestValidationError: validation_failed,
            OperationalError: database_failed,
            Exception: unexpected_failure,
        },
    )
    app.state.ready = False
    app.include_router(health_router, max_body_size=MAX_BODY)
    app.include_router(router, max_body_size=MAX_BODY)
    app.middleware("http")(log_requests)
    return app


async def demo(url: str) -> None:
    """Call the service in memory on the database at `url` and print what it answers. The lifespan does not run in
    memory, so the settings and the session factory are given with app.dependency_overrides."""
    configure_logging()
    engine = make_engine(url)
    app = create_app()
    demo_settings = Settings(
        staff_api_key=SecretStr("demo-staff-0123456789"),
        manager_api_key=SecretStr("demo-manager-0123456789"),
        rota_api_key=SecretStr("demo"),
    )
    app.dependency_overrides[get_settings] = lambda: demo_settings
    app.dependency_overrides[get_sessions] = lambda: make_sessions(engine)
    transport = httpx.ASGITransport(app=app)
    headers = {KEY_HEADER: "demo-staff-0123456789"}
    manager = {KEY_HEADER: "demo-manager-0123456789"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://maintenance.acme-hotels.test", headers=headers
    ) as c:
        leak = {"room": "214", "issue": "leaking tap", "urgency": "urgent"}
        once = {KEY_FOR_REPEATS: "f68aba57-e8b0-422a-8e5a-f227ea49df54"}
        await c.post("/reports", json=leak, headers=once)
        await c.post("/reports", json=leak, headers=once)
        await c.patch("/jobs/job-0001", json={"status": "assigned", "engineer": "Robin Example"})
        await c.patch("/jobs/job-0001", json={"status": "assigned", "engineer": "Robin Example"}, headers=manager)
        await c.patch("/jobs/job-0001", json={"status": "done"})
        print((await c.get("/jobs/job-0001")).json())
    await engine.dispose()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        address = f"sqlite+aiosqlite:///{pathlib.Path(folder) / 'maintenance.db'}"
        migrate(address)
        asyncio.run(demo(address))
