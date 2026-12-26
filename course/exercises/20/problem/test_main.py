"""Tests for step 2.1: the rules of a maintenance report, written once as a Pydantic model."""

import pytest
from pydantic import ValidationError

from main import TONIGHT, Rejected, Report, read_batch

GOOD = {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}


def error_types(payload):
    """{field: error type} for a payload that breaks the rules, such as {"room": "string_pattern_mismatch"}."""
    with pytest.raises(ValidationError) as caught:
        Report.model_validate(payload)
    return {".".join(str(part) for part in error["loc"]) or "report": error["type"] for error in caught.value.errors()}


def test_a_good_report_becomes_a_model():
    report = Report.model_validate(GOOD)
    assert (report.room, report.issue, report.urgency, report.guest_in_room) == (
        "214",
        "leaking tap in the bathroom",
        "urgent",
        False,
    )


def test_spaces_around_text_are_removed():
    report = Report.model_validate({**GOOD, "issue": "  wardrobe door sticks  ", "room": " 101 "})
    assert (report.room, report.issue) == ("101", "wardrobe door sticks")


def test_yes_from_the_tablet_is_read_as_true():
    assert Report.model_validate({**GOOD, "guest_in_room": "yes"}).guest_in_room is True


@pytest.mark.parametrize("room", ["21a", "2140", "21", "", "٢١٤"])
def test_a_room_is_exactly_three_digits_from_0_to_9(room):
    assert error_types({**GOOD, "room": room}) == {"room": "string_pattern_mismatch"}


def test_a_room_sent_as_a_number_is_refused():
    assert error_types({**GOOD, "room": 214}) == {"room": "string_type"}


@pytest.mark.parametrize(
    ("issue", "problem"), [("ok", "string_too_short"), ("   x  ", "string_too_short"), ("x" * 201, "string_too_long")]
)
def test_an_issue_has_3_to_200_characters(issue, problem):
    assert error_types({**GOOD, "issue": issue}) == {"issue": problem}


def test_issues_of_3_and_200_characters_are_accepted():
    assert Report.model_validate({**GOOD, "issue": "tap"}).issue == "tap"
    assert len(Report.model_validate({**GOOD, "issue": "x" * 200}).issue) == 200


@pytest.mark.parametrize("urgency", ["asap", "URGENT", "", "high"])
def test_an_urgency_is_one_of_three_words(urgency):
    assert error_types({**GOOD, "urgency": urgency}) == {"urgency": "literal_error"}


def test_every_urgency_on_the_tablet_is_accepted():
    for urgency in ("low", "normal", "urgent"):
        assert Report.model_validate({**GOOD, "urgency": urgency}).urgency == urgency


def test_a_misspelt_field_name_is_refused_not_dropped():
    payload = {"room": "312", "issue": "air conditioning not working", "urgancy": "normal"}
    assert error_types(payload) == {"urgancy": "extra_forbidden", "urgency": "missing"}


def test_a_missing_field_is_named():
    assert error_types({"issue": "kettle not working", "urgency": "normal"}) == {"room": "missing"}


def test_a_report_cannot_be_changed_once_it_is_made():
    report = Report.model_validate(GOOD)
    with pytest.raises(ValidationError):
        report.urgency = "low"
    assert report.urgency == "urgent"


def test_tonights_batch():
    reports, rejected = read_batch(TONIGHT)
    assert [(report.room, report.issue, report.urgency, report.guest_in_room) for report in reports] == [
        ("214", "leaking tap in the bathroom", "urgent", True),
        ("101", "wardrobe door sticks", "low", False),
        ("999", "no hot water", "urgent", False),
    ]
    assert rejected == [
        Rejected(2, ("room",)),
        Rejected(3, ("urgancy", "urgency")),
        Rejected(4, ("room",)),
        Rejected(5, ("urgency",)),
        Rejected(6, ("report",)),
    ]


def test_each_field_is_listed_once_and_sorted():
    _reports, rejected = read_batch([{"urgency": "asap", "room": "21a", "colour": "red", "extra": 1}])
    assert rejected == [Rejected(0, ("colour", "extra", "issue", "room", "urgency"))]


def test_an_empty_batch_is_empty():
    assert read_batch([]) == ([], [])


def test_read_batch_returns_report_models():
    reports, _rejected = read_batch([GOOD])
    assert reports == [Report.model_validate(GOOD)]
    assert isinstance(reports[0], Report)
