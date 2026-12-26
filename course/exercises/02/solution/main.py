"""Maintenance reports at the Acme Riverside Hotel, read by a first script and then read safely.

Everything here is synthetic: acme-hotels is an invented hotel group, and no report describes a real place or person.
Run it with `python main.py`.
"""

import re
from dataclasses import dataclass

# The rooms that exist at the Acme Riverside Hotel.
ROOMS = frozenset({"101", "102", "103", "201", "202", "214", "215", "301", "312"})
# The urgencies staff can choose from on the hotel's tablet.
URGENCIES = ("low", "normal", "urgent")

# Tonight's reports, typed by staff as "Room <number> - <issue> - <urgency>".
TONIGHT = [
    "Room 214 - leaking tap in the bathroom - urgent",
    "Room 101 - wardrobe door sticks - low",
    "kettle not working - normal",
    "Room 999 - no hot water - urgent",
    "ROOM 312 - AIR CONDITIONING NOT WORKING",
    "Room 202 - TV remote missing - low",
]


def first_script(reports: list[str]) -> list[dict[str, str]]:
    """The first script: ten lines, and right for the report it was written for."""
    jobs = []
    for report in reports:
        if not report.strip():
            continue
        room, issue, urgency = report.strip().split(" - ")
        number = room.removeprefix("Room ")
        jobs.append({"room": number, "issue": issue, "urgency": urgency})
    return jobs


@dataclass(frozen=True)
class Job:
    """A report that the maintenance team can act on."""

    room: str
    issue: str
    urgency: str


@dataclass(frozen=True)
class NeedsCheck:
    """A report that a person must look at, and the reason why."""

    report: str
    reason: str


def read_report(report: str, rooms: frozenset[str] = ROOMS) -> Job | NeedsCheck:
    """Read one report as "Room <number> - <issue> - <urgency>".

    - The first part is "room" and a number, in any mix of capitals: otherwise the reason is "no room number".
    - The room is in `rooms`: otherwise the reason is "room <number> does not exist".
    - The last part is one of URGENCIES, in any mix of capitals: otherwise the reason is "no urgency".
    - Everything between the room and the urgency is the issue: when there is nothing, the reason is "no issue".

    A Job keeps the issue as it is written, and the urgency in lower case.
    """
    parts = [part.strip() for part in report.strip().split(" - ")]
    match = re.fullmatch(r"room\s+(\d+)", parts[0], flags=re.IGNORECASE)
    if match is None:
        return NeedsCheck(report, "no room number")
    room = match.group(1)
    if room not in rooms:
        return NeedsCheck(report, f"room {room} does not exist")
    rest = parts[1:]
    if not rest or rest[-1].lower() not in URGENCIES:
        return NeedsCheck(report, "no urgency")
    issue = " - ".join(rest[:-1])
    if not issue:
        return NeedsCheck(report, "no issue")
    return Job(room=room, issue=issue, urgency=rest[-1].lower())


def read_all(reports: list[str], rooms: frozenset[str] = ROOMS) -> tuple[list[Job], list[NeedsCheck]]:
    """Read every report, in order: (the jobs, the reports a person must check). One bad report never stops the rest."""
    jobs: list[Job] = []
    to_check: list[NeedsCheck] = []
    for report in reports:
        result = read_report(report, rooms)
        if isinstance(result, Job):
            jobs.append(result)
        else:
            to_check.append(result)
    return jobs, to_check


def main() -> None:
    jobs, to_check = read_all(TONIGHT)
    print(f"{len(jobs)} jobs for the maintenance team:")
    for job in jobs:
        print(f"  room {job.room}: {job.issue} ({job.urgency})")
    print(f"{len(to_check)} reports for the duty manager to check:")
    for item in to_check:
        print(f"  {item.report!r}: {item.reason}")


if __name__ == "__main__":
    main()
