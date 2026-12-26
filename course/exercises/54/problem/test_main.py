"""Tests for step 5.3: safe 422 and 500 answers, and the limit on the size of a request body.

Every test calls the service in memory, through httpx.ASGITransport, with test settings given by
app.dependency_overrides. raise_app_exceptions=False lets a test see the 500 answer that a caller would get, instead
of the error itself. No test reaches the network.
"""

import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr

from main import (
    BROKEN,
    KEY_HEADER,
    MAX_BODY,
    MAX_ERRORS,
    NO_KEY,
    NO_SUCH_JOB,
    UNKNOWN_FIELD,
    JobStore,
    Settings,
    create_app,
    get_rota,
    get_settings,
    get_store,
    safe_errors,
)

KEY = "spec-key-0123456789"
SETTINGS = Settings(service_api_key=SecretStr(KEY), rota_api_key=SecretStr("rota-spec-key"))
GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
# Words that must never come back in an answer: they stand for a guest's name or another secret in a report.
SECRET = "Ms A. Example"


def calls(*requests, store=None, key=KEY):
    """Send each (method, path, keyword arguments for httpx) to one new service, in order, with `key`."""

    async def run():
        app = create_app()
        app.dependency_overrides[get_settings] = lambda: SETTINGS
        # No test here reaches the rota system: a request that would ask it fails validation first.
        app.dependency_overrides[get_rota] = lambda: None
        if store is not None:
            app.dependency_overrides[get_store] = lambda: store
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        headers = {KEY_HEADER: key} if key is not None else {}
        async with httpx.AsyncClient(
            transport=transport, base_url="http://maintenance.acme-hotels.test", headers=headers
        ) as client:
            return [await client.request(method, path, **options) for method, path, options in requests]

    return asyncio.run(run())


def post(body, store=None):
    [response] = calls(("POST", "/reports", {"json": body}), store=store)
    return response


def raw(content, store=None, **headers):
    options = {"content": content, "headers": {"Content-Type": "application/json", **headers}}
    [response] = calls(("POST", "/reports", options), store=store)
    return response


# 422 Unprocessable Content: each problem with its field and its words, never the input.


@pytest.mark.parametrize(
    ("change", "errors"),
    [
        ({"room": "999"}, [{"field": "room", "problem": "is not on the hotel's room list"}]),
        ({"room": "21"}, [{"field": "room", "problem": "must be a room number of three digits, such as 214"}]),
        ({"issue": "x"}, [{"field": "issue", "problem": "must have at least 3 characters"}]),
        ({"issue": "x" * 201}, [{"field": "issue", "problem": "must have at most 200 characters"}]),
        ({"urgency": "asap"}, [{"field": "urgency", "problem": "must be one of 'low', 'normal' or 'urgent'"}]),
        ({"guest_in_room": "maybe"}, [{"field": "guest_in_room", "problem": "must be true or false"}]),
        ({"room": 214}, [{"field": "room", "problem": "must be text"}]),
        ({"guest_name": SECRET}, [{"field": "guest_name", "problem": "is not a field this service accepts"}]),
        (
            {"room": None, "issue": None},
            [{"field": "room", "problem": "must be text"}, {"field": "issue", "problem": "must be text"}],
        ),
    ],
    ids=[
        "room-not-on-the-list",
        "room-pattern",
        "issue-short",
        "issue-long",
        "urgency",
        "guest",
        "room-number",
        "extra",
        "two",
    ],
)
def test_a_bad_report_is_422_with_each_field_and_its_problem(change, errors):
    response = post({**GOOD, **change})
    assert response.status_code == 422
    assert response.json() == {"errors": errors}


def test_a_missing_field_is_named():
    response = post({"room": "214"})
    assert response.json() == {
        "errors": [{"field": "issue", "problem": "is required"}, {"field": "urgency", "problem": "is required"}]
    }


@pytest.mark.parametrize(
    "change",
    [{"issue": f"{SECRET} says the tap leaks " * 20}, {"room": SECRET}, {"urgency": SECRET}, {"guest_in_room": SECRET}],
    ids=["issue", "room", "urgency", "guest_in_room"],
)
def test_a_422_answer_never_repeats_the_input(change):
    response = post({**GOOD, **change})
    assert response.status_code == 422
    assert SECRET not in response.text
    assert "input" not in response.json()["errors"][0]


def test_a_field_name_that_is_not_plain_is_unknown_field():
    response = post({**GOOD, f"<script>{SECRET}</script>": 1, "x" * 50: 2})
    assert response.json()["errors"] == [
        {"field": UNKNOWN_FIELD, "problem": "is not a field this service accepts"},
        {"field": UNKNOWN_FIELD, "problem": "is not a field this service accepts"},
    ]
    assert SECRET not in response.text


def test_at_most_max_errors_are_listed_and_the_rest_are_counted():
    extra = {f"extra_{number}": number for number in range(MAX_ERRORS + 2)}
    reply = post({**GOOD, **extra}).json()
    assert len(reply["errors"]) == MAX_ERRORS
    assert reply["errors"][0] == {"field": "extra_0", "problem": "is not a field this service accepts"}
    assert reply["more_errors"] == 2


