"""Reports from the Acme Riverside Hotel's tablet app, described once as a Pydantic model.

Everything here is synthetic: acme-hotels is an invented hotel group, and no report describes a real place or person.
Run it with `python main.py`.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

# Tonight's reports as the tablet app sends them: JSON objects, already turned into Python values.
TONIGHT: list[object] = [
    {"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent", "guest_in_room": "yes"},
    {"room": "101", "issue": "  wardrobe door sticks  ", "urgency": "low"},
    {"issue": "kettle not working", "urgency": "normal"},
    {"room": "312", "issue": "air conditioning not working", "urgancy": "normal"},
    {"room": 202, "issue": "TV remote missing", "urgency": "low"},
    {"room": "215", "issue": "shower drains slowly", "urgency": "asap"},
    "Room 103 - no towels - low",
    {"room": "999", "issue": "no hot water", "urgency": "urgent"},
]


class Report(BaseModel):
    """One maintenance report. It accepts any text for now: add the rules from the lesson."""

    room: str
    issue: str
    urgency: str
    guest_in_room: bool = False


@dataclass(frozen=True)
class Rejected:
    """A report that broke the rules: its index in the batch (counting from 0) and the fields that were wrong."""

    index: int
    fields: tuple[str, ...]


def read_batch(payloads: list[object]) -> tuple[list[Report], list[Rejected]]:
    """Validate every payload, in order: (the reports, the rejected ones). One bad payload never stops the rest.

    A Rejected lists the names of the fields that broke a rule, sorted and each once. An error about the payload as a
    whole (it is not a JSON object at all) has no field name: it is listed as "report".
    """
    raise NotImplementedError("Not implemented: read_batch")


def main() -> None:
    reports, rejected = read_batch(TONIGHT)
    print(f"{len(reports)} reports passed the rules:")
    for report in reports:
        print(f"  room {report.room}: {report.issue} ({report.urgency})")
    print(f"{len(rejected)} reports were rejected:")
    for item in rejected:
        print(f"  report {item.index}: {', '.join(item.fields)}")


if __name__ == "__main__":
    main()
