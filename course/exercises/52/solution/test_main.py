"""Tests for step 5.2: the API-key check, and the on-shift endpoint that asks the rota system through a dependency.

Every test calls the service in memory, through httpx.ASGITransport. The service's lifespan does not run there, so
each test gives the settings and the rota client with app.dependency_overrides: test keys, and a fake rota system
built with httpx.MockTransport, as in Module 4. No test reaches the network or waits.
"""

import asyncio

import httpx
import pytest
from pydantic import SecretStr

import main
from main import (
    KEY_HEADER,
    NO_KEY,
    Settings,
    create_app,
    get_rota,
    get_settings,
)
from rota import FAILED, REFUSED, UNREACHABLE, RateLimit, RotaService, rota_client

KEY = "spec-key-0123456789"
SETTINGS = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
DAY = "2026-12-28"


class FakeTime:
    def __init__(self):
        self.now = 1000.0

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


def rota_answers(*answers):
    """A fake rota system that gives each answer in turn: a status, an httpx error class, or "ok"."""
    queue = list(answers)
    seen = []

    def fake(request):
        seen.append(request)
        what = queue.pop(0) if queue else "ok"
        if isinstance(what, int):
            return httpx.Response(what)
        if isinstance(what, type):
            raise what("spec", request=request)
        on_shift = [{"name": "Robin", "role": "engineer"}, {"name": "Sam", "role": "housekeeping"}]
        return httpx.Response(200, json={"day": request.url.params["day"], "on_shift": on_shift})

    fake.seen = seen
    return fake


def calls(*requests, rota=None, key=KEY):
    """Send each (method, path, json) to one new service, in order, with `key` in X-API-Key (none when key is None).

    A request given as (method, path, json, its_own_key) sends its own key instead.
    """
    rota = rota or rota_answers()

    async def run():
        fake = FakeTime()
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        async with rota_client(SETTINGS.rota_api_key, transport=httpx.MockTransport(rota)) as client:
            limit = RateLimit(5.0, clock=fake.clock, sleep=fake.sleep)
            service = RotaService(client, limit, clock=fake.clock, sleep=fake.sleep)
            app.dependency_overrides[get_rota] = lambda: service
            transport = httpx.ASGITransport(app=app)
            responses = []
            async with httpx.AsyncClient(transport=transport, base_url="http://maintenance.acme-hotels.test") as c:
                for method, path, body, *own in requests:
                    sent = own[0] if own else key
                    headers = {KEY_HEADER: sent} if sent is not None else {}
                    responses.append(await c.request(method, path, json=body, headers=headers))
            return responses

    return asyncio.run(run())


# The API-key check.


ENDPOINTS = [("POST", "/reports", GOOD), ("GET", "/jobs/job-0001", None), ("GET", f"/on-shift/{DAY}", None)]


@pytest.mark.parametrize(
    "key",
    [None, "", "a-wrong-key", KEY[:-1], KEY + "x", KEY.upper(), f"{KEY} {KEY}"],
    ids=["missing", "empty", "wrong", "one-short", "one-more", "capitals", "twice"],
)
def test_every_endpoint_refuses_a_missing_or_wrong_key_with_401(key):
    for response in calls(*ENDPOINTS, key=key):
        assert response.status_code == 401
        assert response.json() == {"detail": NO_KEY}
        assert response.headers["WWW-Authenticate"] == "APIKey"


def test_a_refused_report_makes_no_job():
    refused, read_back = calls(("POST", "/reports", GOOD, "a-wrong-key"), ("GET", "/jobs/job-0001", None))
    assert refused.status_code == 401
    assert read_back.status_code == 404


def test_the_right_key_is_let_in():
    created, found = calls(("POST", "/reports", GOOD), ("GET", "/jobs/job-0001", None))
    assert created.status_code == 201
    assert found.json()["room"] == "214"


