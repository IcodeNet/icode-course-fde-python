"""Safe to repeat: calling out an engineer with a POST, retried only with an idempotency key.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`: it asks a fake rota system, so it needs no network.
"""

import asyncio
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError
from tenacity import AsyncRetrying, RetryCallState, retry_if_exception

# Where the rota system would be. Names that end in .test are reserved for testing (RFC 2606): no real computer has one.
ROTA_URL = "https://rota.acme-hotels.test"  # HTTPS: the key goes in every request
# The four limits from step 4.1, in seconds.
TIMEOUT = httpx.Timeout(connect=2.0, read=5.0, write=5.0, pool=1.0)
# The most calls to the rota system that start each second (step 4.3).
PER_SECOND = 5.0
# From step 4.4: the statuses that mean "not now", the most attempts, the deadline and the back-off, in seconds.
RETRY_STATUSES = frozenset({408, 429, 502, 503, 504})
ATTEMPTS = 4
DEADLINE = 10.0
FIRST_WAIT = 0.5
MOST_WAIT = 4.0
# The header that carries the idempotency key.
KEY_HEADER = "Idempotency-Key"

# Why a call-out failed, in the words that the duty manager's screen shows.
TIMED_OUT = "the rota system did not answer in time"
UNREACHABLE = "the rota system could not be reached"
REFUSED = "the rota system refused our key"
SLOW_DOWN = "the rota system asked us to slow down"
STILL_WORKING = "the rota system is still handling the same call-out"
KEY_REUSED = "the rota system has this idempotency key for a different call-out"
FAILED = "the rota system had a problem of its own"
NOT_A_CALL_OUT = "the rota system's answer is not a call-out"


class RotaError(Exception):
    """A call to the rota system failed. The message is one of the reasons above.

    safe_to_retry says whether the same request may be sent again, and retry_after holds the rota system's
    Retry-After header, as it was sent, when it sent one.
    """

    def __init__(self, reason: str, *, safe_to_retry: bool = False, retry_after: str | None = None) -> None:
        super().__init__(reason)
        self.safe_to_retry = safe_to_retry
        self.retry_after = retry_after


class Job(BaseModel):
    """An urgent job that needs an engineer now, outside the engineers' normal hours."""

    room: str = Field(pattern=r"^[1-9][0-9]{2}$")
    issue: str = Field(min_length=3, max_length=200)
    day: date


class CallOut(BaseModel):
    """The rota system's answer to a call-out: its own id for it, and the engineer it called."""

    call_out: str = Field(min_length=1)
    engineer: str = Field(min_length=1, max_length=60)


