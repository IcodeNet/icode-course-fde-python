"""Your own tests for step 3.1: a fixture, and parametrised cases for job_priority and for the service's answer.

The step's own tests, in test_main.py, run this file on your code, and again on copies of main.py with a bug planted
in each. Every planted bug must make at least one of these tests fail.
"""

import json

import pytest

from main import Report, answer, job_priority


@pytest.fixture
def good() -> dict[str, object]:
    """A report that passes every rule. Each test changes one field of its own copy."""
    return {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent", "guest_in_room": False}


@pytest.mark.parametrize(
    ("urgency", "guest_in_room", "place"),
    [
        ("urgent", True, 1),
        ("urgent", False, 2),
        ("normal", True, 3),
        ("normal", False, 4),
        ("low", True, 5),
        ("low", False, 6),
    ],
)
def test_job_priority(good, urgency, guest_in_room, place):
    report = Report.model_validate({**good, "urgency": urgency, "guest_in_room": guest_in_room})
    assert job_priority(report) == place


def test_a_good_report_becomes_a_job(good):
    status, reply = answer(json.dumps(good))
    assert status == 201
    assert reply == {"job": good}


@pytest.mark.parametrize("urgency", ["URGENT", " Urgent ", "urgent"])
def test_an_urgency_in_any_capitals_is_read(good, urgency):
    status, reply = answer(json.dumps({**good, "urgency": urgency}))
    assert status == 201
    assert reply == {"job": {**good, "urgency": "urgent"}}


@pytest.mark.parametrize(
    ("change", "field", "problem"),
    [
        ({"room": "999"}, "room", "is not on the hotel's room list"),
        ({"room": "21"}, "room", "must be a room number of three digits, such as 214"),
        ({"issue": "x"}, "issue", "must have at least 3 characters"),
        ({"urgency": "asap"}, "urgency", "must be one of 'low', 'normal' or 'urgent'"),
        ({"urgancy": "low"}, "urgancy", "is not a field this service accepts"),
    ],
    ids=["room-not-on-the-list", "room-of-two-digits", "issue-too-short", "urgency-not-on-the-list", "unknown-field"],
)
def test_a_bad_report_gets_422_with_the_field_and_the_problem(good, change, field, problem):
    status, reply = answer(json.dumps({**good, **change}))
    assert status == 422
    assert reply == {"errors": [{"field": field, "problem": problem}]}
