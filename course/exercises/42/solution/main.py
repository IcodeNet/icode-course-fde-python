"""A week of rotas at once: async calls to the rota system, with a cap on how many are in flight.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`: it asks a fake rota system, so it needs no network.
"""

import asyncio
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

    The same as step 4.1, with `await client.get(...)`. Raise RotaError with:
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


async def week_of_engineers(
    client: httpx.AsyncClient, first_day: date, *, at_once: int = AT_ONCE
) -> dict[date, list[str]]:
    """The engineers on shift on each of the WEEK days from `first_day`, as {day: names}, in day order.

    The calls run at the same time, with at most `at_once` of them in flight: an asyncio.Semaphore(at_once) around each
    call, and an asyncio.TaskGroup for the tasks. Raise ValueError when `at_once` is less than 1. When a day fails,
    raise its RotaError itself, not an ExceptionGroup: the TaskGroup cancels the calls still waiting.
    """
    if at_once < 1:
        raise ValueError("at_once must be at least 1")
    gate = asyncio.Semaphore(at_once)

    async def one_day(day: date) -> list[str]:
        async with gate:
            return await engineers_on_shift(client, day)

    days = [first_day + timedelta(days=n) for n in range(WEEK)]
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(one_day(day)) for day in days]
    except* RotaError as failures:
        raise failures.exceptions[0] from None
    return {day: task.result() for day, task in zip(days, tasks, strict=True)}


async def fake_rota(request: httpx.Request) -> httpx.Response:
    """A fake rota system for `python main.py`: it takes a moment to answer, and Robin works every other day."""
    await asyncio.sleep(0.1)
    day = date.fromisoformat(request.url.params["day"])
    on_shift = [{"name": "Robin" if day.toordinal() % 2 else "Alex", "role": "engineer"}]
    return httpx.Response(200, json={"day": day.isoformat(), "on_shift": on_shift})


async def main() -> None:
    async with rota_client(SecretStr("demo-key"), transport=httpx.MockTransport(fake_rota)) as client:
        loop = asyncio.get_running_loop()
        for at_once in (1, AT_ONCE, WEEK):
            started = loop.time()
            week = await week_of_engineers(client, date(2026, 12, 28), at_once=at_once)
            print(f"{at_once} at once: {WEEK} days in {loop.time() - started:.1f} seconds")
        for day, names in week.items():
            print(f"{day:%a %d %b}: {', '.join(names)}")


if __name__ == "__main__":
    asyncio.run(main())
