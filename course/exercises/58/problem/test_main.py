"""Tests for step 5.5: a JSON log line for every request, with a request id, and the two health checks.

Every test calls the service in memory, through httpx.ASGITransport, and reads the log lines that configure_logging
writes to a StringIO. The lifespan tests run the lifespan themselves, with app.router.lifespan_context. No test
reaches the network.
"""

import asyncio
import io
import json
import re

import httpx
import pytest
import structlog
from pydantic import SecretStr

from main import (
    BROKEN,
    KEY_HEADER,
    MAX_BODY,
    REQUEST_ID_HEADER,
    UNMATCHED,
    JobStore,
    Settings,
    configure_logging,
    create_app,
    get_rota,
    get_settings,
    get_store,
    request_id_for,
)

KEY = "spec-key-0123456789"
SETTINGS = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
SECRET = "Ms A. Example"
NEW_ID = re.compile(r"[0-9a-f]{32}")


@pytest.fixture
def lines():
    """The log lines written while a test runs, each read back as a dictionary."""
    stream = io.StringIO()
    configure_logging(stream)
    return lambda: [json.loads(line) for line in stream.getvalue().splitlines()]


def calls(*requests, store=None, key=KEY):
    """Send each (method, path, keyword arguments for httpx) to one new service, in order."""

    async def run():
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        app.dependency_overrides[get_rota] = lambda: None
        if store is not None:
            app.dependency_overrides[get_store] = lambda: store
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        headers = {KEY_HEADER: key} if key is not None else {}
        async with httpx.AsyncClient(transport=transport, base_url="http://spec.test", headers=headers) as client:
            return [await client.request(method, path, **options) for method, path, options in requests]

    return asyncio.run(run())


# The request id.


@pytest.mark.parametrize("sent", ["tablet-7f3a9c21", "a" * 8, "A1-" * 21 + "x"])
def test_a_plain_request_id_from_the_caller_is_kept(sent):
    assert request_id_for(sent) == sent


@pytest.mark.parametrize(
    "sent",
    [None, "", "short", "a" * 65, "has space", "line\nbreak", '{"json": 1}', "caf\u00e9-1234"],
    ids=["missing", "empty", "short", "long", "space", "newline", "json", "not-ascii"],
)
def test_any_other_request_id_gets_a_new_one(sent):
    made = request_id_for(sent)
    assert NEW_ID.fullmatch(made)
    assert made != request_id_for(sent)


def test_the_answer_carries_the_request_id(lines):
    sent, made = calls(("GET", "/health", {"headers": {REQUEST_ID_HEADER: "tablet-7f3a9c21"}}), ("GET", "/health", {}))
    assert sent.headers[REQUEST_ID_HEADER] == "tablet-7f3a9c21"
    assert NEW_ID.fullmatch(made.headers[REQUEST_ID_HEADER])


# The log lines.


def test_every_request_has_one_request_line_with_what_happened(lines):
    calls(("POST", "/reports", {"json": GOOD}), ("GET", "/jobs/job-0042", {}), ("GET", "/jobs", {}))
    requests = [line for line in lines() if line["event"] == "request"]
    assert [(line["method"], line["path"], line["status"]) for line in requests] == [
        ("POST", "/reports", 201),
        ("GET", "/jobs/{job_id}", 404),
        ("GET", "/jobs", 200),
    ]
    for line in requests:
        assert line["level"] == "info"
        assert isinstance(line["duration_ms"], float) and line["duration_ms"] >= 0
        assert line["timestamp"].endswith("Z")
        assert NEW_ID.fullmatch(line["request_id"])
    assert len({line["request_id"] for line in requests}) == 3


def test_every_line_of_one_request_has_its_id(lines):
    [response] = calls(("POST", "/reports", {"json": GOOD, "headers": {REQUEST_ID_HEADER: "tablet-7f3a9c21"}}))
    assert [(line["event"], line["request_id"]) for line in lines()] == [
        ("job_reported", "tablet-7f3a9c21"),
        ("request", "tablet-7f3a9c21"),
    ]
    assert response.headers[REQUEST_ID_HEADER] == "tablet-7f3a9c21"


def test_the_id_of_one_request_never_reaches_the_next(lines):
    calls(
        ("GET", "/health", {"headers": {REQUEST_ID_HEADER: "first-request"}}),
        ("POST", "/reports", {"json": GOOD}),
    )
    first, reported, second = lines()
    assert first["request_id"] == "first-request"
    assert reported["request_id"] == second["request_id"] != "first-request"


