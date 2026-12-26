"""Your own tests for step 5.4: the whole service, called in memory with httpx.ASGITransport.

The step's own tests, in test_main.py, run this file on your code, and again on copies of main.py with a bug planted
in each. Every planted bug must make at least one of these tests fail.
"""

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from main import KEY_HEADER, MAX_BODY, Settings, create_app, get_rota, get_settings
from rota import FAILED, RateLimit, RotaService, rota_client

KEY = "test-key-0123456789"
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
# Words that stand for a guest's name: they must never come back in an answer.
SECRET = "Ms A. Example"


class FakeRota:
    """A fake rota system, for httpx.MockTransport. It records each request in `seen` and gives each answer in
    `answers` in turn (a status code), then 200 OK with Robin, an engineer, on shift on the day asked for."""

    def __init__(self) -> None:
        self.seen: list[httpx.Request] = []
        self.answers: list[int] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.answers:
            return httpx.Response(self.answers.pop(0))
        on_shift = [{"name": "Robin", "role": "engineer"}]
        return httpx.Response(200, json={"day": request.url.params["day"], "on_shift": on_shift})


async def no_wait(seconds: float) -> None:
    """A sleep that does not wait, for the rate limit and the retries."""


@pytest.fixture
def rota() -> FakeRota:
    return FakeRota()


@pytest.fixture
def app(rota: FakeRota) -> Iterator[FastAPI]:
    """A new service, with test settings (service key KEY) and the fake rota system, given with
    app.dependency_overrides. One RotaService for the whole test, as the lifespan makes one for the service's life;
    its client is closed when the test ends."""
    service = create_app()
    settings = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-test-key"))
    client = rota_client(settings.rota_api_key, transport=httpx.MockTransport(rota))
    shared = RotaService(client, RateLimit(5.0, sleep=no_wait), sleep=no_wait)
    service.dependency_overrides[get_settings] = lambda: settings
    service.dependency_overrides[get_rota] = lambda: shared
    yield service
    asyncio.run(client.aclose())


def send(app: FastAPI, method: str, path: str, *, key: str | None = KEY, **options: Any) -> httpx.Response:
    """One request to `app`, in memory, with X-API-Key: key (no header when key is None). raise_app_exceptions=False
    gives back the 500 answer that a caller would see."""

    async def run() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        headers = {KEY_HEADER: key} if key is not None else {}
        async with httpx.AsyncClient(transport=transport, base_url="http://maintenance.test", headers=headers) as c:
            return await c.request(method, path, **options)

    return asyncio.run(run())


def test_a_good_report_is_201_created_and_can_be_read_back(app):
    created = send(app, "POST", "/reports", json=GOOD)
    assert created.status_code == 201
    assert created.json() == {**GOOD, "id": "job-0001", "status": "reported", "guest_in_room": False}
    found = send(app, "GET", created.headers["Location"])
    assert found.json() == created.json()


@pytest.mark.parametrize("key", [None, "", "wrong", KEY[:-1], KEY + "x"])
def test_a_missing_or_wrong_key_is_401(app, key):
    response = send(app, "POST", "/reports", key=key, json=GOOD)
    assert response.status_code == 401
    assert send(app, "GET", "/jobs").json() == {"jobs": []}


@pytest.mark.parametrize(
    ("change", "field", "problem"),
    [
        ({"room": SECRET}, "room", "must be a room number of three digits, such as 214"),
        ({"issue": SECRET * 20}, "issue", "must have at most 200 characters"),
        ({"urgency": SECRET}, "urgency", "must be one of 'low', 'normal' or 'urgent'"),
    ],
)
def test_a_bad_report_is_422_with_safe_words_and_no_input(app, change, field, problem):
    response = send(app, "POST", "/reports", json={**GOOD, **change})
    assert response.status_code == 422
    assert response.json() == {"errors": [{"field": field, "problem": problem}]}
    assert SECRET not in response.text


def test_a_body_over_the_limit_is_413(app):
    response = send(app, "POST", "/reports", json={**GOOD, "issue": "a" * MAX_BODY})
    assert response.status_code == 413
    assert send(app, "GET", "/jobs").json() == {"jobs": []}


def test_on_shift_asks_the_fake_rota_system(app, rota):
    response = send(app, "GET", "/on-shift/2026-12-28")
    assert response.status_code == 200
    assert response.json() == {"day": "2026-12-28", "engineers": ["Robin"]}
    [request] = rota.seen
    assert request.url.params["day"] == "2026-12-28"


def test_a_rota_failure_is_503_with_its_reason(app, rota):
    rota.answers = [503] * 10
    response = send(app, "GET", "/on-shift/2026-12-28")
    assert response.status_code == 503
    assert response.json() == {"detail": FAILED}


def test_the_queue_puts_urgent_jobs_with_a_guest_first(app):
    reports = [
        {**GOOD, "urgency": "low"},
        {**GOOD, "urgency": "urgent"},
        {**GOOD, "urgency": "urgent", "guest_in_room": True},
        {**GOOD, "urgency": "normal", "guest_in_room": True},
    ]
    for report in reports:
        send(app, "POST", "/reports", json=report)
    jobs = send(app, "GET", "/jobs").json()["jobs"]
    assert [job["id"] for job in jobs] == ["job-0003", "job-0002", "job-0004", "job-0001"]
