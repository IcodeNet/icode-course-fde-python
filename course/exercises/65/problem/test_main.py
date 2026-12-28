"""Tests for step 6.6: no lost updates, with a version number on every job, and an audit trail of every change.

Every test migrates its own database file in pytest's tmp_path and calls the service in memory through
httpx.ASGITransport, with the settings, the session factory and the clock replaced. No test reaches the network.
"""

import asyncio
import io
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError

from main import (
    KEY_HEADER,
    NO_SUCH_JOB,
    ONLY_THE_MANAGER,
    STALE,
    JobEvent,
    JobRecord,
    Move,
    Settings,
    StaleJob,
    configure_logging,
    create_app,
    drift,
    get_now,
    get_rota,
    get_sessions,
    get_settings,
    make_engine,
    make_sessions,
    migrate,
    move_job,
)

STAFF = "staff-key-0123456789"
MANAGER = "manager-key-0123456789"
SETTINGS = Settings(
    staff_api_key=SecretStr(STAFF), manager_api_key=SecretStr(MANAGER), rota_api_key=SecretStr("rota-spec-key")
)
START = datetime(2026, 12, 28, 3, 0, tzinfo=UTC)
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}


def assign(version, engineer="Robin Example"):
    return {"status": "assigned", "engineer": engineer, "version": version}


@pytest.fixture
def lines():
    stream = io.StringIO()
    configure_logging(stream)
    return lambda: [json.loads(line) for line in stream.getvalue().splitlines()]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "maintenance.db"


@pytest.fixture
def url(path):
    address = f"sqlite+aiosqlite:///{path}"
    migrate(address)
    return address


class Clock:
    """A clock for the service that moves on one minute each time it is read, so every event has its own time."""

    def __init__(self):
        self.reads = 0

    def __call__(self):
        self.reads += 1
        return START + timedelta(minutes=self.reads - 1)


def service(url, work):
    async def run():
        engine = make_engine(url)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        app.dependency_overrides[get_sessions] = lambda: make_sessions(engine)
        app.dependency_overrides[get_now] = Clock()
        app.dependency_overrides[get_rota] = lambda: None
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://spec.test") as client:
                return await work(client)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def calls(url, *requests):
    """Send each (method, path, key, JSON body or None) to one new service, in order."""

    async def work(client):
        answers = []
        for method, path, key, body in requests:
            options = {"json": body} if body is not None else {}
            answers.append(await client.request(method, path, headers={KEY_HEADER: key}, **options))
        return answers

    return service(url, work)


REPORT = ("POST", "/reports", STAFF, GOOD)
HISTORY = ("GET", "/jobs/job-0001/history", STAFF, None)


def move(body, key=MANAGER):
    return ("PATCH", "/jobs/job-0001", key, body)


