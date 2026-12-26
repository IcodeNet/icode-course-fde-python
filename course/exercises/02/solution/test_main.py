"""Tests for step 0.2. They use the synthetic Acme Riverside Hotel's reports only."""

import pytest

from main import ROOMS, TONIGHT, Job, NeedsCheck, first_script, read_all, read_report

# The first script's three failures. These tests pass from the start: they show the problem that read_report solves.


def test_first_script_crashes_on_a_report_with_no_room_number():
    with pytest.raises(ValueError, match="not enough values to unpack"):
        first_script(["kettle not working - normal"])


def test_first_script_accepts_a_room_that_does_not_exist():
    assert "999" not in ROOMS
    assert first_script(["Room 999 - no hot water - urgent"]) == [
        {"room": "999", "issue": "no hot water", "urgency": "urgent"}
    ]


def test_first_script_crashes_on_a_report_in_capitals_with_no_urgency():
    with pytest.raises(ValueError, match="not enough values to unpack"):
        first_script(["ROOM 312 - AIR CONDITIONING NOT WORKING"])


def test_first_script_misreads_capitals_even_with_an_urgency():
    assert first_script(["ROOM 312 - AIR CONDITIONING NOT WORKING - URGENT"]) == [
        {"room": "ROOM 312", "issue": "AIR CONDITIONING NOT WORKING", "urgency": "URGENT"}
    ]


def test_one_bad_report_loses_the_whole_night():
    with pytest.raises(ValueError):
        first_script(TONIGHT)


# read_report and read_all: the specification you implement.


def test_a_good_report_is_a_job():
    assert read_report("Room 214 - leaking tap in the bathroom - urgent") == Job(
        room="214", issue="leaking tap in the bathroom", urgency="urgent"
    )


def test_a_report_with_no_room_number_needs_a_check():
    assert read_report("kettle not working - normal") == NeedsCheck("kettle not working - normal", "no room number")


def test_a_room_that_does_not_exist_needs_a_check():
    report = "Room 999 - no hot water - urgent"
    assert read_report(report) == NeedsCheck(report, "room 999 does not exist")


def test_capitals_do_not_hide_the_room_and_a_missing_urgency_needs_a_check():
    report = "ROOM 312 - AIR CONDITIONING NOT WORKING"
    assert read_report(report) == NeedsCheck(report, "no urgency")


def test_capitals_are_read_and_the_urgency_is_kept_in_lower_case():
    assert read_report("ROOM 312 - AIR CONDITIONING NOT WORKING - URGENT") == Job(
        room="312", issue="AIR CONDITIONING NOT WORKING", urgency="urgent"
    )


def test_an_urgency_that_is_not_on_the_list_needs_a_check():
    report = "Room 215 - shower drains slowly - asap"
    assert read_report(report) == NeedsCheck(report, "no urgency")


def test_a_report_with_no_issue_needs_a_check():
    assert read_report("Room 215 - urgent") == NeedsCheck("Room 215 - urgent", "no issue")


def test_spaces_around_the_parts_do_not_matter():
    assert read_report("  room   102 -  broken lamp  - Low ") == Job(room="102", issue="broken lamp", urgency="low")


def test_an_issue_may_contain_the_separator():
    assert read_report("Room 201 - tap - hot side only - normal") == Job(
        room="201", issue="tap - hot side only", urgency="normal"
    )


def test_the_rooms_can_be_given():
    assert read_report("Room 999 - no hot water - urgent", rooms=frozenset({"999"})) == Job(
        room="999", issue="no hot water", urgency="urgent"
    )


def test_read_all_keeps_every_good_report_and_lists_the_rest_in_order():
    jobs, to_check = read_all(TONIGHT)
    assert jobs == [
        Job(room="214", issue="leaking tap in the bathroom", urgency="urgent"),
        Job(room="101", issue="wardrobe door sticks", urgency="low"),
        Job(room="202", issue="TV remote missing", urgency="low"),
    ]
    assert [item.reason for item in to_check] == ["no room number", "room 999 does not exist", "no urgency"]
    assert [item.report for item in to_check] == [TONIGHT[2], TONIGHT[3], TONIGHT[4]]


def test_read_all_of_nothing_is_nothing():
    assert read_all([]) == ([], [])
