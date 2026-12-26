"""The rota.py that the Module 5 steps are given: the cap on calls in flight and the deadline that the rate limit
keeps to. tests/test_steps.py checks that every step has the same file, so these tests load step 5.2's copy.
No test reaches the network or waits."""

import asyncio
import importlib.util
from datetime import date
from pathlib import Path

import httpx
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("given_rota", ROOT / "course/exercises/52/solution/rota.py")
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
