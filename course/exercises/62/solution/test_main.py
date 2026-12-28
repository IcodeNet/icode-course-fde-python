"""Tests for step 6.3: the service of Module 5 on a SQLite database, with the same API, and a readiness check that
asks the database.

Every test migrates its own database file in pytest's tmp_path, as `alembic upgrade head` does, and calls the service
in memory through httpx.ASGITransport, with the settings, the session factory and the clock replaced by
app.dependency_overrides. The lifespan tests run the lifespan themselves. No test reaches the network.
"""

import asyncio
import io
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from main import (
    DATABASE_DOWN,
    KEY_HEADER,
    NO_KEY,
    NO_SUCH_JOB,
    JobRecord,
    Settings,
    configure_logging,
    create_app,
    database_ready,
    get_now,
    get_rota,
    get_sessions,
    get_settings,
    make_engine,
    make_sessions,
    migrate,
)

KEY = "spec-key-0123456789"
SETTINGS = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
NOW = datetime(2026, 12, 28, 3, 12, tzinfo=UTC)
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}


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
    """A database file with the tables of the newest migration."""
    address = f"sqlite+aiosqlite:///{path}"
    migrate(address)
    return address


def calls(url, *requests, key=KEY, engine_seen=None):
    """Send each (method, path, keyword arguments for httpx) to one new service on the database at `url`, in order.
    `engine_seen`, a list, receives the engine, to look at after the calls."""

    async def run():
        engine = make_engine(url)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        app.dependency_overrides[get_sessions] = lambda: make_sessions(engine)
        app.dependency_overrides[get_now] = lambda: NOW
        app.dependency_overrides[get_rota] = lambda: None
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        headers = {KEY_HEADER: key} if key is not None else {}
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://spec.test", headers=headers) as client:
                return [await client.request(method, path, **options) for method, path, options in requests]
        finally:
            if engine_seen is not None:
                engine_seen.append(engine.pool.checkedout())
            await engine.dispose()

    return asyncio.run(run())


def report(**changes):
    return ("POST", "/reports", {"json": {**GOOD, **changes}})


def read(path, sql):
    with closing(sqlite3.connect(path)) as connection, connection:
        return connection.execute(sql).fetchall()


# The same API as Module 5.


def test_a_report_becomes_a_job_with_201_created_and_a_location(url):
    [response] = calls(url, report(guest_in_room=True))
    assert response.status_code == 201
    assert response.headers["Location"] == "/jobs/job-0001"
    assert response.json() == {
        "id": "job-0001",
        "status": "reported",
        "room": "214",
        "issue": "leaking tap in the bathroom",
        "urgency": "urgent",
        "guest_in_room": True,
    }


def test_a_job_is_read_back_by_its_id(url):
    made, found = calls(url, report(), ("GET", "/jobs/job-0001", {}))
    assert found.status_code == 200
    assert found.json() == made.json()


def test_a_job_that_does_not_exist_is_404_not_found(url):
    [response] = calls(url, ("GET", "/jobs/job-0042", {}))
    assert (response.status_code, response.json()) == (404, {"detail": NO_SUCH_JOB})


@pytest.mark.parametrize(
    "job_id",
    [f"job-{2**63}", "job-" + "9" * 4301],
    ids=["one-more-than-sqlite-stores", "too-long-for-int"],
)
def test_a_job_id_too_large_for_sqlite_is_404_not_found_not_a_500(url, job_id):
    [response] = calls(url, ("GET", f"/jobs/{job_id}", {}))
    assert (response.status_code, response.json()) == (404, {"detail": NO_SUCH_JOB})


def test_a_bad_report_is_422_with_the_safe_words_of_module_5(url, path):
    [response] = calls(url, report(room="999", urgency="soon"))
    assert response.status_code == 422
    assert response.json() == {
        "errors": [
            {"field": "room", "problem": "is not on the hotel's room list"},
            {"field": "urgency", "problem": "must be one of 'low', 'normal' or 'urgent'"},
        ]
    }
    assert read(path, "SELECT COUNT(*) FROM jobs") == [(0,)]


def test_a_request_with_no_key_is_401_unauthorized(url):
    [response] = calls(url, report(), key=None)
    assert (response.status_code, response.json()) == (401, {"detail": NO_KEY})


def test_the_queue_is_in_the_duty_managers_order(url):
    kinds = [(urgency, guest) for urgency in ("low", "normal", "urgent") for guest in (False, True)]
    *_, response = calls(
        url, *(report(urgency=urgency, guest_in_room=guest) for urgency, guest in kinds), ("GET", "/jobs", {})
    )
    assert [(job["urgency"], job["guest_in_room"]) for job in response.json()["jobs"]] == [
        ("urgent", True),
        ("urgent", False),
        ("normal", True),
        ("normal", False),
        ("low", True),
        ("low", False),
    ]


def test_the_order_they_were_reported_holds_past_job_9999(url, path):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "INSERT INTO jobs (number, room, issue, urgency, guest_in_room, status, reported_at)"
            " VALUES (9999, '312', 'wardrobe door off its hinge', 'urgent', 0, 'reported', '2026-12-28 01:00:00')"
        )
    made, response = calls(url, report(), ("GET", "/jobs", {}))
    assert made.json()["id"] == "job-10000"
    assert [job["id"] for job in response.json()["jobs"]] == ["job-9999", "job-10000"]


