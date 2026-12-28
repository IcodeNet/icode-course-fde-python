"""Tests for step 6.1: job records in SQLite, through SQLAlchemy 2 in async mode.

Every test makes its own database file in pytest's tmp_path, a new empty folder for each test, so no test sees
another's jobs. No test reaches the network.
"""

import asyncio
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, StatementError

from main import (
    JobRecord,
    Report,
    add_jobs,
    create_tables,
    find_job,
    make_engine,
    make_sessions,
    open_jobs,
)

NOW = datetime(2026, 12, 28, 3, 12, tzinfo=UTC)
LEAK = Report(room="214", issue="leaking tap in the bathroom", urgency="urgent", guest_in_room=True)
HINGE = Report(room="312", issue="wardrobe door off its hinge", urgency="low")
LIGHT = Report(room="101", issue="bedside light flickers", urgency="normal")


@pytest.fixture
def url(tmp_path):
    """The address of a new, empty database file for this test, with its tables made."""
    address = f"sqlite+aiosqlite:///{tmp_path / 'maintenance.db'}"

    async def prepare():
        engine = make_engine(address)
        await create_tables(engine)
        await engine.dispose()

    asyncio.run(prepare())
    return address


def with_session(url, work):
    """Run `work(session)` in a session of a new engine on `url`, then close the engine, as a process would end."""

    async def run():
        engine = make_engine(url)
        try:
            async with make_sessions(engine)() as session:
                return await work(session)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def add(url, *reports, now=NOW):
    return with_session(url, lambda session: add_jobs(session, list(reports), now))


def test_add_jobs_gives_each_report_a_job_in_order(url):
    made = add(url, LEAK, HINGE)
    assert [job.model_dump() for job in made] == [
        {
            "id": "job-0001",
            "status": "reported",
            "room": "214",
            "issue": "leaking tap in the bathroom",
            "urgency": "urgent",
            "guest_in_room": True,
        },
        {
            "id": "job-0002",
            "status": "reported",
            "room": "312",
            "issue": "wardrobe door off its hinge",
            "urgency": "low",
            "guest_in_room": False,
        },
    ]


def test_a_job_outlives_the_engine_that_made_it(url):
    add(url, LEAK)
    found = with_session(url, lambda session: find_job(session, "job-0001"))
    assert found is not None
    assert (found.id, found.room, found.urgency) == ("job-0001", "214", "urgent")


def test_job_numbers_carry_on_after_a_restart(url):
    # The in-memory store of Module 5 starts again at job-0001 after every restart; the database never does.
    add(url, LEAK, HINGE)
    [third] = add(url, LIGHT)
    assert third.id == "job-0003"


def test_find_job_gives_none_for_a_job_that_does_not_exist(url):
    add(url, LEAK)
    assert with_session(url, lambda session: find_job(session, "job-0042")) is None


@pytest.mark.parametrize(
    "job_id",
    [f"job-{2**63}", "job-" + "9" * 4301],
    ids=["one-more-than-sqlite-stores", "too-long-for-int"],
)
def test_find_job_gives_none_for_a_number_too_large_for_sqlite(url, job_id):
    # SQLite stores whole numbers up to 2**63 - 1, and int() refuses more than 4,300 digits.
    add(url, LEAK)
    try:
        found = with_session(url, lambda session: find_job(session, job_id))
    except (OverflowError, ValueError) as error:
        pytest.fail(f"an id that names no job must give None, not {type(error).__name__}")
    assert found is None


def test_add_jobs_saves_every_job_or_none(url):
    # model_construct skips validation, as a bug in our own code might. The database's own rule refuses "panic", and
    # the two good reports in the same transaction are not saved either.
    broken = Report.model_construct(room="215", issue="no hot water", urgency="panic", guest_in_room=False)
    with pytest.raises(IntegrityError):
        add(url, LEAK, HINGE, broken)
    assert with_session(url, open_jobs) == []
    [job] = add(url, LIGHT)
    assert job.room == "101"


def test_the_values_of_a_record_stay_readable_after_the_commit(url):
    # With expire_on_commit=True, the default, reading record.room after the commit would have to load it again, and
    # in async mode that raises MissingGreenlet.
    async def work(session):
        record = JobRecord(room="214", issue="leaking tap", urgency="urgent", guest_in_room=False, reported_at=NOW)
        session.add(record)
        await session.commit()
        return record.room, record.number

    assert with_session(url, work) == ("214", 1)


def test_open_jobs_leaves_done_jobs_out_and_keeps_the_oldest_first(url):
    add(url, LEAK, HINGE, LIGHT)

    async def finish_the_second(session):
        record = await session.get(JobRecord, 2)
        record.status = "done"
        await session.commit()
        return await open_jobs(session)

    assert [job.id for job in with_session(url, finish_the_second)] == ["job-0001", "job-0003"]


def test_the_database_refuses_a_status_it_does_not_know(url):
    async def work(session):
        session.add(JobRecord(room="214", issue="leak", urgency="urgent", guest_in_room=False, reported_at=NOW))
        await session.commit()
        await session.execute(text("UPDATE jobs SET status = 'lost' WHERE number = 1"))

    with pytest.raises(IntegrityError):
        with_session(url, work)


def test_every_connection_checks_foreign_keys(url):
    async def work(session):
        return (await session.execute(text("PRAGMA foreign_keys"))).scalar_one()

    assert with_session(url, work) == 1


def test_a_time_comes_back_as_the_same_moment_in_utc(url):
    # 04:12 at UTC+1 is 03:12 UTC. SQLite keeps no time zone, so the column type converts on the way in and out.
    add(url, LEAK, now=datetime(2026, 12, 28, 4, 12, tzinfo=timezone(timedelta(hours=1))))

    async def work(session):
        return (await session.scalars(select(JobRecord.reported_at))).one()

    stored = with_session(url, work)
    assert stored == NOW
    assert stored.tzinfo is UTC


def test_a_time_with_no_time_zone_is_refused(url):
    with pytest.raises(StatementError, match="must carry its time zone"):
        add(url, LEAK, now=datetime(2026, 12, 28, 3, 12))
