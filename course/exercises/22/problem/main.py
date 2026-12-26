"""The tablet app's answer: a job for a good report, or a list of problems that is safe to send back.

Everything here is synthetic: acme-hotels is an invented hotel group, and no report describes a real place or person.
Run it with `python main.py`.
"""

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_core import PydanticCustomError

# The rooms that exist at the Acme Riverside Hotel.
ROOMS = frozenset({"101", "102", "103", "201", "202", "214", "215", "301", "312"})

# The words of every answer, by error type. Placeholders such as {min_length} come from the model's own rules, never
# from the input. Only `room` has a pattern, so the pattern's words are about rooms.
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
# The words for any other error type.
FALLBACK = "is not valid"
# A field name is repeated in an answer only when it is short and plain: a letter or "_", then up to 40 letters, digits
# or "_". Any other name, such as a very long one or one with spaces, symbols or control characters, is UNKNOWN_FIELD.
PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")
UNKNOWN_FIELD = "unknown field"
# An answer lists at most this many problems, and says how many more there are.
MAX_ERRORS = 10

# Tonight's requests from the tablet app, as the JSON text that arrives.
TONIGHT = [
    '{"room": "214", "issue": "leaking tap in the bathroom", "urgency": " URGENT "}',
    '{"room": "999", "issue": "no hot water", "urgency": "urgent"}',
    '{"room": "21", "issue": "x", "urgency": "asap", "guest_name": "Ms A. Example"}',
    '{"room": "312", "issue": "air conditioning not working", "urgency": ',
]


class Report(BaseModel):
    """One maintenance report: the field rules from step 2.1. Add the two custom validators from the lesson."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    room: str = Field(pattern=r"^[0-9]{3}$")
    issue: str = Field(min_length=3, max_length=200)
    urgency: Literal["low", "normal", "urgent"]
    guest_in_room: bool = False


def safe_errors(error: ValidationError) -> list[dict[str, str]]:
    """Each problem as {"field": ..., "problem": ...}, in the order Pydantic found them.

    The field is the error's location joined with "." ("report" when the location is empty). When any part of the
    location is a name that PLAIN_NAME does not match in full, the field is UNKNOWN_FIELD instead. The problem is the
    error type's words from PROBLEMS, with placeholders filled from the error's context, or FALLBACK. Nothing else
    comes from the input, and nothing from Pydantic's own message.
    """
    raise NotImplementedError("Not implemented: safe_errors")


def answer(body: str | bytes) -> tuple[int, dict[str, object]]:
    """The service's answer to one request body: (201, {"job": ...}) or (422, {"errors": [...]}).

    The errors are the first MAX_ERRORS of safe_errors(...). When there are more, the answer also has
    "more_errors": the number left out.
    """
    raise NotImplementedError("Not implemented: answer")


def main() -> None:
    for body in TONIGHT:
        status, reply = answer(body)
        print(status, json.dumps(reply))


if __name__ == "__main__":
    main()