class RateLimit:
    """At most `per_second` calls start each second, spaced evenly: one every 1 / per_second seconds (step 4.3).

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


def rota_client(key: SecretStr, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    """The async client for the rota system: its address, our key in every request, and the four limits."""
    headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
    return httpx.AsyncClient(base_url=ROTA_URL, headers=headers, timeout=TIMEOUT, transport=transport)


def never_sent(error: httpx.TransportError) -> bool:
    """True when the request certainly never reached the rota system: the connection did not open, or no connection
    in the pool came free (step 4.1)."""
    return isinstance(error, (httpx.ConnectTimeout, httpx.ConnectError, httpx.PoolTimeout))


async def call_out_once(client: httpx.AsyncClient, job: Job, key: str | None) -> CallOut:
    """One attempt: POST /call-outs with the job as JSON, and the header KEY_HEADER: key when `key` is not None.

    201 Created gives the CallOut. Every failure is a RotaError, and is safe to retry only when sending the same POST
    again cannot call out a second engineer:
    - httpx.TimeoutException gives TIMED_OUT, and any other httpx.TransportError UNREACHABLE. Safe to retry when
      never_sent(error), or when the request carries a key.
    - A status in RETRY_STATUSES gives TIMED_OUT for 408, SLOW_DOWN for 429 and FAILED for the others, with the
      Retry-After header kept; 409 Conflict gives STILL_WORKING. Safe to retry only when the request carries a key.
    - 422 Unprocessable Content gives KEY_REUSED, 401 and 403 REFUSED, and any other status FAILED: never retried.
    - A 201 whose body is not a CallOut, or cannot be decoded, gives NOT_A_CALL_OUT: never retried.
    """
    headers = {KEY_HEADER: key} if key is not None else {}
    try:
        response = await client.post("/call-outs", json=job.model_dump(mode="json"), headers=headers)
    except httpx.TransportError as error:
        reason = TIMED_OUT if isinstance(error, httpx.TimeoutException) else UNREACHABLE
        raise RotaError(reason, safe_to_retry=never_sent(error) or key is not None) from None
    except httpx.DecodingError:
        raise RotaError(NOT_A_CALL_OUT) from None
    status = response.status_code
    if status in RETRY_STATUSES or status == 409:
        reason = {408: TIMED_OUT, 409: STILL_WORKING, 429: SLOW_DOWN}.get(status, FAILED)
        retry_after = response.headers.get("Retry-After")
        raise RotaError(reason, safe_to_retry=key is not None, retry_after=retry_after)
    if status == 422:
        raise RotaError(KEY_REUSED)
    if status in (401, 403):
        raise RotaError(REFUSED)
    if status != 201:
        raise RotaError(FAILED)
    try:
        return CallOut.model_validate_json(response.content)
    except ValidationError:
        raise RotaError(NOT_A_CALL_OUT) from None


def utc_now() -> datetime:
    """The time now, in UTC: what a Retry-After date is compared with."""
    return datetime.now(UTC)


def retry_after_seconds(value: str | None, now: datetime) -> float | None:
    """How long a Retry-After header asks us to wait, in seconds, or None when none makes sense (step 4.4).

    The header is either a whole number of seconds in the digits 0 to 9, such as "120", or a date, such as
    "Fri, 01 Jan 2027 00:00:30 GMT" (email.utils.parsedate_to_datetime reads it). A date gives the seconds from `now`
    until it, and 0.0 when it has passed. Spaces around the value are ignored; anything else is None, including a
    date the parser cannot read: it raises TypeError, ValueError or, for a year too large for a date, OverflowError.
    """
    if value is None:
        return None
    value = value.strip()
    if value.isascii() and value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):  # OverflowError: a year too large for a date
        return None
    if when.tzinfo is None:
        return None
    return max(0.0, (when - now).total_seconds())


def backoff(attempt: int, rng: random.Random) -> float:
    """The wait after failed attempt number `attempt` (1 for the first), with full jitter (step 4.4).

    A random time from 0 to the cap, rng.uniform(0, cap), where the cap is FIRST_WAIT * 2 ** (attempt - 1), and never
    more than MOST_WAIT: up to 0.5, 1, 2, 4, 4 ... seconds.
    """
    return rng.uniform(0, min(MOST_WAIT, FIRST_WAIT * 2 ** (attempt - 1)))


def new_key() -> str:
    """A new idempotency key: a random UUID (version 4), which no other call-out will ever have."""
    return str(uuid.uuid4())


async def call_out_engineer(
    client: httpx.AsyncClient,
    job: Job,
    limit: RateLimit,
    *,
    make_key: Callable[[], str] | None = new_key,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rng: random.Random | None = None,
    now: Callable[[], datetime] = utc_now,
) -> CallOut:
    """Call out an engineer for `job`, with the retries of step 4.4.

    Make the idempotency key once, with make_key(), before the first attempt, and send the same key with every
    attempt; when make_key is None, send none. Each attempt waits for `limit`, then calls call_out_once. Retry a
    RotaError whose safe_to_retry is true, wait for Retry-After (read with now()) or backoff(), stop after ATTEMPTS
    attempts or when the next wait would end after DEADLINE, and raise the last RotaError itself, exactly as
    engineers_with_retries does in step 4.4.
    """
    key = make_key() if make_key is not None else None
    rng = rng or random.Random()
    started = clock()

    def wait(state: RetryCallState) -> float:
        error = state.outcome.exception() if state.outcome else None
        asked = retry_after_seconds(error.retry_after, now()) if isinstance(error, RotaError) else None
        return asked if asked is not None else backoff(state.attempt_number, rng)

    def stop(state: RetryCallState) -> bool:
        return state.attempt_number >= ATTEMPTS or clock() - started + state.upcoming_sleep > DEADLINE

    retrying = AsyncRetrying(
        retry=retry_if_exception(lambda error: isinstance(error, RotaError) and error.safe_to_retry),
        wait=wait,
        stop=stop,
        sleep=sleep,
        reraise=True,
    )
    async for attempt in retrying:
        with attempt:
            await limit.wait()
            return await call_out_once(client, job, key)
    raise AssertionError("tenacity ends every loop with an answer or an error")


class FakeRotaSystem:
    """A fake rota system for `python main.py` that remembers each key. Its first answer is lost on the way back."""

    def __init__(self) -> None:
        self.answers: dict[str, httpx.Response] = {}
        self.called_out = 0
        self.lose_next_answer = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        key = request.headers.get(KEY_HEADER)
        print(f"  POST /call-outs  {KEY_HEADER}: {key}")
        if key is None or key not in self.answers:
            self.called_out += 1
            answer = httpx.Response(201, json={"call_out": f"co-{self.called_out:04d}", "engineer": "Robin"})
            if key is None:
                return answer
            self.answers[key] = answer
        if self.lose_next_answer:
            self.lose_next_answer = False
            raise httpx.ReadTimeout("the answer was lost on the way back", request=request)
        return self.answers[key]


async def main() -> None:
    rota = FakeRotaSystem()
    job = Job(room="214", issue="water coming through the ceiling", day=date(2026, 12, 28))
    async with rota_client(SecretStr("demo-key"), transport=httpx.MockTransport(rota)) as client:
        call_out = await call_out_engineer(client, job, RateLimit(PER_SECOND))
    print(f"Call-out {call_out.call_out}: {call_out.engineer}. Engineers called out: {rota.called_out}")


if __name__ == "__main__":
    asyncio.run(main())
