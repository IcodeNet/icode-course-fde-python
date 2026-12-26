"""Your own tests for step 3.2: engineers_on_shift against a fake rota system, built with httpx.MockTransport.

No test reaches the network: every client comes from rota_client(KEY, transport=...), with a fake as its transport.
The step's own tests, in test_main.py, run this file on your code and on copies with a bug planted in each.
"""

from datetime import date

import httpx
import pytest
from pydantic import SecretStr

from main import FAILED, NOT_A_ROTA, TIMED_OUT, RotaError, engineers_on_shift, rota_client

KEY = SecretStr("test-key")
DAY = date(2026, 12, 26)
ROTA = {
    "day": "2026-12-26",
    "on_shift": [
        {"name": "Robin", "role": "engineer"},
        {"name": "Sam", "role": "duty manager"},
        {"name": "Alex", "role": "engineer"},
    ],
}


@pytest.fixture
def requests() -> list[httpx.Request]:
    """Every request that a fake receives, so that a test can check what was sent."""
    return []


def client_for(handler):
    return rota_client(KEY, transport=httpx.MockTransport(handler))


# 1. A fake that answers 200 with ROTA and records each request: the engineers, in order, and what was asked for.
def test_the_engineers_on_shift_in_the_rota_order(requests):
    raise NotImplementedError("Not implemented: test_the_engineers_on_shift_in_the_rota_order")


# 2. The recorded request carries the key, and a read timeout of 5 seconds in request.extensions["timeout"].
def test_every_call_carries_the_key_and_a_timeout(requests):
    raise NotImplementedError("Not implemented: test_every_call_carries_the_key_and_a_timeout")


# 3. A fake that raises httpx.ReadTimeout: engineers_on_shift raises RotaError, with the message TIMED_OUT.
def test_a_timeout_becomes_a_rota_error():
    raise NotImplementedError("Not implemented: test_a_timeout_becomes_a_rota_error")


# 4. Parametrised over 500 Internal Server Error, 502 Bad Gateway and 503 Service Unavailable: RotaError with FAILED.
def test_a_server_error_becomes_a_rota_error():
    raise NotImplementedError("Not implemented: test_a_server_error_becomes_a_rota_error")


# 5. Parametrised over answers with status 200 that are not a rota: RotaError with NOT_A_ROTA.
def test_an_answer_that_is_not_a_rota_becomes_a_rota_error():
    raise NotImplementedError("Not implemented: test_an_answer_that_is_not_a_rota_becomes_a_rota_error")