def event_count(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        return connection.execute("SELECT COUNT(*) FROM job_events").fetchone()[0]


# Versions.


def test_a_new_job_is_version_1_and_every_move_adds_one(url):
    made, assigned, started = calls(url, REPORT, move(assign(1)), move({"status": "in_progress", "version": 2}, STAFF))
    assert [made.json()["version"], assigned.json()["version"], started.json()["version"]] == [1, 2, 3]


def test_a_move_must_say_which_version_it_read(url):
    _, response = calls(url, REPORT, move({"status": "assigned", "engineer": "Robin Example"}))
    assert (response.status_code, response.json()) == (
        422,
        {"errors": [{"field": "version", "problem": "is required"}]},
    )


def test_a_move_from_an_old_version_is_409_and_changes_nothing(url, path):
    _, first, late, found = calls(
        url, REPORT, move(assign(1)), move(assign(1, "Kit Example")), ("GET", "/jobs/job-0001", STAFF, None)
    )
    assert first.status_code == 200
    assert (late.status_code, late.json()) == (409, {"detail": STALE})
    assert (found.json()["assigned_to"], found.json()["version"]) == ("Robin Example", 2)
    assert event_count(path) == 2


def test_two_managers_assigning_at_the_same_moment_one_wins_and_one_is_told(url, path):
    async def work(client):
        await client.post("/reports", json=GOOD, headers={KEY_HEADER: STAFF})
        both = [
            client.patch("/jobs/job-0001", json=assign(1, name), headers={KEY_HEADER: MANAGER})
            for name in ("Robin Example", "Kit Example")
        ]
        return await asyncio.gather(*both)

    answers = service(url, work)
    assert sorted(answer.status_code for answer in answers) == [200, 409]
    assert event_count(path) == 2


def test_a_change_made_after_the_job_was_read_is_never_overwritten(url):
    # The first session makes the job and keeps its copy, `kept`; a second session moves it to version 2; then the
    # first moves it too. A session holds its objects weakly, so without the name `kept` the copy would be gone and
    # session.get would read version 2 again. With it, session.get gives back the old copy, which still says
    # version 1: move_job's own comparison passes, and only the WHERE version = 1 of the UPDATE can see the change.
    async def run():
        engine = make_engine(url)
        sessions = make_sessions(engine)
        try:
            async with sessions() as first, sessions() as second:
                kept = JobRecord(room="214", issue="leak", urgency="urgent", guest_in_room=False, reported_at=START)
                first.add(kept)
                await first.commit()
                await move_job(second, "job-0001", Move(**assign(1)), "manager", START)
                assert kept.version == 1, "the first session's copy is the old one"
                try:
                    await move_job(first, "job-0001", Move(**assign(1, "Kit Example")), "manager", START)
                except StaleJob:
                    return "refused"
                return "overwritten"
        finally:
            await engine.dispose()

    assert asyncio.run(run()) == "refused"


def test_the_same_engineer_assigned_again_from_an_old_copy_is_refused(url, path):
    # As above, but the first session's move changes nothing in its old copy: the job says Robin Example, and the
    # move assigns Robin Example again. SQLAlchemy writes no UPDATE for a row with no changes, so without
    # flag_modified the version check never runs and the move succeeds on a job someone else has changed.
    async def run():
        engine = make_engine(url)
        sessions = make_sessions(engine)
        try:
            async with sessions() as first, sessions() as second:
                kept = JobRecord(
                    room="214",
                    issue="leak",
                    urgency="urgent",
                    guest_in_room=False,
                    reported_at=START,
                    status="assigned",
                    assigned_to="Robin Example",
                )
                first.add(kept)
                await first.commit()
                await move_job(second, "job-0001", Move(**assign(1, "Kit Example")), "manager", START)
                assert kept.version == 1, "the first session's copy is the old one"
                try:
                    await move_job(first, "job-0001", Move(**assign(1)), "manager", START)
                except StaleJob:
                    return "refused"
                return "accepted"
        finally:
            await engine.dispose()

    assert asyncio.run(run()) == "refused"
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("SELECT assigned_to, version FROM jobs").fetchone() == ("Kit Example", 2)


# The audit trail.


def test_the_history_holds_every_change_in_order_with_its_time_and_role(url):
    *answers, history = calls(
        url,
        REPORT,
        move(assign(1)),
        move({"status": "in_progress", "version": 2}, STAFF),
        move({"status": "done", "version": 3}, STAFF),
        HISTORY,
    )
    assert [answer.status_code for answer in answers] == [201, 200, 200, 200]
    assert history.json() == {
        "job": "job-0001",
        "events": [
            {
                "at": "2026-12-28T03:00:00Z",
                "role": "staff",
                "from_status": None,
                "to_status": "reported",
                "engineer": None,
            },
            {
                "at": "2026-12-28T03:01:00Z",
                "role": "manager",
                "from_status": "reported",
                "to_status": "assigned",
                "engineer": "Robin Example",
            },
            {
                "at": "2026-12-28T03:02:00Z",
                "role": "staff",
                "from_status": "assigned",
                "to_status": "in_progress",
                "engineer": None,
            },
            {
                "at": "2026-12-28T03:03:00Z",
                "role": "staff",
                "from_status": "in_progress",
                "to_status": "done",
                "engineer": None,
            },
        ],
    }


def test_refused_moves_leave_no_trace_in_the_history(url, path):
    _, forbidden, wrong = calls(url, REPORT, move(assign(1), STAFF), move({"status": "done", "version": 1}))
    assert (forbidden.status_code, forbidden.json()) == (403, {"detail": ONLY_THE_MANAGER})
    assert wrong.status_code == 409
    assert event_count(path) == 1


def test_a_repeated_report_adds_no_event(url, path):
    async def work(client):
        headers = {KEY_HEADER: STAFF, "Idempotency-Key": "f68aba57-e8b0-422a-8e5a-f227ea49df54"}
        return [await client.post("/reports", json=GOOD, headers=headers) for _ in range(2)]

    assert [answer.status_code for answer in service(url, work)] == [201, 201]
    assert event_count(path) == 1


def test_the_history_of_a_job_that_does_not_exist_is_404(url):
    [response] = calls(url, HISTORY)
    assert (response.status_code, response.json()) == (404, {"detail": NO_SUCH_JOB})


def test_an_event_must_belong_to_a_job_that_exists(url):
    async def run():
        engine = make_engine(url)
        try:
            async with make_sessions(engine)() as session:
                session.add(JobEvent(job_number=42, at=START, role="staff", to_status="reported"))
                await session.commit()
        finally:
            await engine.dispose()

    with pytest.raises(IntegrityError):
        asyncio.run(run())


def test_the_log_gives_the_new_version_and_never_the_engineer(url, lines):
    calls(url, REPORT, move(assign(1)))
    [moved] = [line for line in lines() if line["event"] == "job_moved"]
    assert (moved["status"], moved["version"]) == ("assigned", 2)
    assert "Robin" not in json.dumps(lines())


# The migration.


def test_the_migrations_match_the_models(url):
    assert asyncio.run(drift(url)) == []


def test_jobs_made_before_migration_0004_start_at_version_1(path):
    address = f"sqlite+aiosqlite:///{path}"
    migrate(address, to="0003")
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "INSERT INTO jobs (room, issue, urgency, guest_in_room, status, reported_at)"
            " VALUES ('214', 'leaking tap', 'urgent', 0, 'reported', '2026-12-28 03:00:00')"
        )
    migrate(address)
    [found] = calls(address, ("GET", "/jobs/job-0001", STAFF, None))
    assert found.json()["version"] == 1
