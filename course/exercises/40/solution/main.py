"""The four limits on every call to the rota system: httpx's timeouts, how to choose them, and what to do after one.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`: it asks a fake rota system, so it needs no network.
"""

import math
from collections.abc import Sequence
from datetime import date
from typing import Literal, NamedTuple

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

# Where the rota system would be. Names that end in .test are reserved for testing (RFC 2606): no real computer has one.
ROTA_URL = "https://rota.acme-hotels.test"  # HTTPS: the key goes in every request

# Three of the four limits, in seconds. The lesson explains how each is chosen.
CONNECT = 2.0  # to open a connection: a healthy system on the hotel's network accepts one in milliseconds
WRITE = 5.0  # to send each piece of a request: a request for one day's rota is a few hundred bytes
POOL = 1.0  # to get a free connection from the client's own pool of open connections
# The fourth, to wait for each piece of the answer: read_timeout_from() of a day's measured answers, whose 99th
# percentile is 2.3 seconds, gives 5.0.
READ = 5.0

# Why a call to the rota system failed, in the words that the duty manager's screen shows.
CONNECT_TIMED_OUT = "the rota system did not accept a connection in time"
SEND_TIMED_OUT = "the rota system stopped taking our request"
ANSWER_TIMED_OUT = "the rota system did not answer in time"
POOL_TIMED_OUT = "every connection to the rota system was busy"
UNREACHABLE = "the rota system could not be reached"
REFUSED = "the rota system refused our key"
FAILED = "the rota system had a problem of its own"
NOT_A_ROTA = "the rota system's answer is not a rota"

# The methods that are idempotent (RFC 9110, section 9.2.2): sending one twice has the same effect as sending it once.
IDEMPOTENT = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})


class AfterTimeout(NamedTuple):
    """What a timeout means: the reason to show, and whether the same request may be sent again."""

    reason: str
    safe_to_retry: bool


class RotaError(Exception):
    """A call to the rota system failed. The message is one of the reasons above; safe_to_retry says if it may be sent
    again."""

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


def read_timeout_from(seconds: Sequence[float]) -> float:
    """The read timeout for answers that took `seconds` each: twice their 99th percentile, rounded up to the next half
    second, and never less than 1.0.

    The 99th percentile is the nearest-rank one: sort the times, and take the one at position ceil(0.99 * n), counting
    from 1. Raise ValueError when there are no times.
    """
    if not seconds:
        raise ValueError("no answer times to choose a read timeout from")
    ordered = sorted(seconds)
    p99 = ordered[math.ceil(len(ordered) * 99 / 100) - 1]
    return max(1.0, math.ceil(2 * p99 * 2) / 2)


def rota_timeout(read: float) -> httpx.Timeout:
    """The four limits for a call to the rota system: CONNECT, `read`, WRITE and POOL."""
    return httpx.Timeout(connect=CONNECT, read=read, write=WRITE, pool=POOL)


def after_timeout(error: httpx.TimeoutException, method: str) -> AfterTimeout:
    """What a timeout of a `method` request means.

    - httpx.ConnectTimeout: CONNECT_TIMED_OUT. The request was never sent, so it is always safe to send again.
    - httpx.PoolTimeout: POOL_TIMED_OUT. The request never left this program, so it is always safe to send again.
    - httpx.WriteTimeout: SEND_TIMED_OUT. Part of the request may have arrived.
    - httpx.ReadTimeout, or any other timeout: ANSWER_TIMED_OUT. The rota system may have done the work.
    The last two are safe to send again only when the method, in any case, is IDEMPOTENT.
    """
    if isinstance(error, httpx.ConnectTimeout):
        return AfterTimeout(CONNECT_TIMED_OUT, True)
    if isinstance(error, httpx.PoolTimeout):
        return AfterTimeout(POOL_TIMED_OUT, True)
    idempotent = method.upper() in IDEMPOTENT
    if isinstance(error, httpx.WriteTimeout):
        return AfterTimeout(SEND_TIMED_OUT, idempotent)
    return AfterTimeout(ANSWER_TIMED_OUT, idempotent)


def rota_client(key: SecretStr, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """The client for the rota system: its address, our key in every request, and the four limits on every call.

    A test passes a transport, such as httpx.MockTransport, so the calls go to a fake and never to the network.
    """
    headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
    return httpx.Client(base_url=ROTA_URL, headers=headers, timeout=rota_timeout(READ), transport=transport)


def engineers_on_shift(client: httpx.Client, day: date) -> list[str]:
    """The names of the engineers on shift on `day`, in the rota's order, from GET /shifts?day=YYYY-MM-DD.

    Every failure is a RotaError, as in step 3.2. A timeout gives the reason and safe_to_retry from after_timeout.
    """
    try:
        response = client.get("/shifts", params={"day": day.isoformat()})
    except httpx.TimeoutException as error:
        after = after_timeout(error, "GET")
        raise RotaError(after.reason, safe_to_retry=after.safe_to_retry) from None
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


def fake_rota(request: httpx.Request) -> httpx.Response:
    """A fake rota system for `python main.py`: two engineers on shift on any day, and too slow on 1 January."""
    if request.url.params["day"] == "2027-01-01":
        raise httpx.ReadTimeout("the fake rota system is too slow", request=request)
    on_shift = [{"name": "Robin", "role": "engineer"}, {"name": "Alex", "role": "engineer"}]
    return httpx.Response(200, json={"day": request.url.params["day"], "on_shift": on_shift})


def main() -> None:
    print(f"Read timeout for answers whose 99th percentile is 2.3 seconds: {read_timeout_from([2.3])} seconds")
    with rota_client(SecretStr("demo-key"), transport=httpx.MockTransport(fake_rota)) as client:
        for day in (date(2026, 12, 31), date(2027, 1, 1)):
            try:
                print(f"{day}: {', '.join(engineers_on_shift(client, day))}")
            except RotaError as error:
                print(f"{day}: {error} (safe to send again: {'yes' if error.safe_to_retry else 'no'})")


if __name__ == "__main__":
    main()