def test_the_endpoints_are_the_same_as_in_module_5(url):
    [response] = calls(url, ("GET", "/openapi.json", {}), key=None)
    assert sorted(response.json()["paths"]) == [
        "/health",
        "/jobs",
        "/jobs/{job_id}",
        "/on-shift/{day}",
        "/ready",
        "/reports",
    ]


# What the database adds.


def test_jobs_outlive_the_service_and_their_numbers_carry_on(url):
    calls(url, report(), report(room="312"))
    made, found = calls(url, report(room="101"), ("GET", "/jobs/job-0002", {}))
    assert made.json()["id"] == "job-0003"
    assert found.json()["room"] == "312"


def test_the_job_is_reported_at_the_time_the_clock_gives(url, path):
    calls(url, report())
    assert read(path, "SELECT reported_at FROM jobs") == [("2026-12-28 03:12:00.000000",)]


def test_every_request_hands_its_connection_back(url):
    # A session that is never closed keeps its connection out of the pool, and the pool runs dry under load.
    seen = []
    calls(
        url,
        report(),
        ("GET", "/jobs/job-0001", {}),
        ("GET", "/jobs", {}),
        ("GET", "/jobs/job-0042", {}),
        engine_seen=seen,
    )
    assert seen == [0]


def test_a_database_that_cannot_be_used_is_503_with_safe_words(tmp_path, lines):
    broken = f"sqlite+aiosqlite:///{tmp_path / 'no-such-folder' / 'maintenance.db'}"
    [response] = calls(broken, report())
    assert (response.status_code, response.json()) == (503, {"detail": DATABASE_DOWN})
    logged = lines()
    assert [(line["event"], line.get("error")) for line in logged] == [
        ("database_failed", "OperationalError"),
        ("request", None),
    ]
    assert logged[1]["status"] == 503
    assert "no-such-folder" not in json.dumps(logged)


# Readiness.


def ready_for(url, timeout=1.0):
    async def run():
        engine = make_engine(url)
        try:
            return await database_ready(make_sessions(engine), timeout)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_a_migrated_database_is_ready(url):
    assert ready_for(url) is True


def test_a_database_nobody_has_migrated_is_not_ready(tmp_path):
    assert ready_for(f"sqlite+aiosqlite:///{tmp_path / 'empty.db'}") is False


def test_a_database_that_cannot_be_opened_is_not_ready(tmp_path):
    assert ready_for(f"sqlite+aiosqlite:///{tmp_path / 'no-such-folder' / 'maintenance.db'}") is False


def test_a_database_locked_for_longer_than_the_timeout_is_not_ready(url, path):
    # Another program holds the whole database. SQLite waits up to 5 seconds for it, longer than the probe may.
    holder = sqlite3.connect(path, check_same_thread=False)
    holder.execute("BEGIN EXCLUSIVE")

    async def run():
        asyncio.get_running_loop().call_later(0.5, holder.rollback)
        engine = make_engine(url)
        try:
            started = asyncio.get_running_loop().time()
            answer = await database_ready(make_sessions(engine), timeout=0.1)
            return answer, asyncio.get_running_loop().time() - started
        finally:
            await engine.dispose()

    try:
        answer, took = asyncio.run(run())
    finally:
        holder.close()
    assert answer is False
    assert took < 3


def lifespan_answers(monkeypatch, tmp_path, url, during=None):
    """The status of GET /ready before, during and after the lifespan, with ACME_DATABASE_URL set to `url`.
    `during(path)`, when given, runs while the service runs, between two readiness checks."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ACME_SERVICE_API_KEY", KEY)
    monkeypatch.setenv("ACME_ROTA_API_KEY", "rota-spec-key")
    monkeypatch.setenv("ACME_DATABASE_URL", url)
    app = create_app()

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://spec.test") as client:
            answers = [(await client.get("/ready")).status_code]
            async with app.router.lifespan_context(app):
                answers.append((await client.get("/ready")).status_code)
                if during is not None:
                    during()
                    answers.append((await client.get("/ready")).status_code)
            answers.append((await client.get("/ready")).status_code)
            return answers

    return asyncio.run(run())


def test_ready_follows_the_lifespan_and_the_database(monkeypatch, tmp_path, url):
    assert lifespan_answers(monkeypatch, tmp_path, url) == [503, 200, 503]


def test_ready_turns_false_when_the_database_loses_its_table(monkeypatch, tmp_path, url, path):
    def drop():
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("DROP TABLE jobs")

    assert lifespan_answers(monkeypatch, tmp_path, url, during=drop) == [503, 200, 503, 503]


def test_the_service_never_makes_its_own_tables(monkeypatch, tmp_path):
    # Tables come from `alembic upgrade head`. A service that made them at start-up would skip the migrations'
    # history, and the next migration would fail on that database.
    empty = tmp_path / "empty.db"
    assert lifespan_answers(monkeypatch, tmp_path, f"sqlite+aiosqlite:///{empty}") == [503, 503, 503]
    assert read(empty, "SELECT name FROM sqlite_master WHERE type = 'table'") == []


def test_the_database_tests_read_back_what_was_written(url):
    async def count():
        engine = make_engine(url)
        async with make_sessions(engine)() as session:
            numbers = list(await session.scalars(select(JobRecord.number)))
        await engine.dispose()
        return numbers

    calls(url, report(), report())
    assert asyncio.run(count()) == [1, 2]
