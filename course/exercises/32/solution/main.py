"""Who is on shift: a call to the staff rota system, and tests of your own that use a fake rota system, no network.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`: it asks a fake rota system, so it needs no network. Your own tests are in test_rota.py.
"""

from datetime import date
from typing import Literal

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

# Where the rota system would be. Names that end in .test are reserved for testing (RFC 2606): no real computer has one.
ROTA_URL = "https://rota.acme-hotels.test"  # HTTPS: the key goes in every request
# The most each call waits, in seconds: 2 to connect, and 5 for each of the other three waits
# (step 4.1 explains all four).
TIMEOUT = httpx.Timeout(5.0, connect=2.0)

# Why a call to the rota system failed, in the words that the duty manager's screen shows.
TIMED_OUT = "the rota system did not answer in time"
UNREACHABLE = "the rota system could not be reached"
REFUSED = "the rota system refused our key"
FAILED = "the rota system had a problem of its own"
NOT_A_ROTA = "the rota system's answer is not a rota"


class RotaError(Exception):
    """A call to the rota system failed. The message is one of the five reasons above."""


class Staff(BaseModel):
    """One member of staff on shift, as the rota system describes them."""

    name: str = Field(min_length=1, max_length=60)
    role: Literal["engineer", "housekeeping", "duty manager"]


class Rota(BaseModel):
    """The rota system's answer for one day. Fields that it adds later are ignored, Pydantic's default."""

    day: date
    on_shift: list[Staff]


def rota_client(key: SecretStr, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """The client for the rota system: its address, our key in every request, and a timeout on every call.

    A test passes a transport, such as httpx.MockTransport, so the calls go to a fake and never to the network.
    Everything else about the client is the same as in production.
    """
    headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
    return httpx.Client(base_url=ROTA_URL, headers=headers, timeout=TIMEOUT, transport=transport)


def engineers_on_shift(client: httpx.Client, day: date) -> list[str]:
    """The names of the engineers on shift on `day`, in the rota's order, from GET /shifts?day=YYYY-MM-DD.

    Raise RotaError with:
    - TIMED_OUT when the call times out (httpx.TimeoutException);
    - UNREACHABLE for any other failure to reach the system (httpx.TransportError);
    - REFUSED for status 401 or 403;
    - FAILED for any other status that is not 200;
    - NOT_A_ROTA when a 200 answer is not a Rota, or is the rota of another day, or its body cannot be decoded
      (httpx.DecodingError, such as a Content-Encoding of gzip on bytes that are not gzip).
    """
    try:
        response = client.get("/shifts", params={"day": day.isoformat()})
    except httpx.TimeoutException:
        raise RotaError(TIMED_OUT) from None
    except httpx.TransportError:
        raise RotaError(UNREACHABLE) from None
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
    """A fake rota system for `python main.py`: two engineers on shift on any day."""
    on_shift = [
        {"name": "Robin", "role": "engineer"},
        {"name": "Sam", "role": "duty manager"},
        {"name": "Alex", "role": "engineer"},
    ]
    return httpx.Response(200, json={"day": request.url.params["day"], "on_shift": on_shift})


def main() -> None:
    with rota_client(SecretStr("demo-key"), transport=httpx.MockTransport(fake_rota)) as client:
        day = date(2026, 12, 26)
        print(f"Engineers on shift on {day}: {', '.join(engineers_on_shift(client, day))}")


if __name__ == "__main__":
    main()
