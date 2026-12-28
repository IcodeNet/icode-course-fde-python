# Course plan: Production Python for AI engineers

This plan follows the seven parts in [AGENTS.md](../AGENTS.md#plan-a-course-from-these-examples). It is reviewed before any lesson is written.

This is course 1 of the **forward deployed AI engineer** track. A forward deployed engineer works inside a customer's organisation: they find the problem, build a working AI system, take it into production and stay until the customer's team has adopted it.

## Problem

AI engineers spend most of their time on ordinary software: reading a customer's data, checking it, calling other systems, handling failures, testing and serving an API. Many people who come to AI from notebooks or scripts can make a model answer once, but their code breaks on the first bad input, slow service or second user. Our AI courses teach parts of this along the way, inside AI lessons. No course teaches it as engineering in its own right, before any AI is added.

## Goal

Write Python the way production AI teams do:
- a project anyone can install the same way;
- typed and checked code;
- validated data;
- tests that fail when the behaviour breaks;
- calls to other systems that have timeouts, limits and retries;
- a small API service that a customer's team can run and take over.

## Main terms

- **Type hint:** a note in the code saying what kind of value a name holds (`room: str`). A checker such as mypy reads it and finds mistakes before the code runs.
- **Lint:** an automatic check for mistakes and untidy code. ruff does it in this course.
- **Validation:** checking that incoming data has the right shape and values before using it. Pydantic does this from a class that describes the data.
- **Property-based test:** a test that tries hundreds of generated inputs against a rule, rather than a few examples chosen by hand.
- **Test, fixture and fake:** a test is code that runs your code and checks the result. A fixture prepares what a test needs. A fake stands in for an outside service, so the test needs no network.
- **Async:** a way to wait for many slow things, such as network calls, at once instead of one after another.
- **Rate limit:** a cap we put on ourselves, such as at most 5 calls a second to the customer's rota system, so that we never overload it.
- **Retry with back-off:** trying a failed call again after a growing wait, with a little randomness (jitter) so that many clients do not all retry at the same moment.
- **API service:** a program that other programs call over HTTP, the language of the web. FastAPI builds one from Python functions and the Pydantic models of their inputs and outputs.

How they differ:
- Type hints check our own code before it runs. Validation checks other people's data while it runs. Tests check the behaviour we decided on.
- A rate limit stops us sending too much. A retry deals with a call that has already failed.

## Before

- Basic Python: variables, functions, lists, dictionaries, loops and `if`.
- Using a terminal and git at a basic level.
- No AI knowledge is needed.

## How it runs in Icode Workshop

- **Set-up:** each step's code and tests are Python. `npm run setup` creates one course-wide Python environment, and the Workshop runs `python3 -m pytest` on each step, as in our other Python courses. Setup also installs uv, ruff and mypy into that environment, so the learner installs nothing else by hand.
- **Module 1, uv:** the learner uses uv on a small project inside the step folder, with `uv init`, `uv add`, `uv run` and the lock file.
- **Module 1, checks:** the step's tests run ruff and mypy on the learner's code and pass only when both are clean.
- **Offline tests:** `uv add` needs the internet. The step's tests never run it. They check the learner's `pyproject.toml` and `uv.lock` instead.

## Lessons

Learners see step numbers (1.1, 1.2 and so on). Every module ends with a recap.

**Module 0 · Start here.** The opening and a first exercise that shows the problem. A ten-line script reads hotel maintenance reports and breaks on three realistic inputs: a missing room number, a room that does not exist, and a report in capital letters with no urgency.

**Module 1 · A real project.** It answers "it works on my machine".
- Lay out the project and install it with uv.
- Lint and format it with ruff.
- Add type hints and check them with mypy.

**Module 2 · Data you can trust.** Module 1 checks our code, not the data that arrives from outside.
- Pydantic models, field rules and custom validators.
- Clear errors for bad input, without leaking internals.
- Settings and secrets from the environment, with pydantic-settings, never in the code.

**Module 3 · Tested code.** Learners have run tests since step 0.1. This is where they start writing their own.
- pytest, fixtures and parametrised cases.
- Fakes for other systems, with httpx.MockTransport.
- Property-based tests with Hypothesis on the validation from Module 2.
- What coverage (the share of code the tests run) does and does not prove.

**Module 4 · Talking to other systems.** Real reports come with a booking system and a staff rota behind them.
- httpx calls, and the four timeouts httpx applies to each call: connect, read, write and waiting for a pool connection.
- Running many calls at once with async, and capping how many are in flight with an asyncio.Semaphore.
- A rate limit of calls per second: a small limiter of our own, with its clock and its sleep passed in, so that the tests use a fake clock and never wait. aiolimiter, the usual library, reads the event loop's own clock, which a test can fake only by replacing the event loop's clock, so this course passes its own clock in instead. Every retry goes through the limiter again.
- Retries with tenacity:
  - which errors are retried: connection errors, timeouts, 408 "request timeout", 429 "too many requests", and the gateway and availability errors 502, 503 and 504;
  - which are not: other 4xx errors, which mean the request itself is wrong;
  - back-off with jitter, honouring the service's `Retry-After` header with a custom wait;
  - one overall deadline for all the attempts together.
- Why a call that changes data, such as a POST, is retried only with an idempotency key (a unique id that lets the service spot a repeat).

**Module 5 · Serving it.** The code becomes a service that other systems can call.
- A FastAPI service with request and response models from Module 2, and its generated OpenAPI description (a machine-readable list of its endpoints).
- FastAPI dependencies, and an API-key check that compares keys with `secrets.compare_digest` and loads the key from settings.
- Safe error replies and request body-size limits: this course owns them, and LangChain lesson 15 links back here.
- Testing the service itself in memory, with `httpx.ASGITransport`.
- Structured logs with structlog, and a health check (an endpoint that says whether the service is working).

As written, Module 5 follows this list in five steps and a recap, with three choices made while writing it:
- The body-size limit is FastAPI's own `max_body_size`, set on the routers, rather than code of our own: the installed FastAPI and Starlette provide it, and a repository test checks how it answers.
- The health check comes as two, liveness (`/health`) and readiness (`/ready`), and the logs carry a request id, because the team that runs the service needs both to find a request and to know when the service may take traffic.
- The service is run with uvicorn, and the lessons describe a graceful shutdown through the lifespan. Streaming answers, which AI services often send, are not covered in this module: course 2 of the track, [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models), covers them, where a model produces the stream.

**Module 6 · Capstone (advanced): the acme-hotels maintenance log.** This builds the service behind our [hotels portfolio project 5](https://github.com/IcodeNet/icode-hotel-ops-log), the housekeeping and maintenance log for a synthetic hotel group. Staff report a problem, the system records it as a job (room, issue, urgency), the duty manager assigns it, and a daily summary shows what is still open. A report that is unclear is marked for a person to check. Without a model, "unclear" means the Module 0 cases: no room, a room that does not exist, or no urgency that can be read.

The capstone uses every module before it:
- **Job records:** stored in SQLite (a database kept in a single file) through SQLAlchemy 2 (a library that maps Python classes to database tables). The endpoints are async throughout, so the database is used through SQLAlchemy's async mode with aiosqlite, and a query does not block the event loop (the part of async Python that switches between waiting tasks) while it runs. SQLite still lets only one writer in at a time, so writes wait their turn. Migrations (scripted, versioned changes to the tables) use Alembic, set up from its async template (`alembic init -t async`), so the customer's team can change the schema later.
- **Set statuses:** reported, assigned, in progress and done. A wrong move is refused.
- **Safe to repeat:** creating a job carries an idempotency key, so two staff reporting the same leak make one job.
- **No lost updates:** when two managers assign the same job at once, one is refused. This uses optimistic locking: a version number on each job.
- **Who is on shift:** the service calls the staff rota system, a fake from Module 3, with the timeouts, limits and retries from Module 4.
- **Permissions:** staff and the duty manager can do different things.
- **Audit trail:** every change is recorded.
- **The daily summary:** it handles shifts that cross midnight and the clock changes, with times stored in UTC and shown in the hotel's time zone (Europe/London, through `zoneinfo`).
- **Delivery:** a CI workflow that runs the checks on every change (continuous integration), and a written handover note for the customer's team.

The audit trail and the daily summary's clock-change handling are stretch goals: the capstone passes without them, and each has its own tests for learners who go further.

**Not built here:**
- turning a free-text or voice report into a job with a language model: [course 2 of the track, Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models);
- containers and deploying the service: [course 7, Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship);
- a front end: not in this track.

The capstone runs on a laptop with `uv run`.

As written, Module 6 follows this list in eight steps and a recap: the job records (6.1), migrations (6.2), the service on its database (6.3), idempotency keys (6.4), statuses and permissions (6.5), no lost updates with an audit trail (6.6), the daily summary (6.7) and the delivery (6.8). Choices made while writing it:
- The audit trail and the clock changes are part of steps 6.6 and 6.7, with tests every learner passes, rather than stretch goals. Each takes a few lines, the summary's finished jobs come from the audit trail, and `zoneinfo` makes the 23- and 25-hour days easy to test, so leaving them out would leave the summary wrong twice a year.
- Readiness asks the database: `/ready` turns false when the database cannot be read within a second, as step 5.5 says readiness should.
- Permissions are one key per role, staff and the duty manager, compared with `secrets.compare_digest` as in step 5.2. Signing in each person with tokens is listed in the handover's known limits, since it needs an identity provider that the course does not run.
- Optimistic locking sends the version in the JSON body and answers 409 Conflict, so the version is visible in every answer; the lesson names HTTP's own way, `ETag` and `If-Match` with 412 Precondition Failed. A wrong move is also 409 Conflict, with different words.
- A report repeated with its key gets 201 Created with the same job as it is now (in step 6.4, the first answer exactly; the handover lists the difference once jobs move), and a key sent with another report is 422 Unprocessable Content, the two answers of step 4.5.
- "Who is on shift" is the rota endpoint of Module 5, with `rota.py` unchanged; assigning a job does not check the rota, which the handover lists as a limit.
- The Module 5 code that the capstone does not change (the report, safe errors, the request log) is given as `web.py`, the same in every step, so each lesson's `main.py` holds what that lesson changes.
- The delivery adds a pre-flight check, `python main.py check`. The CI workflow is a file in the step's folder, `ci.yml`, because the workshop does not show hidden folders; in the learner's own repository it goes in `.github/workflows/`. The learner makes `uv.lock` with `uv lock`, which needs the internet once: a lock for the service is about 250 KB, too large to ship in the step.
- Edge cases the course's data never reaches have fixes and tests in the steps they belong to, the same as in [icode-hotel-ops-log](https://github.com/IcodeNet/icode-hotel-ops-log): a job id too large for SQLite is 404 Not Found (steps 6.1 and 6.3); a move that changes nothing in the row still runs the version check (6.6); a job finished before migration 0004 is in neither "done" nor "still open" (6.7); the CI workflow pins uv to the release the course installs, and the handover names the limits found in review (6.8); the rota address is HTTPS (3.2, Module 4 and `rota.py`), a `Retry-After` year too large for a date is no usable header (4.4 and `rota.py`), and a rate-limit wait that ends after the deadline does not start the call (`rota.py`). `tests/test_planted_bugs.py` plants each bug in a copy of the solution and checks that the step's own tests catch it.
- Libraries beyond the list below: greenlet, which SQLAlchemy's async mode runs on and installs only as an extra, so it is pinned by name; tzdata, the time zone rules, for computers that have none of their own, such as Windows; and PyYAML, which the delivery's tests use to read the workflow as GitHub does.

## Ends with

A working, tested and documented service for a realistic customer. The learner can show it to a hiring manager.

## Next

- **[Course 2 of the track, Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models):** its capstone is the acme-hotels guest message assistant, [hotels portfolio project 1](https://github.com/IcodeNet/icode-hotel-guest-assistant). It reuses this course's validation, test fakes, retry and limit code, and the shape of the service.
- **[LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course):** comes later in the track. Once this course is live, a pull request to build there links lessons 3 and 15 back to Modules 2 and 5.

## What's new here

The comparison covers every course in the iCode catalogue. Facts that another course already explains are linked, not taught again, with one exception: this course comes first in the track, so it owns the engineering basics, and later courses link back to it.

| Module | Already taught elsewhere | What this course owns or adds |
|---|---|---|
| 1 | Homer AI, appendix "Other tools": `uv sync`, `uv run`, `uv add`, `pyproject.toml`, `uv.lock`, `ruff check` and `ruff format` | Owns the project basics for the track. Adds mypy and type hints, and checks both in a step's tests. Links Homer AI's appendix for its notebook set-up |
| 2 | LangChain lesson 3, structured output: a Pydantic `BaseModel` and handling `ValidationError` | Owns validation as engineering: field rules, custom validators, safe error messages, and settings and secrets. LangChain lesson 3 then links back here |
| 3 | LangChain lesson 7 (pytest fixtures) and lesson 13 (testing with scripted fakes) | Owns writing tests: parametrised cases, fakes of other systems with httpx.MockTransport, Hypothesis, and what coverage proves. Links lesson 13 for testing model behaviour |
| 4 | LangChain lesson 12: `async def`, the event loop and `asyncio.timeout` | Owns calling other systems: httpx timeouts, rate limits, retries, deadlines and idempotency. Links lesson 12 for MCP |
| 5 | LangChain lesson 15, running a service: health check, request checks, body-size limits, safe JSON errors and in-memory tests | Owns the service basics for the track: FastAPI, dependencies, the API-key check, OpenAPI, safe error replies, body-size limits, in-memory tests and structlog. Lesson 15 then links back here and keeps what is specific to serving an agent |
| 6 | — | New: an advanced, realistic service for a customer, before any AI is added |

## Libraries

uv, ruff, mypy, Pydantic v2, pydantic-settings, pytest, pytest-cov, Hypothesis, httpx, tenacity, FastAPI, uvicorn, structlog, SQLAlchemy 2 with aiosqlite and greenlet, Alembic, tzdata and PyYAML. All are free and run on a laptop. No step costs money.
