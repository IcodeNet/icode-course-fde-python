"""The service's answer to a report from step 2.2, and the duty manager's queue order, with tests of your own.

Everything here is synthetic: acme-hotels is an invented hotel group, and no report describes a real place or person.
Run it with `python main.py`. Your own tests are in test_report.py.
"""

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_core import PydanticCustomError

# The rooms that exist at the Acme Riverside Hotel.
ROOMS = frozenset({"101", "102", "103", "201", "202", "214", "215", "301", "312"})

# The words of every answer, by error type, as in step 2.2.
PROBLEMS = {
    "missing": "is required",
    "extra_forbidden": "is not a field this service accepts",
    "string_type": "must be text",
    "string_pattern_mismatch": "must be a room number of three digits, such as 214",
    "string_too_short": "must have at least {min_length} characters",
    "string_too_long": "must have at most {max_length} characters",
    "literal_error": "must be one of {expected}",
    "bool_parsing": "must be true or false",
    "bool_type": "must be true or false",
    "unknown_room": "is not on the hotel's room list",
    "model_type": "must be a JSON object",
    "json_invalid": "is not valid JSON",
}
FALLBACK = "is not valid"
PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")
UNKNOWN_FIELD = "unknown field"
MAX_ERRORS = 10

# Tonight's requests from the tablet app, as the JSON text that arrives.
TONIGHT = [
    '{"room": "214", "issue": "leaking tap in the bathroom", "urgency": " URGENT ", "guest_in_room": true}',
    '{"room": "101", "issue": "wardrobe door sticks", "urgency": "low"}',
    '{"room": "312", "issue": "air conditioning not working", "urgency": "normal", "guest_in_room": true}',
    '{"room": "999", "issue": "no hot water", "urgency": "urgent"}',
]


class Report(BaseModel):
    """One maintenance report: the field rules from step 2.1 and the custom validators from step 2.2."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True, hide_input_in_errors=True)

    room: str = Field(pattern=r"^[0-9]{3}$")
    issue: str = Field(min_length=3, max_length=200)
    urgency: Literal["low", "normal", "urgent"]
    guest_in_room: bool = False

    @field_validator("urgency", mode="before")
    @classmethod
    def urgency_in_lower_case(cls, value: object) -> object:
        """Before the Literal check: " URGENT " becomes "urgent". Anything that is not text is left for the check."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("room")
    @classmethod
    def room_exists(cls, room: str) -> str:
        """After the pattern check: the room is on the hotel's list."""
        if room not in ROOMS:
            raise PydanticCustomError("unknown_room", "this room is not on the hotel's room list")
        return room


def safe_errors(error: ValidationError) -> list[dict[str, str]]:
    """Each problem as {"field": ..., "problem": ...}, in our own words, as in step 2.2."""
    answers = []
    for detail in error.errors(include_input=False, include_url=False):
        parts = [str(part) for part in detail["loc"]]
        plain = all(isinstance(part, int) or PLAIN_NAME.fullmatch(part) for part in detail["loc"])
        field = (".".join(parts) or "report") if plain else UNKNOWN_FIELD
        template = PROBLEMS.get(detail["type"], FALLBACK)
        answers.append({"field": field, "problem": template.format(**detail.get("ctx", {}))})
    return answers


def answer(body: str | bytes) -> tuple[int, dict[str, object]]:
    """The service's answer to one request body, as in step 2.2.

    (201 Created, {"job": ...}) for a good report, or (422 Unprocessable Content, {"errors": [...]}) for a bad one.
    """
    try:
        report = Report.model_validate_json(body)
    except ValidationError as error:
        errors = safe_errors(error)
        reply: dict[str, object] = {"errors": errors[:MAX_ERRORS]}
        if len(errors) > MAX_ERRORS:
            reply["more_errors"] = len(errors) - MAX_ERRORS
        return 422, reply
    return 201, {"job": report.model_dump()}


# The place of each urgency in the duty manager's queue, before a guest in the room is counted.
PLACE = {"urgent": 1, "normal": 3, "low": 5}


def job_priority(report: Report) -> int:
    """The job's place in the duty manager's queue, from 1 (do it first) to 6 (do it last).

    Each urgency has two places: urgent jobs are 1 and 2, normal jobs 3 and 4, low jobs 5 and 6. A guest in the room
    takes the first of the two, so it moves a job ahead of the jobs of the same urgency with no guest, and never ahead
    of a more urgent one: urgent with a guest in the room is 1, urgent with no guest is 2, and low with no guest is 6.
    """
    place = PLACE[report.urgency]
    return place if report.guest_in_room else place + 1


def main() -> None:
    for body in TONIGHT:
        status, reply = answer(body)
        if status == 201:
            report = Report.model_validate_json(body)
            print(status, f"room {report.room}, place {job_priority(report)} in the queue: {report.issue}")
        else:
            print(status, json.dumps(reply))


if __name__ == "__main__":
    main()
