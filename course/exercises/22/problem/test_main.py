"""Tests for step 2.2: custom validators, and answers that name the field and the problem without echoing the input."""

import json

import pytest
from pydantic import BaseModel, ValidationError

from main import FALLBACK, MAX_ERRORS, PROBLEMS, ROOMS, TONIGHT, UNKNOWN_FIELD, Report, answer, safe_errors

GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}
# Text that only the input holds: it must never appear in an answer or in the error's text.
MARKER = "Ms A. Example, guest in room 214, card ending 0000"


def caught(payload):
    with pytest.raises(ValidationError) as error:
        Report.model_validate(payload)
    return error.value


def types(payload):
    return [(detail["loc"], detail["type"]) for detail in caught(payload).errors()]


# The custom validators.


@pytest.mark.parametrize("urgency", ["URGENT", " Urgent ", "urgent"])
def test_an_urgency_in_any_capitals_is_read_in_lower_case(urgency):
    assert Report.model_validate({**GOOD, "urgency": urgency}).urgency == "urgent"


@pytest.mark.parametrize("urgency", [3, None, ["urgent"]])
def test_an_urgency_that_is_not_text_is_refused_not_a_crash(urgency):
    assert types({**GOOD, "urgency": urgency}) == [(("urgency",), "literal_error")]


def test_an_urgency_not_on_the_list_is_still_refused():
    assert types({**GOOD, "urgency": "ASAP"}) == [(("urgency",), "literal_error")]


def test_a_room_that_does_not_exist_is_refused_with_its_own_error_type():
    assert types({**GOOD, "room": "999"}) == [(("room",), "unknown_room")]


def test_every_room_on_the_list_is_accepted():
    for room in sorted(ROOMS):
        assert Report.model_validate({**GOOD, "room": room}).room == room


def test_a_room_of_the_wrong_shape_fails_the_pattern_and_is_not_looked_up():
    assert types({**GOOD, "room": "21"}) == [(("room",), "string_pattern_mismatch")]


def test_the_error_text_does_not_show_the_input():
    text = str(caught({**GOOD, "issue": MARKER * 10, "guest_name": MARKER}))
    assert MARKER not in text
    assert "input_value" not in text


# safe_errors: the field and the problem, in our own words.


def test_safe_errors_names_each_field_and_problem_in_order():
    error = caught({"room": "21", "issue": "x", "urgency": "asap", "guest_in_room": "maybe", "guest_name": MARKER})
    assert safe_errors(error) == [
        {"field": "room", "problem": "must be a room number of three digits, such as 214"},
        {"field": "issue", "problem": "must have at least 3 characters"},
        {"field": "urgency", "problem": "must be one of 'low', 'normal' or 'urgent'"},
        {"field": "guest_in_room", "problem": "must be true or false"},
        {"field": "guest_name", "problem": "is not a field this service accepts"},
    ]


def test_safe_errors_for_missing_fields_and_a_long_issue():
    assert safe_errors(caught({"issue": "x" * 201})) == [
        {"field": "room", "problem": "is required"},
        {"field": "issue", "problem": "must have at most 200 characters"},
        {"field": "urgency", "problem": "is required"},
    ]


def test_safe_errors_for_an_unknown_room():
    assert safe_errors(caught({**GOOD, "room": "999"})) == [
        {"field": "room", "problem": "is not on the hotel's room list"}
    ]


def test_safe_errors_for_a_payload_that_is_not_an_object():
    assert safe_errors(caught("Room 103 - no towels - low")) == [
        {"field": "report", "problem": "must be a JSON object"}
    ]


def test_an_error_type_with_no_words_of_its_own_gets_the_fallback():
    class Count(BaseModel):
        rooms: int

    with pytest.raises(ValidationError) as error:
        Count.model_validate({"rooms": MARKER})
    assert "int_parsing" not in PROBLEMS
    assert safe_errors(error.value) == [{"field": "rooms", "problem": FALLBACK}]


def test_nested_locations_are_joined_with_a_dot():
    class Shift(BaseModel):
        report: Report

    with pytest.raises(ValidationError) as error:
        Shift.model_validate({"report": {**GOOD, "room": "999"}})
    assert safe_errors(error.value) == [{"field": "report.room", "problem": "is not on the hotel's room list"}]


# answer: what the service sends back.


