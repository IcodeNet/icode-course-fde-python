"""Your own property-based tests for step 3.3: rules that hold for every input Hypothesis generates.

The step's own tests, in test_main.py, run this file on your code and on copies with a bug planted in each.
"""

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from main import Report, answer

GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}

# Characters that a person cannot see: control (Cc) and format (Cf) characters, and spaces (Zs).
invisible = st.text(st.characters(categories=["Cc", "Cf", "Zs"]))
# Text of 3 to 200 letters (L) and digits (N), in any alphabet. Any text at all, for now: narrow it (Hands-on, 2).
readable = st.text()
# Any value that JSON can hold, nested a little.
json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(),
    lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(), inner, max_size=3),
    max_leaves=5,
)
# A request body: a JSON object whose names are the report's fields or any text, with any values.
bodies = st.dictionaries(st.sampled_from(sorted(GOOD) + ["guest_in_room"]) | st.text(), json_values)


# 1. For any `invisible` issue, Report.model_validate raises ValidationError.
@given(invisible)
def test_an_issue_that_no_one_can_see_is_refused(issue):
    raise NotImplementedError("Not implemented: test_an_issue_that_no_one_can_see_is_refused")


# 2. For any `readable` issue, the report is accepted, and its issue is exactly the text that was sent.
@given(readable)
def test_an_issue_of_letters_and_digits_is_accepted_as_sent(issue):
    raise NotImplementedError("Not implemented: test_an_issue_of_letters_and_digits_is_accepted_as_sent")


# 3. For any of the `bodies`, sent as JSON text, answer gives 201 Created with a job, or 422 Unprocessable Content
# with errors: it never raises.
@given(bodies)
def test_every_body_gets_a_job_or_a_list_of_problems_never_a_crash(body):
    raise NotImplementedError("Not implemented: test_every_body_gets_a_job_or_a_list_of_problems_never_a_crash")
