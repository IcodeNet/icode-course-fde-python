"""A rate limit of our own: at most 5 calls to the rota system start each second, with a fake clock in the tests.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`: it asks a fake rota system, so it needs no network.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Literal

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

# Where the rota system would be. Names that end in .test are reserved for testing (RFC 2606): no real computer has one.
ROTA_URL = "https://rota.acme-hotels.test"  # HTTPS: the key goes in every request
# The four limits from step 4.1, in seconds.
TIMEOUT = httpx.Timeout(connect=2.0, read=5.0, write=5.0, pool=1.0)
# The most calls to the rota system in flight at once: the rota system's team asks for no more than 4.
AT_ONCE = 4
# The most calls to the rota system that start each second: the rota system's team asks for no more than 5.
PER_SECOND = 5.0
# The days in the duty manager's week view.
WEEK = 7

# Why a call to the rota system failed, in the words that the duty manager's screen shows.
TIMED_OUT = "the rota system did not answer in time"
UNREACHABLE = "the rota system could not be reached"
REFUSED = "the rota system refused our key"
FAILED = "the rota system had a problem of its own"
NOT_A_ROTA = "the rota system's answer is not a rota"


class RotaError(Exception):
    """A call to the rota system failed. The message is one of the reasons above; safe_to_retry says if it may be sent
    again (step 4.1)."""

    def __init__(self, reason: str, *, safe_to_retry: bool = False) -> None:
        super().__init__(reason)
        self.safe_to_retry = safe_to_retry


class Staff(BaseModel):
    """One member of staff on shift, as the rota system describes them."""

    name: str = Field(min_length=1, max_length=60)
    role: Literal["engineer", "housekeeping", "duty manager"]


class Rota(BaseModel):
    """The rota system's answer for one day. Fields that it adds later are ignored, Pydantic's default."""

    day: date
    on_shift: list[Staff]


def rota_client(key: SecretStr, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    """The async client for the rota system: its address, our key in every request, and the four limits.

    A test passes a transport, such as httpx.MockTransport, so the calls go to a fake and never to the network.
    """
    headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
    return httpx.AsyncClient(base_url=ROTA_URL, headers=headers, timeout=TIMEOUT, transport=transport)


async def engineers_on_shift(client: httpx.AsyncClient, day: date) -> list[str]:
    """The names of the engineers on shift on `day`, in the rota's order, from GET /shifts?day=YYYY-MM-DD.

    As in step 4.2. Raise RotaError with:
    - TIMED_OUT, safe_to_retry=True, when the call times out (httpx.TimeoutException);
    - UNREACHABLE, safe_to_retry=True, for any other failure to reach the system (httpx.TransportError);
    - REFUSED for status 401 or 403, and FAILED for any other status that is not 200;
    - NOT_A_ROTA when the body cannot be decoded (httpx.DecodingError), is not a Rota, or is another day's rota.
    """
    try:
        response = await client.get("/shifts", params={"day": day.isoformat()})
    except httpx.TimeoutException:
        raise RotaError(TIMED_OUT, safe_to_retry=True) from None
    except httpx.TransportError:
        raise RotaError(UNREACHABLE, safe_to_retry=True) from None
    except httpx.DecodingError:
        raise RotaError(NOT_A_ROTA) from None
    if response.status_code in (401, 403):
        raise RotaError(REFUSED)
    if response.status_code != 200:
        raise RotaError(FAILED)
    try:
        rota = Rota.model_validate_json(response.content)
    except ValidationError:
        raise RotaError(NOT_A_ROTA) from None
    if rota.day != day:
        raise RotaError(NOT_A_ROTA)
    return [staff.name for staff in rota.on_shift if staff.role == "engineer"]


class RateLimit:
    """At most `per_second` calls start each second, spaced evenly: one every 1 / per_second seconds.

    `clock` gives the time in seconds and `sleep` waits; a test passes fakes of both, so that it never waits.
    """

    def __init__(
        self,
        per_second: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if per_second <= 0:
            raise ValueError("per_second must be more than 0")
        self.interval = 1 / per_second
        self.clock = clock
        self.sleep = sleep
        # The earliest time at which the next call may start. Nothing has started yet, so any time will do.
        self.next_start = float("-inf")

    async def wait(self) -> None:
        """Wait until the next call may start.

        The call's start is the later of now and next_start. Claim it at once, by moving next_start one interval on,
        before any await, so that two waiting calls never claim the same start. Then sleep until it, if it is later
        than now; when it is now, do not sleep at all.
        """
        now = self.clock()
        start = max(now, self.next_start)
        self.next_start = start + self.interval
        if start > now:
            await self.sleep(start - now)


async def week_of_engineers(
    client: httpx.AsyncClient, first_day: date, limit: RateLimit, *, at_once: int = AT_ONCE
) -> dict[date, list[str]]:
    """The engineers on shift on each of the WEEK days from `first_day`, as {day: names}, in day order, as in step 4.2.

    Each call first waits for `limit`, then takes a place from an asyncio.Semaphore(at_once), and only then calls the
    rota system. Raise ValueError when `at_once` is less than 1, and a failed day's RotaError itself.
    """
    if at_once < 1:
        raise ValueError("at_once must be at least 1")
    gate = asyncio.Semaphore(at_once)

    async def one_day(day: date) -> list[str]:
        await limit.wait()
        async with gate:
            return await engineers_on_shift(client, day)

    days = [first_day + timedelta(days=n) for n in range(WEEK)]
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(one_day(day)) for day in days]
    except* RotaError as failures:
        raise failures.exceptions[0] from None
    return {day: task.result() for day, task in zip(days, tasks, strict=True)}


def fake_rota(request: httpx.Request) -> httpx.Response:
    """A fake rota system for `python main.py`: Robin is on shift every day, and it answers at once."""
    on_shift = [{"name": "Robin", "role": "engineer"}]
    return httpx.Response(200, json={"day": request.url.params["day"], "on_shift": on_shift})


async def main() -> None:
    limit = RateLimit(PER_SECOND)
    loop = asyncio.get_running_loop()
    started = loop.time()

    def log(request: httpx.Request) -> httpx.Response:
        print(f"{loop.time() - started:4.1f} s  GET /shifts?day={request.url.params['day']}")
        return fake_rota(request)

    async with rota_client(SecretStr("demo-key"), transport=httpx.MockTransport(log)) as client:
        await week_of_engineers(client, date(2026, 12, 28), limit)


if __name__ == "__main__":
    asyncio.run(main())
