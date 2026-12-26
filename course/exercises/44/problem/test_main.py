"""Tests for step 4.3: a rate limit of our own, checked with a fake clock, and the week view that goes through it.

No test waits: the limit's clock and sleep are fakes. FakeTime.sleep moves the fake clock on by the time asked, as a
real wait would, and FrozenTime.sleep only records it, as if every call arrived at the same moment.
"""

import asyncio
import time
from datetime import date

import httpx
import pytest
from pydantic import SecretStr

from main import FAILED, PER_SECOND, RateLimit, RotaError, rota_client, week_of_engineers

MONDAY = date(2026, 12, 28)


class FakeTime:
    """A clock that starts at 1000 seconds and moves only when the code sleeps."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FrozenTime(FakeTime):
    """A clock that never moves: every wait starts at the same moment."""

    async def sleep(self, seconds):
        self.sleeps.append(seconds)
        await asyncio.sleep(0)


def limit_on(fake, per_second=5.0):
    return RateLimit(per_second, clock=fake.clock, sleep=fake.sleep)


def starts(fake, limit, calls):
    """The fake time at which each of `calls` calls, one after another, may start."""

    async def run():
        times = []
        for _ in range(calls):
            await limit.wait()
            times.append(fake.now)
        return times

    return asyncio.run(run())


# RateLimit.wait: one call every 1 / per_second seconds, never two at once, and no saving up.


def test_the_first_call_starts_at_once():
    fake = FakeTime()
    assert starts(fake, limit_on(fake), 1) == [1000.0]
    assert fake.sleeps == []


def test_calls_one_after_another_start_a_fifth_of_a_second_apart():
    fake = FakeTime()
    assert starts(fake, limit_on(fake), 6) == pytest.approx([1000.0, 1000.2, 1000.4, 1000.6, 1000.8, 1001.0])
    assert fake.sleeps == pytest.approx([0.2] * 5)


@pytest.mark.parametrize(("per_second", "gap"), [(1.0, 1.0), (2.0, 0.5), (10.0, 0.1)])
def test_the_gap_is_one_over_per_second(per_second, gap):
    fake = FakeTime()
    starts(fake, limit_on(fake, per_second), 3)
    assert fake.sleeps == pytest.approx([gap, gap])


def test_a_call_that_comes_late_enough_does_not_wait():
    fake = FakeTime()
    limit = limit_on(fake)
    starts(fake, limit, 1)
    fake.now += 0.5
    assert starts(fake, limit, 1) == [1000.5]
    assert fake.sleeps == []


def test_a_call_part_of_the_way_through_the_gap_waits_for_the_rest():
    fake = FakeTime()
    limit = limit_on(fake)
    starts(fake, limit, 1)
    fake.now += 0.15
    starts(fake, limit, 1)
    assert fake.sleeps == pytest.approx([0.05])


def test_a_quiet_minute_is_not_saved_up_for_a_burst():
    fake = FakeTime()
    limit = limit_on(fake)
    starts(fake, limit, 1)
    fake.now += 60
    assert starts(fake, limit, 3) == pytest.approx([1060.0, 1060.2, 1060.4])


def test_calls_that_arrive_together_each_claim_their_own_start():
    fake = FrozenTime()
    limit = limit_on(fake)

    async def together():
        async with asyncio.TaskGroup() as group:
            for _ in range(7):
                group.create_task(limit.wait())

    asyncio.run(together())
    assert sorted(fake.sleeps) == pytest.approx([0.2, 0.4, 0.6, 0.8, 1.0, 1.2])


@pytest.mark.parametrize("per_second", [0, -5])
def test_a_rate_that_is_not_positive_is_an_error(per_second):
    with pytest.raises(ValueError):
        RateLimit(per_second)


def test_the_rota_system_asks_for_five_a_second():
    assert PER_SECOND == 5.0


# week_of_engineers: every call goes through the limit before it is sent.


class FakeRota:
    def __init__(self, fake_time, fails_on=None):
        self.fake_time = fake_time
        self.fails_on = fails_on
        self.started = []
        self.in_flight = 0

    async def __call__(self, request):
        day = request.url.params["day"]
        self.started.append((day, self.fake_time.now))
        self.in_flight += 1
        for _ in range(3):
            await asyncio.sleep(0)
        self.in_flight -= 1
        if day == self.fails_on:
            return httpx.Response(503)
        return httpx.Response(200, json={"day": day, "on_shift": [{"name": "Robin", "role": "engineer"}]})


async def week(rota, limit, **options):
    async with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(rota)) as client:
        return await week_of_engineers(client, MONDAY, limit, **options)


def test_the_week_goes_through_the_limit():
    fake = FakeTime()
    rota = FakeRota(fake)
    result = asyncio.run(week(rota, limit_on(fake)))
    assert list(result) == [date(2026, 12, 28 + n) for n in range(4)] + [date(2027, 1, 1 + n) for n in range(3)]
    assert all(names == ["Robin"] for names in result.values())
    assert len(rota.started) == 7
    assert sorted(fake.sleeps) == pytest.approx([0.2] * 6)


def test_with_a_frozen_clock_each_call_of_the_week_waits_for_its_own_start():
    fake = FrozenTime()
    asyncio.run(week(FakeRota(fake), limit_on(fake), at_once=7))
    assert sorted(fake.sleeps) == pytest.approx([0.2, 0.4, 0.6, 0.8, 1.0, 1.2])


def test_a_task_waiting_for_the_limit_holds_no_place_in_the_semaphore():
    # One place at a time. A task that waits for the limit before it takes the place sleeps while another call is in
    # flight. A task that took the place first would hold it while it slept, and no call would be in flight then.
    class Watching(FrozenTime):
        def __init__(self):
            super().__init__()
            self.in_flight_while_sleeping = []

        async def sleep(self, seconds):
            self.in_flight_while_sleeping.append(rota.in_flight)
            await super().sleep(seconds)

    fake = Watching()
    rota = FakeRota(fake)
    asyncio.run(week(rota, limit_on(fake), at_once=1))
    assert max(fake.in_flight_while_sleeping) == 1


def test_by_default_the_limit_uses_the_real_monotonic_clock_and_asyncio_sleep():
    limit = RateLimit(5)
    assert limit.clock is time.monotonic
    assert limit.sleep is asyncio.sleep


def test_no_call_is_sent_before_the_limit_lets_it_start():
    class Closed(RateLimit):
        async def wait(self):
            raise RotaError("the limit is closed")

    rota = FakeRota(FakeTime())
    with pytest.raises(RotaError):
        asyncio.run(week(rota, Closed(5.0)))
    assert rota.started == []


def test_a_failed_day_is_its_rota_error_and_a_cap_below_one_is_an_error():
    fake = FakeTime()
    with pytest.raises(RotaError) as error:
        asyncio.run(week(FakeRota(fake, fails_on="2026-12-30"), limit_on(fake)))
    assert str(error.value) == FAILED
    with pytest.raises(ValueError):
        # A semaphore with no places would wait for ever: wait_for stops the test after a second instead.
        asyncio.run(asyncio.wait_for(week(FakeRota(fake), limit_on(fake), at_once=0), 1))
