"""Tests for step 5.1: the maintenance service's two endpoints and its OpenAPI description.

Every test calls the service in memory, through httpx.ASGITransport: no server starts and no network is used.
Step 5.4 explains how this works.
"""

import asyncio

import httpx
import pytest

from main import NO_SUCH_JOB, JobStore, create_app

GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
JOB = {**GOOD, "id": "job-0001", "status": "reported", "guest_in_room": False}


def calls(*requests, store=None):
    """Send each (method, path, json) to one new service, in order, and give back the responses."""

    async def run():
        transport = httpx.ASGITransport(app=create_app(store))
        async with httpx.AsyncClient(transport=transport, base_url="http://maintenance.acme-hotels.test") as client:
            return [await client.request(method, path, json=body) for method, path, body in requests]

    return asyncio.run(run())


def test_a_good_report_is_201_created_with_the_job_and_its_address():
    [response] = calls(("POST", "/reports", GOOD))
    assert response.status_code == 201
    assert response.json() == JOB
    assert response.headers["Location"] == "/jobs/job-0001"


def test_the_report_is_read_by_the_rules_of_step_2_2():
    [response] = calls(("POST", "/reports", {**GOOD, "urgency": " URGENT ", "guest_in_room": True}))
    assert response.status_code == 201
    assert response.json() == {**JOB, "guest_in_room": True}


def test_each_job_gets_the_next_id_and_goes_into_the_store():
    store = JobStore()
    first, second = calls(("POST", "/reports", GOOD), ("POST", "/reports", {**GOOD, "room": "312"}), store=store)
    assert (first.json()["id"], second.json()["id"]) == ("job-0001", "job-0002")
    assert sorted(store.jobs) == ["job-0001", "job-0002"]
    assert store.jobs["job-0002"].room == "312"


def test_a_job_can_be_read_back_by_its_id():
    _, response = calls(("POST", "/reports", GOOD), ("GET", "/jobs/job-0001", None))
    assert response.status_code == 200
    assert response.json() == JOB


def test_a_job_that_does_not_exist_is_404_and_the_answer_does_not_repeat_the_id():
    [response] = calls(("GET", "/jobs/job-0042", None))
    assert response.status_code == 404
    assert response.json() == {"detail": NO_SUCH_JOB}
    assert "0042" not in response.text


def test_after_job_9999_comes_job_10000_and_it_can_be_read_back():
    store = JobStore()
    store.made = 9998
    last_short, first_long, found = calls(
        ("POST", "/reports", GOOD), ("POST", "/reports", GOOD), ("GET", "/jobs/job-10000", None), store=store
    )
    assert (last_short.json()["id"], first_long.json()["id"]) == ("job-9999", "job-10000")
    assert first_long.headers["Location"] == "/jobs/job-10000"
    assert (found.status_code, found.json()["id"]) == (200, "job-10000")


@pytest.mark.parametrize("job_id", ["42", "job-42", "JOB-0001", "job-00001", "job-01000"])
def test_an_id_of_the_wrong_shape_is_422(job_id):
    [response] = calls(("GET", f"/jobs/{job_id}", None))
    assert response.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {**GOOD, "room": "999"},
        {**GOOD, "issue": "x"},
        {**GOOD, "urgency": "asap"},
        {**GOOD, "guest_name": "Ms A. Example"},
        {"room": "214"},
        ["not", "a", "report"],
    ],
    ids=["room-not-on-the-list", "issue-too-short", "urgency-not-on-the-list", "unknown-field", "missing", "list"],
)
def test_a_bad_report_is_422_and_makes_no_job(body):
    store = JobStore()
    [response] = calls(("POST", "/reports", body), store=store)
    assert response.status_code == 422
    assert store.jobs == {}


def test_only_the_two_endpoints_exist():
    wrong_method, unknown = calls(("GET", "/reports", None), ("GET", "/rooms", None))
    assert wrong_method.status_code == 405
    assert unknown.status_code == 404


# The OpenAPI description: what FastAPI generates from the endpoints and their models.


def openapi():
    [response] = calls(("GET", "/openapi.json", None))
    assert response.status_code == 200
    return response.json()


def test_the_description_names_the_service():
    info = openapi()["info"]
    assert info["title"] == "Acme Riverside Hotel maintenance service"
    assert info["version"] == "0.1.0"


def test_the_description_lists_the_endpoints_and_their_answers():
    paths = openapi()["paths"]
    assert sorted(paths) == ["/jobs/{job_id}", "/reports"]
    post = paths["/reports"]["post"]
    assert post["requestBody"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/Report"}
    assert post["responses"]["201"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/Job"}
    assert "200" not in post["responses"]
    get = paths["/jobs/{job_id}"]["get"]
    assert get["responses"]["200"]["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/Job"}
    assert get["responses"]["404"]["description"] == "No job has this id"


def test_the_description_carries_the_field_rules_of_the_report():
    report = openapi()["components"]["schemas"]["Report"]
    assert report["required"] == ["room", "issue", "urgency"]
    assert report["properties"]["room"]["pattern"] == "^[0-9]{3}$"
    assert report["properties"]["urgency"]["enum"] == ["low", "normal", "urgent"]
    assert report["additionalProperties"] is False