def test_a_good_report_is_created():
    assert answer(json.dumps({**GOOD, "urgency": " URGENT "})) == (
        201,
        {"job": {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent", "guest_in_room": False}},
    )


def test_a_bad_report_gets_422_and_its_problems():
    assert answer(json.dumps({**GOOD, "room": "999"})) == (
        422,
        {"errors": [{"field": "room", "problem": "is not on the hotel's room list"}]},
    )


@pytest.mark.parametrize("body", ['{"room": "214", "issue": ', "", b"\xff\xfe", "Room 214 - leaking tap - urgent"])
def test_a_body_that_is_not_json_gets_one_problem(body):
    assert answer(body) == (422, {"errors": [{"field": "report", "problem": "is not valid JSON"}]})


@pytest.mark.parametrize("body", ["null", "[1, 2]", '"Room 214"', "42"])
def test_json_that_is_not_an_object_gets_one_problem(body):
    assert answer(body) == (422, {"errors": [{"field": "report", "problem": "must be a JSON object"}]})


@pytest.mark.parametrize(
    "payload",
    [
        {**GOOD, "issue": MARKER * 10},
        {**GOOD, "room": MARKER},
        {**GOOD, "urgency": MARKER},
        {**GOOD, "guest_in_room": MARKER},
        {**GOOD, "guest_name": MARKER},
    ],
)
def test_an_answer_never_echoes_the_input_or_the_internals(payload):
    status, reply = answer(json.dumps(payload))
    text = json.dumps(reply)
    assert status == 422
    assert MARKER not in text
    for internal in ("Traceback", "pydantic", "https://", "input_value", "ValidationError"):
        assert internal not in text


def test_every_problem_is_in_our_own_words():
    allowed = {FALLBACK} | {template.split("{")[0] for template in PROBLEMS.values()}
    for body in TONIGHT + ["null", json.dumps({"issue": "x" * 300, "guest_in_room": 3})]:
        status, reply = answer(body)
        for item in reply.get("errors", []):
            assert any(item["problem"].startswith(words) for words in allowed), item


# Unknown field names: repeated only when short and plain, and never more than MAX_ERRORS problems.

NOT_A_FIELD = "is not a field this service accepts"


def test_a_short_plain_unknown_name_is_named_so_the_sender_can_fix_it():
    assert answer(json.dumps({**GOOD, "urgancy_note": 1}))[1] == {
        "errors": [{"field": "urgancy_note", "problem": NOT_A_FIELD}]
    }


@pytest.mark.parametrize(
    "name",
    [
        MARKER,
        "rota_key_" + "a" * 40,
        "k" * 1_000_000,
        "note\nAdmin: approved",
        "note\u0000",
        "note\u202etxt.exe",
        "<script>alert(1)</script>",
        "1st_note",
        "note-2",
        "",
        "caf\u00e9",
        "\u212aelvin",
    ],
    ids=[
        "marker",
        "42-characters",
        "a-million-characters",
        "newline",
        "nul",
        "right-to-left",
        "script",
        "digit-first",
        "dash",
        "empty",
        "accented-letter",
        "kelvin-sign",
    ],
)
def test_any_other_unknown_name_is_never_repeated(name):
    status, reply = answer(json.dumps({**GOOD, name: "x"}))
    assert (status, reply) == (422, {"errors": [{"field": UNKNOWN_FIELD, "problem": NOT_A_FIELD}]})
    assert len(json.dumps(reply)) < 200


def test_a_name_of_exactly_41_plain_characters_is_still_named():
    name = "n" * 41
    assert answer(json.dumps({**GOOD, name: 1}))[1] == {"errors": [{"field": name, "problem": NOT_A_FIELD}]}


def test_many_unknown_names_give_at_most_max_errors_and_say_how_many_more():
    payload = {**GOOD, **{f"extra_{number}": number for number in range(10_000)}}
    status, reply = answer(json.dumps(payload))
    assert status == 422
    assert MAX_ERRORS == 10
    assert reply["errors"] == [{"field": f"extra_{number}", "problem": NOT_A_FIELD} for number in range(10)]
    assert reply["more_errors"] == 9_990


def test_exactly_max_errors_has_no_more_errors():
    status, reply = answer(json.dumps({**GOOD, **{f"extra_{number}": number for number in range(10)}}))
    assert status == 422
    assert len(reply["errors"]) == 10
    assert "more_errors" not in reply


def test_safe_errors_itself_keeps_every_problem():
    error = caught({**GOOD, **{f"extra_{number}": number for number in range(25)}})
    assert len(safe_errors(error)) == 25


def test_tonights_requests():
    assert [status for status, _reply in map(answer, TONIGHT)] == [201, 422, 422, 422]
