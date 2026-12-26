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


def test_the_engineers_on_shift_in_the_rota_order(requests):
    def fake(request):
        requests.append(request)
        return httpx.Response(200, json=ROTA)

    assert engineers_on_shift(client_for(fake), DAY) == ["Robin", "Alex"]
    [request] = requests
    assert request.method == "GET"
    assert request.url.path == "/shifts"
    assert request.url.params["day"] == "2026-12-26"


def test_every_call_carries_the_key_and_a_timeout(requests):
    def fake(request):
        requests.append(request)
        return httpx.Response(200, json=ROTA)

    engineers_on_shift(client_for(fake), DAY)
    [request] = requests
    assert request.headers["Authorization"] == "Bearer test-key"
    assert request.extensions["timeout"]["read"] == 5.0


def test_a_timeout_becomes_a_rota_error():
    def fake(request):
        raise httpx.ReadTimeout("the fake rota system is too slow", request=request)

    with pytest.raises(RotaError) as error:
        engineers_on_shift(client_for(fake), DAY)
    assert str(error.value) == TIMED_OUT


# 500 Internal Server Error, 502 Bad Gateway and 503 Service Unavailable.
@pytest.mark.parametrize("status", [500, 502, 503])
def test_a_server_error_becomes_a_rota_error(status):
    with pytest.raises(RotaError) as error:
        engineers_on_shift(client_for(lambda request: httpx.Response(status)), DAY)
    assert str(error.value) == FAILED


@pytest.mark.parametrize(
    "body",
    [b"<html>Rota system down for maintenance</html>", b'{"day": "2026-12-26", "on_shift": "nobody"}', b"[]"],
    ids=["html", "wrong-shape", "a-list"],
)
def test_an_answer_that_is_not_a_rota_becomes_a_rota_error(body):
    with pytest.raises(RotaError) as error:
        engineers_on_shift(client_for(lambda request: httpx.Response(200, content=body)), DAY)
    assert str(error.value) == NOT_A_ROTA
