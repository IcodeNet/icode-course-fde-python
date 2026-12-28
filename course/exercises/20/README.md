# Pydantic models and field rules

## Concept

Module 1 checks our own code: uv installs it the same way, ruff holds it to written rules, and mypy checks that its values match its hints. None of that checks the data that arrives while the program runs. mypy reads `room: str` and trusts it; the tablet app can still send `214` as a number, leave the room out, or misspell a field name.

The Acme Riverside Hotel's tablet app sends each maintenance report as a JSON object (text in the shape of a Python dictionary), such as `{"room": "214", "issue": "leaking tap in the bathroom", "urgency": "urgent"}`. Step 0.2 checks reports by hand, with `split`, a regular expression and a row of `if`s. Each new rule means more of those, in more places.

**Validation** means checking that incoming data has the right shape and values before the program uses it. [Pydantic](https://pydantic.dev/docs/validation/latest/get-started/) does it from a class that describes the data: you write the rules once, as the class's fields, and Pydantic checks every report against them and says exactly which field broke which rule.

## Theory

**A model is a class of fields.** A Pydantic model is a class that inherits from `BaseModel`. Each field is a name with a type hint, as in a dataclass. `Report.model_validate(payload)` checks a dictionary against the fields and returns a `Report`, or raises `ValidationError`, which lists every problem it found, not only the first. The [Pydantic guide to models](https://pydantic.dev/docs/validation/latest/concepts/models/) has the details.

**Field rules.** `Field(...)` adds a rule to a field. This step uses three:

| Rule | What it means | The error type when it is broken |
|---|---|---|
| `Field(pattern=r"^[0-9]{3}$")` | The text matches a regular expression: three digits, nothing before or after | `string_pattern_mismatch` |
| `Field(min_length=3, max_length=200)` | The text has 3 to 200 characters | `string_too_short`, `string_too_long` |
| `Literal["low", "normal", "urgent"]` | The value is one of exactly these three | `literal_error` |

A field with no default, such as `room`, must be there (`missing` when it is not); `guest_in_room: bool = False` may be left out. The [Pydantic guide to fields](https://pydantic.dev/docs/validation/latest/concepts/fields/) lists every rule.

**Why `[0-9]` and not `\d`.** In Pydantic's patterns, `\d` matches any digit in Unicode, not just 0 to 9: the Arabic-Indic digits `٢١٤` pass `^\d{3}$`. The hotel's rooms are numbered with 0 to 9, so the rule says so. The course's repository tests check this against the installed Pydantic.

**Settings for the whole model.** `model_config = ConfigDict(...)` sets rules that apply to every field:

- `extra="forbid"` refuses fields that the model does not know. By default Pydantic drops them in silence, so a report with `"urgancy": "normal"` would only say that `urgency` is missing. With `forbid`, the error also names the misspelt field: `extra_forbidden`.
- `str_strip_whitespace=True` removes spaces around text before the other rules run, so `"  x  "` is still too short.
- `frozen=True` stops anyone changing a report after it is made: `report.urgency = "low"` raises `ValidationError`.

**Pydantic converts some values, and refuses others.** By default Pydantic runs in lax mode: it converts a value when the meaning is clear. The text `"yes"` becomes `True` for a `bool` field. A number is not turned into text, though: `{"room": 214}` is refused with `string_type`. The [conversion table](https://pydantic.dev/docs/validation/latest/concepts/conversion_table/) shows what each type accepts.

**What field rules cannot know.** Room 999 is three digits, so it passes. Only the hotel's list of rooms says that it does not exist, as step 0.2 found. Step 2.2 adds that check, as a custom validator.

**Reading the error.** `error.errors()` returns a list of dictionaries, one per problem. `loc` is where the problem is, as a tuple of field names: `("room",)`. It is empty, `()`, when the whole payload is wrong, such as a line of text where an object should be. `type` is the error type from the table above.

## Check questions

```question
id: forbid-extra
prompt: 'The tablet sends {"room": "312", "issue": "air conditioning not working", "urgancy": "normal"}. With extra="forbid", what does Pydantic report?'
options:
  - Only that urgency is missing
  - That urgency is missing and that urgancy is not a field it accepts
  - Nothing, because the spelling is close enough
answer: That urgency is missing and that urgancy is not a field it accepts
explanation: >-
  Without forbid, Pydantic drops the unknown field in silence and reports only the missing urgency, which hides
  the cause. With forbid, the error names the misspelt field too (extra_forbidden), so the fix is obvious.
```

```question
id: digits-pattern
prompt: Why does the room rule use `^[0-9]{3}$` and not `^\d{3}$`?
options:
  - Because \d is slower
  - Because in Pydantic's patterns \d matches any Unicode digit, such as ٢١٤, and the hotel's rooms use only 0 to 9
  - Because \d does not work in Python
answer: Because in Pydantic's patterns \d matches any Unicode digit, such as ٢١٤, and the hotel's rooms use only 0 to 9
explanation: >-
  A rule should say exactly what is allowed. [0-9] lists the ten digits the hotel uses; \d accepts digits from many
  writing systems, which no other part of the hotel's code expects.
```

```question
id: room-999
prompt: Why does a report for room 999 pass this step's model?
options:
  - Because the pattern is wrong
  - Because 999 has the right shape, and only the hotel's list of rooms can say that it does not exist
  - Because Pydantic accepts every number
answer: Because 999 has the right shape, and only the hotel's list of rooms can say that it does not exist
explanation: >-
  Field rules check shape: three digits. Whether a room exists is a fact about the hotel, so it needs a check that
  knows the list of rooms. Step 2.2 writes that check as a custom validator.
```

```question
id: lax-mode
prompt: In your own words, why does Pydantic turn "yes" into True for guest_in_room, but refuse 214 for room?
answer: >-
  In lax mode Pydantic converts a value only where its conversion table allows it. For a true or false field the
  table accepts common words such as "yes"; for a text field it accepts only text, so a number is refused rather
  than turned into text that might hide a mistake in the tablet app.
explanation: >-
  The conversion table in the Pydantic documentation lists what each type accepts. When even safe conversions are
  unwelcome, strict mode turns them off, field by field or for the whole model.
```

## Hands-on

Read `test_main.py` first. Then, in `main.py`:

1. Give `Report` its rules: the three-digit room pattern, 3 to 200 characters for the issue, and the three urgencies as a `Literal`. Keep `guest_in_room: bool = False`.
2. Add `model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)` to the class.
3. Implement `read_batch(payloads)`: validate each payload with `Report.model_validate`, keep the reports, and for each `ValidationError` add a `Rejected` with the payload's index and the sorted names of the fields that broke a rule (`"report"` when `loc` is empty). One bad payload never stops the rest.

The step's `pyproject.toml` turns on mypy's strict mode with Pydantic's mypy plugin, which step 2.3 explains, so `mypy main.py` checks your code too.

Press **Run tests**. When they pass, run it in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/20  # this step's folder: 20 is step 2.1
python main.py
```

It prints three reports, room 999 among them, and five rejected reports with the fields that were wrong. **Experiment:** in a Python prompt in the same folder, run `from main import Report` and then `Report.model_validate({"room": "21a", "issue": "x", "urgency": "asap"})`, and read the whole error. Step 2.2 explains why that text must never reach the tablet.

## Recap and next

The rules of a report are written once, as a model, and every report is checked against them, with each problem named by field. Room 999 still gets through, and the raw error text shows the input it was given. **Next:** step 2.2 adds custom validators, and turns errors into answers that are safe to send back.
