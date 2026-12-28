# Recap: what we learned

Module 2 answers "can we trust the data?". Module 1 checks our own code; this module checks what arrives from outside while the program runs: the reports from the hotel's tablet, and the settings the service starts with. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 2.1 · Pydantic models and field rules

- **The problem.** Checking each report by hand, as step 0.2 does, means a new `if` for every rule, in every place that reads reports, and mypy cannot help: it trusts the hints, not the data.
- **Our approach.** One Pydantic model for a report: a three-digit room with `[0-9]`, 3 to 200 characters for the issue, a `Literal` for the three urgencies, and `extra="forbid"`, `str_strip_whitespace=True` and `frozen=True` for the whole model. A batch keeps every good report and lists each rejected one by field.
- **In production?** Yes. Module 5 uses the same models for the requests and answers of a FastAPI service, which turns them into its OpenAPI description (the machine-readable list of its endpoints). Teams keep the models in one module, so every part of the service checks data the same way.

### 2.2 · Custom validators and safe error messages

- **The problem.** Room 999 has the right shape and does not exist, and `str(error)` repeats the input and shows the library's internals to whoever sent the request.
- **Our approach.** A before validator that reads urgencies in any capitals and leaves other types for the `Literal` to refuse; an after validator that raises `PydanticCustomError("unknown_room", ...)`; `hide_input_in_errors=True`; and an answer built from each error's `loc`, `type` and `ctx`, in words from our own table, with status 422. An unknown field's name is repeated only when it is short and plain, and an answer lists at most 10 problems, with a count of the rest.
- **In production?** Yes. The full error goes to the service's log, as `error.json(include_input=False)`, so no field value that may hold personal data reaches it (the unknown field names still do, so the log is no place for a sender's data either); the caller gets the field and the problem. Step 5.3 sends the same answers from FastAPI, with a request body-size limit as well.

### 2.3 · Settings and secrets from the environment

- **The problem.** A key written in the code is in git for good, the same on every computer, and a wrong setting shows only when the first call fails.
- **Our approach.** A `BaseSettings` model with `env_prefix="ACME_"`, a `.env` file that git ignores and a committed `.env.example`, the key as a `SecretStr` with no default, and a start-up that stops with one clear line per problem.
- **In production?** Yes, with one change: on a server the values come from the environment, which the platform fills from a secret store (a service that keeps secrets encrypted and controls who can read them), not from a file. Keys are changed on a schedule, which needs no change to the code.

## Check questions

```question
id: recap-which-check
prompt: A report arrives for room 999, which does not exist. Which check refuses it?
options:
  - The field rule pattern="^[0-9]{3}$"
  - A custom validator that looks the room up in the hotel's list
  - mypy, because room is a str
answer: A custom validator that looks the room up in the hotel's list
explanation: >-
  999 has the right shape, so the field rule passes it. Only a check that knows the hotel's rooms can refuse it, and
  mypy checks our code before it runs, not the data that arrives.
```

```question
id: recap-answer-words
prompt: Where do the words of an error answer come from in this module?
options:
  - From str(error), so they are complete
  - From our own table, chosen by the error's type, with numbers from our model's rules; never from the input
  - From the input, so the sender can see what they sent
answer: From our own table, chosen by the error's type, with numbers from our model's rules; never from the input
explanation: >-
  The table decides what callers read, in plain words. The input may hold personal data, and Pydantic's own text
  shows internals that a caller does not need.
```

```question
id: recap-secret
prompt: In your own words, what three things keep the rota key safe in step 2.3?
answer: >-
  The key is not in the code: it comes from the environment or from a .env file that git ignores. It is a SecretStr,
  so printing or logging the settings shows ********** instead of the key. And it has no default, so a service
  without a real key stops at start-up with a message that names ACME_ROTA_API_KEY.
explanation: >-
  Each one closes a different leak: git, logs and a silent start with the wrong key.
```

## Further reading

- [Pydantic: models](https://pydantic.dev/docs/validation/latest/concepts/models/)
- [Pydantic: fields](https://pydantic.dev/docs/validation/latest/concepts/fields/), with every field rule
- [Pydantic: validators](https://pydantic.dev/docs/validation/latest/concepts/validators/)
- [Pydantic: conversion table](https://pydantic.dev/docs/validation/latest/concepts/conversion_table/), for what lax and strict mode accept
- [Pydantic: settings management](https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/), for pydantic-settings and .env files
- [Open Worldwide Application Security Project (OWASP): error handling cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Error_Handling_Cheat_Sheet.html)
- [The twelve-factor app: config](https://12factor.net/config)
- [LangChain and LangGraph, lesson 3: Structured output](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/03/README.md), which uses a Pydantic model and `ValidationError` for a language model's structured output

**Next:** Module 3 writes tests of your own: pytest fixtures and parametrised cases, a fake of the rota system, property-based tests with Hypothesis on the validation from this module, and what coverage proves. It starts with step 3.1.