def test_the_keys_are_compared_with_compare_digest_as_bytes(monkeypatch):
    # A comparison with == passes every other test, and leaks timing. The spy records each call and answers as the
    # real secrets.compare_digest does.
    real = main.secrets.compare_digest
    seen = []

    def spy(sent, expected):
        seen.append((type(sent), type(expected)))
        return real(sent, expected)

    monkeypatch.setattr(main.secrets, "compare_digest", spy)
    right, wrong = calls(("GET", "/jobs/job-0001", None), ("GET", "/jobs/job-0001", None, "a-wrong-key"))
    assert (right.status_code, wrong.status_code) == (404, 401)
    assert seen == [(bytes, bytes), (bytes, bytes)], "call secrets.compare_digest on bytes, as the docstring says"


def test_a_header_byte_that_is_not_ascii_is_refused_not_a_crash():
    # httpx sends the bytes as they are, and the service reads them as Latin-1: byte 0xE9 becomes "\u00e9". Compared
    # as text, secrets.compare_digest raises TypeError for any character that is not ASCII.
    async def run():
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://maintenance.acme-hotels.test") as c:
            return await c.get("/jobs/job-0001", headers=[(KEY_HEADER.encode(), b"caf\xe9")])

    response = asyncio.run(run())
    assert response.status_code == 401


def test_the_key_never_appears_in_an_answer():
    for response in calls(*ENDPOINTS, ("POST", "/reports", {"room": "1"}), ("GET", "/nowhere", None)):
        assert KEY not in response.text


def test_the_openapi_description_names_the_key_and_where_it_goes():
    [response] = calls(("GET", "/openapi.json", None), key=None)
    description = response.json()
    assert description["components"]["securitySchemes"] == {
        "APIKeyHeader": {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key",
            "description": "The key that acme-hotels gives each caller.",
        }
    }
    for path in ("/reports", "/jobs/{job_id}", "/on-shift/{day}"):
        for operation in description["paths"][path].values():
            assert operation["security"] == [{"APIKeyHeader": []}]


# The on-shift endpoint and the rota system behind it.


def test_on_shift_gives_the_engineers_from_the_rota_system():
    rota = rota_answers()
    [response] = calls(("GET", f"/on-shift/{DAY}", None), rota=rota)
    assert response.status_code == 200
    assert response.json() == {"day": DAY, "engineers": ["Robin"]}
    [request] = rota.seen
    assert (request.url.path, request.url.params["day"]) == ("/shifts", DAY)
    assert request.headers["Authorization"] == "Bearer rota-spec-key"


def test_on_shift_retries_through_the_rota_client():
    rota = rota_answers(503, httpx.ConnectError)
    [response] = calls(("GET", f"/on-shift/{DAY}", None), rota=rota)
    assert response.status_code == 200
    assert len(rota.seen) == 3


@pytest.mark.parametrize(
    ("answers", "reason"),
    [((503,) * 10, FAILED), ((httpx.ConnectError,) * 10, UNREACHABLE), ((401,), REFUSED)],
    ids=["busy", "unreachable", "our-key-refused"],
)
def test_a_rota_failure_is_503_with_its_reason(answers, reason):
    [response] = calls(("GET", f"/on-shift/{DAY}", None), rota=rota_answers(*answers))
    assert response.status_code == 503
    assert response.json() == {"detail": reason}


def test_the_rota_system_is_not_asked_without_the_key():
    rota = rota_answers()
    [response] = calls(("GET", f"/on-shift/{DAY}", None), rota=rota, key=None)
    assert response.status_code == 401
    assert rota.seen == []


@pytest.mark.parametrize("day", ["28-12-2026", "2026-13-01", "tomorrow"])
def test_a_day_that_is_not_a_date_is_422_and_the_rota_system_is_not_asked(day):
    rota = rota_answers()
    [response] = calls(("GET", f"/on-shift/{day}", None), rota=rota)
    assert response.status_code == 422
    assert rota.seen == []