def test_values_bound_before_a_request_never_reach_its_lines(lines):
    # httpx.ASGITransport runs the app in the test's own task, so values bound here are still bound when the request
    # starts, as values from an earlier request would be, until the middleware clears them.
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: SETTINGS

    async def one_request():
        structlog.contextvars.bind_contextvars(left_over="from before")
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://spec.test") as client:
            await client.get("/health")

    asyncio.run(one_request())
    [line] = lines()
    assert "left_over" not in line


def test_refused_and_bad_requests_are_logged_too(lines):
    calls(("POST", "/reports", {"json": GOOD}), key="wrong")
    calls(("POST", "/reports", {"json": {**GOOD, "room": SECRET}}))
    assert [line["status"] for line in lines()] == [401, 422]


def test_the_logs_never_hold_the_issue_the_key_or_the_query(lines):
    calls(
        ("POST", "/reports", {"json": {**GOOD, "issue": f"{SECRET} says the tap leaks"}}),
        ("GET", "/jobs", {"params": {"guest": SECRET}}),
    )
    text = json.dumps(lines())
    for leak in (SECRET, "tap leaks", KEY, "guest="):
        assert leak not in text


def test_the_log_gives_the_route_not_the_path_that_was_sent(lines):
    calls(("GET", f"/jobs/{SECRET}", {}), ("GET", f"/nowhere/{SECRET}", {}), ("GET", "/jobs/job-0042", {}))
    assert [(line["path"], line["status"]) for line in lines()] == [
        ("/jobs/{job_id}", 422),
        (UNMATCHED, 404),
        ("/jobs/{job_id}", 404),
    ]
    assert "Example" not in json.dumps(lines())


@pytest.mark.parametrize(("method", "path"), [("POST", "/reports"), ("GET", "/health")], ids=["report", "health-check"])
def test_a_body_over_the_limit_is_logged_as_413_and_the_answer_has_the_request_id(lines, method, path):
    body = b"{" + b" " * MAX_BODY + b"}"
    [response] = calls((method, path, {"content": body, "headers": {"Content-Type": "application/json"}}))
    assert response.status_code == 413
    [line] = [line for line in lines() if line["event"] == "request"]
    assert (line["path"], line["status"]) == (path, 413)
    assert response.headers[REQUEST_ID_HEADER] == line["request_id"]


class BrokenStore(JobStore):
    def add(self, report):
        raise RuntimeError(f"guest {SECRET}")


def test_an_unexpected_error_is_logged_with_status_500_and_its_type_only(lines):
    [response] = calls(("POST", "/reports", {"json": GOOD}), store=BrokenStore())
    assert response.status_code == 500
    assert response.json() == {"detail": BROKEN}
    logged = lines()
    request = [line for line in logged if line["event"] == "request"]
    assert [(line["path"], line["status"]) for line in request] == [("/reports", 500)]
    [error] = [line for line in logged if line["event"] == "unexpected_error"]
    assert (error["error"], error["level"]) == ("RuntimeError", "error")
    assert error["request_id"] == request[0]["request_id"]
    assert response.headers[REQUEST_ID_HEADER] == request[0]["request_id"]
    assert SECRET not in json.dumps(logged)


# The health checks.


def test_health_is_200_ok_with_no_key(lines):
    [response] = calls(("GET", "/health", {}), key=None)
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_ready_is_503_until_start_up_has_run(lines):
    [response] = calls(("GET", "/ready", {}), key=None)
    assert (response.status_code, response.json()) == (503, {"status": "not ready"})


def test_ready_follows_the_lifespan(lines, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ACME_SERVICE_API_KEY", KEY)
    monkeypatch.setenv("ACME_ROTA_API_KEY", "rota-spec-key")
    app = create_app()

    async def ask(client):
        response = await client.get("/ready")
        return response.status_code, response.json()["status"]

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://spec.test") as client:
            before = await ask(client)
            async with app.router.lifespan_context(app):
                during = await ask(client)
                job = await client.post("/reports", json=GOOD, headers={KEY_HEADER: KEY})
            after = await ask(client)
            return before, during, job.status_code, after

    assert asyncio.run(run()) == ((503, "not ready"), (200, "ready"), 201, (503, "not ready"))
    assert app.state.rota.client.is_closed
    events = [line["event"] for line in lines()]
    assert events.index("service_started") < events.index("service_stopping")


def test_the_health_checks_are_in_the_openapi_description_without_the_key(lines):
    [response] = calls(("GET", "/openapi.json", {}), key=None)
    paths = response.json()["paths"]
    assert "security" not in paths["/health"]["get"]
    assert "security" not in paths["/ready"]["get"]
    assert paths["/ready"]["get"]["responses"]["503"]["description"] == "Not ready for requests yet"
