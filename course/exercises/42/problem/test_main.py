"""Tests for step 4.2: async calls to the rota system, a week at once, with a cap on how many are in flight.

Every test uses a fake rota system built with httpx.MockTransport: none reaches the network. The fake hands control
back to the event loop with asyncio.sleep(0), which lets the other calls run and takes no time at all.
"""

import asyncio
import inspect
from datetime import date

import httpx
import pytest
from pydantic import SecretStr

from main import (
    AT_ONCE,
    FAILED,
    NOT_A_ROTA,
    TIMED_OUT,
    RotaError,
    engineers_on_shift,
    rota_client,
    week_of_engineers,
)

MONDAY = date(2026, 12, 28)
WEEK_DAYS = [date(2026, 12, 28 + n) for n in range(4)] + [date(2027, 1, 1 + n) for n in range(3)]


class FakeRota:
    """A fake rota system that counts how many calls are in flight at once. Robin works every day."""

    def __init__(self, fails_on=None, failure=None):
        self.fails_on = fails_on
        self.failure = failure or (lambda request: httpx.Response(503))
        self.days = []
        self.in_flight = 0
        self.peak = 0

    async def __call__(self, request):
        day = request.url.params["day"]
        self.days.append(day)
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        for _ in range(3):
            await asyncio.sleep(0)
        self.in_flight -= 1
        if day == self.fails_on:
            return self.failure(request)
        return httpx.Response(200, json={"day": day, "on_shift": [{"name": "Robin", "role": "engineer"}]})


async def week(fake, **options):
    async with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(fake)) as client:
        return await week_of_engineers(client, MONDAY, **options)


async def one_day(handler, day=MONDAY):
    async with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(handler)) as client:
        return await engineers_on_shift(client, day)


# engineers_on_shift, async.


def test_engineers_on_shift_is_a_coroutine_function():
    assert inspect.iscoroutinefunction(engineers_on_shift)
    assert inspect.iscoroutinefunction(week_of_engineers)


def test_one_day_names_the_engineers_and_sends_the_key():
    seen = []

    async def fake(request):
        seen.append(request)
        on_shift = [{"name": "Robin", "role": "engineer"}, {"name": "Sam", "role": "duty manager"}]
        return httpx.Response(200, json={"day": "2026-12-28", "on_shift": on_shift})

    assert asyncio.run(one_day(fake)) == ["Robin"]
    assert [(r.method, r.url.path, r.url.params["day"]) for r in seen] == [("GET", "/shifts", "2026-12-28")]
    assert seen[0].headers["Authorization"] == "Bearer spec-key"


@pytest.mark.parametrize(
    ("handler", "reason", "safe"),
    [
        (lambda request: httpx.Response(503), FAILED, False),
        (lambda request: httpx.Response(200, content=b"<html></html>"), NOT_A_ROTA, False),
        (lambda request: httpx.Response(200, json={"day": "2026-12-27", "on_shift": []}), NOT_A_ROTA, False),
    ],
    ids=["503-service-unavailable", "html", "another-day"],
)
def test_one_day_that_fails_is_a_rota_error(handler, reason, safe):
    with pytest.raises(RotaError) as error:
        asyncio.run(one_day(handler))
    assert (str(error.value), error.value.safe_to_retry) == (reason, safe)


def test_a_timeout_is_a_rota_error_that_is_safe_to_retry():
    def fake(request):
        raise httpx.ReadTimeout("spec", request=request)

    with pytest.raises(RotaError) as error:
        asyncio.run(one_day(fake))
    assert (str(error.value), error.value.safe_to_retry) == (TIMED_OUT, True)


# week_of_engineers: seven days at once, never more than at_once in flight.


def test_a_week_is_seven_days_in_order():
    fake = FakeRota()
    assert asyncio.run(week(fake)) == {day: ["Robin"] for day in WEEK_DAYS}
    assert list(asyncio.run(week(FakeRota()))) == WEEK_DAYS
    assert sorted(fake.days) == [day.isoformat() for day in WEEK_DAYS]


@pytest.mark.parametrize("at_once", [1, 2, 3, AT_ONCE, 7])
def test_never_more_than_at_once_calls_are_in_flight(at_once):
    fake = FakeRota()
    asyncio.run(week(fake, at_once=at_once))
    assert fake.peak == at_once
    assert fake.in_flight == 0


def test_the_default_cap_is_at_once():
    fake = FakeRota()
    asyncio.run(week(fake))
    assert fake.peak == AT_ONCE == 4


@pytest.mark.parametrize("at_once", [0, -1])
def test_a_cap_below_one_is_an_error(at_once):
    with pytest.raises(ValueError):
        # A semaphore with no places would wait for ever: wait_for stops the test after a second instead.
        asyncio.run(asyncio.wait_for(week(FakeRota(), at_once=at_once), 1))


def test_a_day_that_fails_raises_its_rota_error_not_a_group():
    with pytest.raises(RotaError) as error:
        asyncio.run(week(FakeRota(fails_on="2026-12-30")))
    assert str(error.value) == FAILED
    assert type(error.value) is RotaError


def test_after_a_failure_the_calls_still_waiting_are_never_sent():
    # One at a time: Monday, Tuesday, then Wednesday fails. Thursday may already be let in when Wednesday frees its
    # place, and the TaskGroup cancels the rest, so Friday to Sunday never reach the rota system. The client and the
    # event loop stay alive for a while after the failure, so a call left running (as asyncio.gather leaves it) shows.
    fake = FakeRota(fails_on="2026-12-30")

    async def fail_then_wait():
        async with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(fake)) as client:
            try:
                await week_of_engineers(client, MONDAY, at_once=1)
            except RotaError:
                for _ in range(100):
                    await asyncio.sleep(0)
                return
        raise AssertionError("week_of_engineers did not raise RotaError")

    asyncio.run(fail_then_wait())
    assert fake.days[:3] == ["2026-12-28", "2026-12-29", "2026-12-30"]
    assert len(fake.days) <= 4
