"""The rota.py that the Module 5 steps are given: the cap on calls in flight, the deadline that the rate limit
keeps to, the HTTPS address and the Retry-After dates it cannot read. tests/test_steps.py checks that every step has
the same file, so these tests load step 5.2's copy, or the copy that GIVEN_ROTA names (tests/test_planted_bugs.py
plants a bug in a copy and runs these tests on it). No test reaches the network or waits."""

import asyncio
import email.utils
import importlib.util
import os
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parents[1]
GIVEN = os.environ.get("GIVEN_ROTA") or ROOT / "course/exercises/52/solution/rota.py"
spec = importlib.util.spec_from_file_location("given_rota", GIVEN)
rota = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rota)

DAY = date(2026, 12, 28)


class FakeTime:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds
        await asyncio.sleep(0)


class Lowest:
    """A random.Random stand-in whose back-off is always 0, so that only the rate limit decides the next turn."""

    def uniform(self, a, b):
        return a


def answer(request):
    on_shift = [{"name": "Robin", "role": "engineer"}]
    return httpx.Response(200, json={"day": request.url.params["day"], "on_shift": on_shift})


def test_at_most_at_once_calls_are_in_flight_across_requests():
    in_flight, most = 0, 0

    async def slow(request):
        nonlocal in_flight, most
        in_flight += 1
        most = max(most, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return answer(request)

    async def run():
        async with rota.rota_client(SecretStr("k"), transport=httpx.MockTransport(slow)) as client:
            service = rota.RotaService(client, rota.RateLimit(1000.0))
            return await asyncio.gather(*(service.engineers(DAY) for _ in range(10)))

    results = asyncio.run(run())
    assert results == [["Robin"]] * 10
    assert most == rota.AT_ONCE


def test_the_cap_is_let_go_during_the_back_off():
    fake = FakeTime()
    seen = []
    answers = [httpx.Response(503)]

    def handler(request):
        seen.append(request.url.params["day"])
        return answers.pop(0) if answers else answer(request)

    async def run():
        async with rota.rota_client(SecretStr("k"), transport=httpx.MockTransport(handler)) as client:
            service = rota.RotaService(
                client,
                rota.RateLimit(5.0, clock=fake.clock, sleep=fake.sleep),
                at_once=1,
                clock=fake.clock,
                sleep=fake.sleep,
            )
            first = asyncio.create_task(service.engineers(DAY))
            await asyncio.sleep(0)
            # While the first call waits to retry, the one place in flight is free for another call.
            # A cap held through the back-off would make this wait for ever: wait_for fails the test instead.
            second = await asyncio.wait_for(service.engineers(date(2026, 12, 29)), timeout=5)
            return await asyncio.wait_for(first, timeout=5), second

    assert asyncio.run(run()) == (["Robin"], ["Robin"])
    # The second day is asked between the first day's two attempts.
    assert seen == ["2026-12-28", "2026-12-29", "2026-12-28"]


def test_an_attempt_whose_turn_in_the_rate_limit_is_after_the_deadline_does_not_begin():
    fake = FakeTime()
    seen = []

    def handler(request):
        seen.append(fake.now)
        return httpx.Response(503)

    async def run():
        limit = rota.RateLimit(5.0, clock=fake.clock, sleep=fake.sleep)
        # Other callers have claimed the next 9.9 seconds of starts.
        limit.next_start = fake.now + 9.9
        async with rota.rota_client(SecretStr("k"), transport=httpx.MockTransport(handler)) as client:
            return await rota.engineers_with_retries(
                client, DAY, limit, clock=fake.clock, sleep=fake.sleep, rng=Lowest()
            )

    try:
        asyncio.run(run())
    except rota.RotaError as error:
        assert str(error) == rota.FAILED
    else:
        raise AssertionError("the call should fail")
    # The first attempt starts at 9.9 seconds; the next turn, at 10.1, is after the 10-second deadline.
    assert [round(start - 1000.0, 1) for start in seen] == [9.9]


def test_with_no_turn_before_the_deadline_the_call_fails_without_sending_anything():
    fake = FakeTime()
    seen = []

    async def run():
        limit = rota.RateLimit(5.0, clock=fake.clock, sleep=fake.sleep)
        limit.next_start = fake.now + 60.0
        transport = httpx.MockTransport(lambda request: seen.append(request) or answer(request))
        async with rota.rota_client(SecretStr("k"), transport=transport) as client:
            return await rota.engineers_with_retries(client, DAY, limit, clock=fake.clock, sleep=fake.sleep)

    try:
        asyncio.run(run())
    except rota.RotaError as error:
        assert str(error) == rota.TIMED_OUT
    else:
        raise AssertionError("the call should fail")
    assert seen == []
    assert fake.sleeps == []


def test_a_wait_refused_by_latest_claims_nothing():
    fake = FakeTime()
    limit = rota.RateLimit(5.0, clock=fake.clock, sleep=fake.sleep)
    limit.next_start = fake.now + 3.0
    assert asyncio.run(limit.wait(latest=fake.now + 2.0)) is False
    assert limit.next_start == fake.now + 3.0
    assert asyncio.run(limit.wait(latest=fake.now + 3.0)) is True
    assert fake.sleeps == [3.0]


def test_a_sleep_that_ends_after_the_deadline_does_not_start_the_call():
    # The start, 10.2, is not after `latest`, so the wait sleeps until it; the sleep ends a millisecond late, after
    # `latest`, and the call must not start.
    clock = [10.0]

    async def late_sleep(seconds):
        clock[0] += seconds + 0.001

    limit = rota.RateLimit(5.0, clock=lambda: clock[0], sleep=late_sleep)
    limit.next_start = 10.2
    assert asyncio.run(limit.wait(latest=10.2)) is False


def test_the_rota_key_goes_only_over_https():
    seen = []

    def handler(request):
        seen.append((request.url.scheme, request.headers["Authorization"]))
        return answer(request)

    async def run():
        async with rota.rota_client(SecretStr("k"), transport=httpx.MockTransport(handler)) as client:
            return await rota.engineers_on_shift(client, DAY)

    assert asyncio.run(run()) == ["Robin"]
    assert seen == [("https", "Bearer k")]


def test_a_retry_after_date_with_a_year_too_large_for_a_date_is_no_usable_header(monkeypatch):
    now = datetime(2027, 1, 1, tzinfo=UTC)

    # Python 3.12's parser raises OverflowError for a year this large, and later ones raise ValueError. The stand-in
    # makes email.utils.parsedate_to_datetime raise OverflowError on every Python, however the code imports it: the
    # function reads the date with email.utils._parsedate_tz, looked up each time it runs.
    def overflows(data):
        raise OverflowError("Python int too large to convert to C long")

    huge = "Fri, 01 Jan 99999999999999999999999 00:00:00 GMT"
    for parser in (None, overflows):
        if parser is not None:
            monkeypatch.setattr(email.utils, "_parsedate_tz", parser)
        try:
            seconds = rota.retry_after_seconds(huge, now)
        except OverflowError:
            raise AssertionError("a date the parser cannot read must give None, not OverflowError") from None
        assert seconds is None
