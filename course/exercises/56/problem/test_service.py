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
    """A new service from create_app(), with two dependencies replaced through app.dependency_overrides:
    get_settings gives Settings with the service key KEY, and get_rota gives one RotaService, made once for the
    test, whose client is rota_client(..., transport=httpx.MockTransport(rota)), and whose RateLimit and retries
    sleep with no_wait. Yield the app, then close the client with asyncio.run(client.aclose())."""
    raise NotImplementedError("Not implemented: app")


def send(app: FastAPI, method: str, path: str, *, key: str | None = KEY, **options: Any) -> httpx.Response:
    """One request to `app`, in memory: an httpx.AsyncClient on httpx.ASGITransport(app=app,
    raise_app_exceptions=False), with X-API-Key: key (no header when key is None), run with asyncio.run.
    `options` go to client.request, such as json=GOOD."""
    raise NotImplementedError("Not implemented: send")


# 1. A good report is 201 Created with the job, and its Location reads the same job back.
def test_a_good_report_is_201_created_and_can_be_read_back(app):
    raise NotImplementedError("Not implemented: test_a_good_report_is_201_created_and_can_be_read_back")


# 2. Parametrised: a missing key and several wrong ones are 401 Unauthorized, and make no job.
def test_a_missing_or_wrong_key_is_401(app):
    raise NotImplementedError("Not implemented: test_a_missing_or_wrong_key_is_401")


# 3. Parametrised: a bad report is 422 with the field and its words, and SECRET never comes back.
def test_a_bad_report_is_422_with_safe_words_and_no_input(app):
    raise NotImplementedError("Not implemented: test_a_bad_report_is_422_with_safe_words_and_no_input")


# 4. A body over MAX_BODY bytes is 413 Content Too Large, and makes no job.
def test_a_body_over_the_limit_is_413(app):
    raise NotImplementedError("Not implemented: test_a_body_over_the_limit_is_413")


# 5. GET /on-shift/2026-12-28 gives Robin, and the fake rota system was asked about that day.
def test_on_shift_asks_the_fake_rota_system(app, rota):
    raise NotImplementedError("Not implemented: test_on_shift_asks_the_fake_rota_system")


# 6. A rota system that keeps answering 503 gives 503 Service Unavailable with the reason FAILED.
def test_a_rota_failure_is_503_with_its_reason(app, rota):
    raise NotImplementedError("Not implemented: test_a_rota_failure_is_503_with_its_reason")


# 7. The queue, GET /jobs, puts the jobs in the duty manager's order.
def test_the_queue_puts_urgent_jobs_with_a_guest_first(app):
    raise NotImplementedError("Not implemented: test_the_queue_puts_urgent_jobs_with_a_guest_first")
