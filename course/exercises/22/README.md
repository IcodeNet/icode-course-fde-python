# Custom validators and safe error messages

## Concept

Step 2.1 writes the rules of a report once, as a Pydantic model. Two problems are left. Room 999 has the right shape, so it passes, although the hotel has no such room. And the error that Pydantic raises is written for the developer: run `str(error)` and it shows each value it was given, its Python type and a link to Pydantic's documentation.

```text
room
  String should match pattern '^[0-9]{3}$' [type=string_pattern_mismatch, input_value='21a', input_type=str]
    For further information visit https://errors.pydantic.dev/2.14/v/string_pattern_mismatch
```

That text is useful in our own terminal, and wrong in the answer that the tablet app shows to a member of staff. It repeats whatever was sent, which can include a guest's name typed into the wrong box, and it tells anyone probing the service which library and version run behind it. An answer should say which field is wrong and what the rule is, in plain words, and nothing more.

A **custom validator** is a check that you write as a method of the model, for a rule that field rules cannot express, such as "the room is on the hotel's list". A **safe error message** names the field and the problem in your own words, and never repeats the input or shows the program's internals.

## Theory

**A field validator.** `@field_validator("room")` above a class method makes it part of the model's checks. It receives the value, and returns the value to keep (possibly changed), or raises an error. Pydantic turns that error into one more entry in the `ValidationError`, with the field's name, so a validator's problem is reported exactly like a field rule's. The [Pydantic guide to validators](https://docs.pydantic.dev/latest/concepts/validators/) has every kind.

**After or before.** By default a field validator runs *after* the field's own rules: `room_exists` only ever sees three digits, because `"21"` has already failed the pattern, and it is never looked up. A validator with `mode="before"` runs *before* them, on the raw input. That is where `" URGENT "` becomes `"urgent"`, so that the `Literal` check can accept it; `str_strip_whitespace` from step 2.1 applies to text fields, not to a `Literal`. A before validator receives anything at all: a number, `None`, a list. `value.lower()` on the number `3` raises `AttributeError`, and Pydantic does not turn that into a validation error: the request crashes. So the validator changes text and returns everything else unchanged, for the `Literal` check to refuse. The course's repository tests check both facts against the installed Pydantic.

**Which error to raise.** A `ValueError` raised in a validator becomes an error of type `value_error`, and Pydantic puts `Value error, ` in front of its message. `PydanticCustomError("unknown_room", "this room is not on the hotel's room list")`, from `pydantic_core`, sets the type itself. A type of your own lets the code that builds the answer recognise the problem by its type, `unknown_room`, rather than by matching the words of a message.

**Hide the input from the error itself.** `hide_input_in_errors=True` in `model_config` takes `input_value` and `input_type` out of `str(error)`. The full error still belongs in the service's own log, for whoever fixes the problem, and that log is where a guest's name typed into a report must not end up either. The [Pydantic configuration reference](https://docs.pydantic.dev/latest/api/config/) lists the setting.

**Build the answer from the error's parts, not its text.** `error.errors(include_input=False, include_url=False)` returns each problem as a dictionary without the input and without the link. Of what is left, the answer uses three parts:

- `loc`, the field, joined with dots for a field inside another model (`report.room`), or `"report"` when the whole body is wrong;
- `type`, which picks our own words from a table, `PROBLEMS` in `main.py`, with `FALLBACK` for any type the table does not list;
- `ctx`, the context: the numbers and values from our model's own rules, such as `min_length`, which fill the placeholders in those words.

Pydantic's own `msg` is not used: our table decides what the answer says. The one thing taken from the request is the name of a field that the model does not accept, because the sender needs it to fix a misspelling; its value is never repeated.

**The status code.** The answer goes back with an HTTP status code, the number that tells the caller what happened. `201 Created` means the job was made. `422 Unprocessable Content` means the request was well formed as HTTP, and the data in it broke the rules ([RFC 9110, section 15.5.21](https://www.rfc-editor.org/rfc/rfc9110#name-422-unprocessable-content)). The [OWASP error handling cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Error_Handling_Cheat_Sheet.html) explains why answers to callers stay short and details stay in the logs. Module 5 (planned) sends these answers from a real FastAPI service.

## Check questions

```question
id: after-validator
prompt: 'Why does `room_exists`, a field validator with the default mode, never receive "21"?'
options:
  - Because "21" is not a string
  - Because by default a field validator runs after the field's own rules, and "21" has already failed the three-digit pattern
  - Because field validators only run on valid models
answer: Because by default a field validator runs after the field's own rules, and "21" has already failed the three-digit pattern
explanation: >-
  The default mode is "after". The pattern refuses "21" first, so the only error is string_pattern_mismatch, and the
  room list is consulted only for values of the right shape.
```

```question
id: before-validator-types
prompt: 'A before validator for urgency calls `value.lower()`. The tablet sends `"urgency": 3`. What happens?'
options:
  - Pydantic reports a literal_error for urgency
  - AttributeError is raised, Pydantic does not catch it, and the request crashes
  - The urgency becomes "3"
answer: AttributeError is raised, Pydantic does not catch it, and the request crashes
explanation: >-
  A before validator sees the raw input, of any type. Pydantic turns ValueError, AssertionError and
  PydanticCustomError into validation errors, not AttributeError. Change text and return anything else unchanged,
  so the Literal check refuses it with a proper error.
```

```question
id: custom-error-type
prompt: Why raise PydanticCustomError("unknown_room", ...) rather than ValueError("...")?
options:
  - Because ValueError is not allowed in validators
  - Because it gives the problem its own error type, unknown_room, which the answer can look up in its table instead of matching message text
  - Because it is faster
answer: Because it gives the problem its own error type, unknown_room, which the answer can look up in its table instead of matching message text
explanation: >-
  A ValueError becomes the general type value_error, with "Value error, " in front of its message. A type of your own
  is a stable name that code can rely on, while the words can change.
```

```question
id: why-not-str-error
prompt: In your own words, why does the answer not simply send `str(error)` back to the tablet app?
answer: >-
  str(error) repeats the input that was sent, which can hold personal data such as a guest's name, and it shows
  internals: the library, its version and its documentation links. The tablet needs only the field and the problem,
  in words staff understand. The full details go to the service's own log.
explanation: >-
  An answer is read by people and programs outside the service. It names the field and the rule, never the value,
  never a stack trace.
```

## Hands-on

Read `test_main.py` first. Then, in `main.py`:

1. Add a `mode="before"` field validator for `urgency` that strips and lower-cases text, and returns any other value unchanged.
2. Add a field validator for `room` that raises `PydanticCustomError("unknown_room", "this room is not on the hotel's room list")` when the room is not in `ROOMS`.
3. Add `hide_input_in_errors=True` to `model_config`.
4. Implement `safe_errors(error)`: one `{"field": ..., "problem": ...}` per problem, from `loc`, `type` and `ctx` as the Theory describes.
5. Implement `answer(body)`: `Report.model_validate_json(body)` reads the JSON text and validates it in one go, and gives a `json_invalid` error when the text is not JSON. Return `(201, {"job": report.model_dump()})` or `(422, {"errors": safe_errors(error)})`.

Press **Run tests**. When they pass, run it in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/22  # this step's folder: 22 is step 2.2
python main.py
```

It prints one job and three answers with problems. The third request carries a guest's name in a field the service does not accept: the answer names the field, `guest_name`, and not the name.

## Recap and next

The model now knows the hotel's rooms and reads urgencies in any capitals, and every answer names the field and the problem in our own words, without repeating what was sent. **Next:** step 2.3 gives the service its settings, including the key for the staff rota system, from the environment, never from the code.
