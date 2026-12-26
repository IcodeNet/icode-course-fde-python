"""The report model from step 2.2, with the rule that property-based tests show it needs: an issue a person can read.

Everything here is synthetic: acme-hotels is an invented hotel group, and no report describes a real place or person.
Run it with `python main.py`. Your own property-based tests are in test_properties.py.
"""

import json
import re
import unicodedata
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
    "too_few_visible": "must have at least {min_visible} characters that a person can see",
    "model_type": "must be a JSON object",
    "json_invalid": "is not valid JSON",
}
FALLBACK = "is not valid"
PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")
UNKNOWN_FIELD = "unknown field"
MAX_ERRORS = 10
# The fewest characters that a person can see that an issue must have.
MIN_VISIBLE = 3

# Tonight's requests from the tablet app. The second issue is three DELETE characters (U+007F), which show as nothing.
TONIGHT = [
    '{"room": "214", "issue": "leaking tap in the bathroom", "urgency": " URGENT "}',
    '{"room": "215", "issue": "\\u007f\\u007f\\u007f", "urgency": "normal"}',
    '{"room": "301", "issue": "0 0", "urgency": "low"}',
    '{"room": "102", "issue": "βρύση που στάζει", "urgency": "normal"}',
]


def visible_characters(text: str) -> int:
    """How many characters of `text` a person can see.

    A character is visible unless its Unicode category (unicodedata.category) starts with "C" (other: control and
    format characters, and code points with no character assigned) or "Z" (separators: spaces and line breaks).
    """
    return sum(1 for character in text if unicodedata.category(character)[0] not in "CZ")


class Report(BaseModel):
    """One maintenance report: the rules from steps 2.1 and 2.2, and an issue that a person can read."""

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

    @field_validator("issue")
    @classmethod
    def issue_can_be_read(cls, issue: str) -> str:
        """After the length check: at least MIN_VISIBLE of the issue's characters are visible."""
        if visible_characters(issue) < MIN_VISIBLE:
            raise PydanticCustomError(
                "too_few_visible",
                "the issue must have at least {min_visible} visible characters",
                {"min_visible": MIN_VISIBLE},
            )
        return issue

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
    """The service's answer to one request body: (201, {"job": ...}) or (422, {"errors": [...]}), as in step 2.2."""
    try:
        report = Report.model_validate_json(body)
    except ValidationError as error:
        errors = safe_errors(error)
        reply: dict[str, object] = {"errors": errors[:MAX_ERRORS]}
        if len(errors) > MAX_ERRORS:
            reply["more_errors"] = len(errors) - MAX_ERRORS
        return 422, reply
    return 201, {"job": report.model_dump()}


def main() -> None:
    for body in TONIGHT:
        status, reply = answer(body)
        print(status, json.dumps(reply, ensure_ascii=False))


if __name__ == "__main__":
    main()
