"""Tests for step 6.4: a report sent again with the same Idempotency-Key makes one job, even when the copies arrive at
the same moment.

Every test migrates its own database file in pytest's tmp_path and calls the service in memory through
httpx.ASGITransport, with the settings, the session factory and the clock replaced. No test reaches the network.
"""

import asyncio
import io
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError

from main import (
    KEY_FOR_REPEATS,
    KEY_HEADER,
    KEY_REUSED,
    Report,
    Settings,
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
    record_report,
    report_hash,
)
from web import PATTERNS

KEY = "spec-key-0123456789"
SETTINGS = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
NOW = datetime(2026, 12, 28, 3, 12, tzinfo=UTC)
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
ONCE = "f68aba57-e8b0-422a-8e5a-f227ea49df54"
OTHER = "0b7e4c1d-5a8f-4f62-9d3e-2c6b1a9e8f70"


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


def service(url, work):
    """Run `work(client)` against one new service on the database at `url`, in memory."""

    async def run():
        engine = make_engine(url)
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        app.dependency_overrides[get_sessions] = lambda: make_sessions(engine)
        app.dependency_overrides[get_now] = lambda: NOW
        app.dependency_overrides[get_rota] = lambda: None
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        headers = {KEY_HEADER: KEY}
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://spec.test", headers=headers) as client:
                return await work(client)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def send(url, *reports):
    """POST each (body, Idempotency-Key or None) in order, and return the answers."""

    async def work(client):
        answers = []
        for body, key in reports:
            headers = {KEY_FOR_REPEATS: key} if key is not None else {}
            answers.append(await client.post("/reports", json=body, headers=headers))
        return answers

    return service(url, work)


def rows(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        return connection.execute("SELECT number, idempotency_key, report_hash FROM jobs ORDER BY number").fetchall()


def test_a_report_with_a_key_is_201_and_the_job_keeps_the_key(url, path):
    [response] = send(url, (GOOD, ONCE))
    assert response.status_code == 201
    assert response.json()["id"] == "job-0001"
    [(number, key, fingerprint)] = rows(path)
    assert (number, key) == (1, ONCE)
    assert re.fullmatch(r"[0-9a-f]{64}", fingerprint)


def test_the_same_report_sent_again_gets_the_first_answer_and_makes_no_second_job(url, path, lines):
    first, again = send(url, (GOOD, ONCE), (GOOD, ONCE))
    assert (again.status_code, again.json(), again.headers["Location"]) == (
        first.status_code,
        first.json(),
        first.headers["Location"],
    )
    assert len(rows(path)) == 1
    events = [(line["event"], line.get("job")) for line in lines() if line["event"] != "request"]
    assert events == [("job_reported", "job-0001"), ("report_repeated", "job-0001")]


def test_copies_that_the_rules_tidy_are_the_same_report(url, path):
    tidied = {"room": "214", "issue": "  leaking tap in the bathroom ", "urgency": "URGENT", "guest_in_room": False}
    first, again = send(url, (GOOD, ONCE), (tidied, ONCE))
    assert (first.status_code, again.status_code) == (201, 201)
    assert again.json()["id"] == first.json()["id"]
    assert len(rows(path)) == 1


def test_a_key_sent_again_with_a_different_report_is_422(url, path):
    first, other = send(url, (GOOD, ONCE), ({**GOOD, "room": "215"}, ONCE))
    assert first.status_code == 201
    assert (other.status_code, other.json()) == (422, {"errors": [{"field": KEY_FOR_REPEATS, "problem": KEY_REUSED}]})
    assert len(rows(path)) == 1


def test_reports_without_a_key_always_make_new_jobs(url, path):
    first, second = send(url, (GOOD, None), (GOOD, None))
    assert [first.json()["id"], second.json()["id"]] == ["job-0001", "job-0002"]
    assert rows(path)[0][1:] == (None, None)


def test_two_keys_make_two_jobs(url, path):
    first, second = send(url, (GOOD, ONCE), (GOOD, OTHER))
    assert [first.json()["id"], second.json()["id"]] == ["job-0001", "job-0002"]


@pytest.mark.parametrize("key", ["short", "has a space", "x" * 65], ids=["short", "space", "long"])
def test_a_key_that_is_not_plain_is_422_and_never_repeated(url, path, key):
    [response] = send(url, (GOOD, key))
    assert response.status_code == 422
    assert response.json() == {"errors": [{"field": KEY_FOR_REPEATS, "problem": PATTERNS[KEY_FOR_REPEATS]}]}
    assert rows(path) == []


def test_five_copies_at_the_same_moment_make_one_job(url, path):
    # The tablet app retries fast on a poor connection. Every copy is in flight at once, so two can both find no job
    # with the key, and only the unique index decides which insert wins.
    async def work(client):
        copies = [client.post("/reports", json=GOOD, headers={KEY_FOR_REPEATS: ONCE}) for _ in range(5)]
        return await asyncio.gather(*copies)

    answers = service(url, work)
    assert [answer.status_code for answer in answers] == [201] * 5
    assert {answer.json()["id"] for answer in answers} == {"job-0001"}
    assert len(rows(path)) == 1


def in_session(url, work):
    async def run():
        engine = make_engine(url)
        try:
            async with make_sessions(engine)() as session:
                return await work(session)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_record_report_says_whether_it_made_the_job(url):
    report = Report.model_validate(GOOD)

    async def work(session):
        first = await record_report(session, report, ONCE, NOW)
        again = await record_report(session, report, ONCE, NOW)
        return first, again

    (job, made), (same, made_again) = in_session(url, work)
    assert (made, made_again) == (True, False)
    assert same == job


def test_an_integrity_error_about_something_else_is_raised_again(url, path):
    # The CHECK rule refuses "panic". No job has the key, so this is not a repeat, and the error must not be hidden.
    broken = Report.model_construct(room="214", issue="leaking tap", urgency="panic", guest_in_room=False)

    async def work(session):
        return await record_report(session, broken, ONCE, NOW)

    with pytest.raises(IntegrityError):
        in_session(url, work)
    assert rows(path) == []


def test_the_fingerprint_is_taken_after_the_rules_tidy_the_report():
    tidy = Report.model_validate(GOOD)
    shouted = Report.model_validate({**GOOD, "urgency": "  Urgent "})
    guest = Report.model_validate({**GOOD, "guest_in_room": True})
    assert re.fullmatch(r"[0-9a-f]{64}", report_hash(tidy))
    assert report_hash(shouted) == report_hash(tidy) != report_hash(guest)


def test_the_header_is_in_the_openapi_description(url):
    async def work(client):
        return await client.get("/openapi.json")

    parameters = service(url, work).json()["paths"]["/reports"]["post"]["parameters"]
    assert [(parameter["name"], parameter["in"], parameter["required"]) for parameter in parameters] == [
        (KEY_FOR_REPEATS, "header", False)
    ]


def test_the_migrations_match_the_models_both_ways(url, path):
    assert asyncio.run(drift(url)) == []
    migrate(url, to="base")
    with closing(sqlite3.connect(path)) as connection, connection:
        assert connection.execute("SELECT name FROM sqlite_master WHERE name = 'jobs'").fetchall() == []
    migrate(url)
    assert asyncio.run(drift(url)) == []