def test_exactly_max_errors_has_no_count():
    extra = {f"extra_{number}": number for number in range(MAX_ERRORS)}
    assert "more_errors" not in post({**GOOD, **extra}).json()


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b'{"room": "312", "issue": "air conditioning not working", "urgency": ', "is not valid JSON"),
        (b"\xff\xfe", "is not valid JSON"),
        (b'["not", "a", "report"]', "must be a JSON object"),
        (b'"' + SECRET.encode() + b'"', "must be a JSON object"),
    ],
    ids=["cut-off", "not-text", "list", "text"],
)
def test_a_body_that_is_not_a_report_is_about_the_report(content, problem):
    response = raw(content)
    assert response.status_code == 422
    assert response.json() == {"errors": [{"field": "report", "problem": problem}]}
    assert SECRET not in response.text


@pytest.mark.parametrize(
    ("path", "field", "problem"),
    [
        ("/jobs/job-42", "job_id", "must be a job id, such as job-0001"),
        ("/on-shift/tomorrow", "day", "must be a date, such as 2026-12-28"),
    ],
)
def test_a_bad_path_is_422_about_its_parameter(path, field, problem):
    [response] = calls(("GET", path, {}))
    assert response.status_code == 422
    assert response.json() == {"errors": [{"field": field, "problem": problem}]}


def test_safe_errors_reads_fastapi_locations():
    errors = [
        {"type": "missing", "loc": ("body", "urgency"), "msg": "Field required", "input": {}},
        {"type": "json_invalid", "loc": ("body", 12), "msg": "JSON decode error", "input": {}, "ctx": {"error": "x"}},
        {"type": "string_pattern_mismatch", "loc": ("query", "shelf"), "msg": "...", "input": SECRET},
        {"type": "something_new", "loc": ("header", "x-api-key"), "msg": SECRET, "input": SECRET},
        {"type": "missing", "loc": ("body", "items", 2, "name"), "msg": "Field required", "input": {}},
        {"type": "model_attributes_type", "loc": ("body",), "msg": SECRET, "input": SECRET},
    ]
    assert safe_errors(errors) == [
        {"field": "urgency", "problem": "is required"},
        {"field": "report", "problem": "is not valid JSON"},
        {"field": "shelf", "problem": "is not valid"},
        {"field": UNKNOWN_FIELD, "problem": "is not valid"},
        {"field": "items.2.name", "problem": "is required"},
        {"field": "report", "problem": "must be a JSON object"},
    ]


def test_a_bad_report_makes_no_job():
    store = JobStore()
    post({**GOOD, "room": "999"}, store=store)
    assert store.jobs == {}


# 413 Content Too Large: a body over MAX_BODY bytes is refused before it is read in full.


def padded(size):
    """A good report, as JSON of exactly `size` bytes: spaces at the end are allowed in JSON."""
    body = json.dumps(GOOD).encode()
    return body + b" " * (size - len(body))


def test_a_body_of_exactly_max_body_bytes_is_accepted():
    response = raw(padded(MAX_BODY))
    assert response.status_code == 201


def test_a_body_one_byte_over_max_body_is_413_and_makes_no_job():
    store = JobStore()
    response = raw(padded(MAX_BODY + 1), store=store)
    assert response.status_code == 413
    assert store.jobs == {}


def test_a_body_sent_in_pieces_with_no_length_is_413_too():
    async def pieces():
        for _ in range(MAX_BODY // 1024 + 2):
            yield b" " * 1024

    store = JobStore()
    response = raw(pieces(), store=store)
    assert response.status_code == 413
    assert "Content-Length" not in response.request.headers
    assert store.jobs == {}


def test_a_large_body_never_comes_back_in_the_answer():
    response = raw(padded(MAX_BODY + 1).replace(b"leaking tap", SECRET.encode()))
    assert response.status_code == 413
    assert SECRET not in response.text
    assert len(response.content) < 100


# 500 Internal Server Error: the same few words, whatever went wrong.


class BrokenStore(JobStore):
    def add(self, report):
        raise RuntimeError(f"database password hunter2; guest {SECRET} in room {report.room}")


def test_an_unexpected_error_is_500_with_no_detail_of_what_went_wrong():
    response = post(GOOD, store=BrokenStore())
    assert response.status_code == 500
    assert response.json() == {"detail": BROKEN}
    for leak in ("hunter2", SECRET, "RuntimeError", "Traceback", "main.py"):
        assert leak not in response.text


# The answers that FastAPI's HTTPException gives are already safe, and stay as they are.


def test_other_error_answers_keep_their_detail():
    store = JobStore()
    unknown_job, wrong_method, no_page = calls(
        ("GET", "/jobs/job-0042", {}), ("GET", "/reports", {}), ("GET", "/nowhere", {}), store=store
    )
    assert (unknown_job.status_code, unknown_job.json()) == (404, {"detail": NO_SUCH_JOB})
    assert wrong_method.status_code == 405
    assert no_page.status_code == 404
    [refused] = calls(("POST", "/reports", {"json": GOOD}), key="wrong")
    assert (refused.status_code, refused.json()) == (401, {"detail": NO_KEY})
