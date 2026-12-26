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
    raise NotImplementedError("Not implemented: good")


# 1. One parametrised test of job_priority: a case for each urgency, with and without a guest in the room.
def test_job_priority(good):
    raise NotImplementedError("Not implemented: test_job_priority")


# 2. The good report becomes a job: status 201 Created and the report itself.
def test_a_good_report_becomes_a_job(good):
    raise NotImplementedError("Not implemented: test_a_good_report_becomes_a_job")


# 3. Parametrised: an urgency in any capitals, with spaces around it, is read as "urgent".
def test_an_urgency_in_any_capitals_is_read(good):
    raise NotImplementedError("Not implemented: test_an_urgency_in_any_capitals_is_read")


# 4. Parametrised: each bad report gets 422 Unprocessable Content and exactly one problem, with its field and its words.
def test_a_bad_report_gets_422_with_the_field_and_the_problem(good):
    raise NotImplementedError("Not implemented: test_a_bad_report_gets_422_with_the_field_and_the_problem")
