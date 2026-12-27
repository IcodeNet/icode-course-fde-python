# Recap: what we learned

Module 6 is the capstone. It answers "can a customer's team run this, change it and trust it?". Module 5 leaves a service that forgets its jobs on every restart and gives every caller the same powers; this module turns it, step by step, into the **acme-hotels maintenance log**, the service behind our [hotels portfolio project 5](https://github.com/IcodeNet/icode-hotel-ops-log): jobs in a SQLite database with migrations, reports that are safe to repeat, a job's life with permissions, no lost updates, an audit trail, a daily summary in the hotel's time, and a delivery that the customer's team can take over. Every test runs offline, on database files in pytest's `tmp_path`. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 6.1 · Job records in SQLite with SQLAlchemy 2

- **The problem.** Module 5's jobs live in a dictionary, so a restart loses them and two copies of the service each have their own.
- **Our approach.** Typed table classes with `Mapped`, an async engine on aiosqlite, a session per piece of work, one transaction for a batch, CHECK rules and `AUTOINCREMENT` in the table, foreign keys switched on for every connection, and every time stored in UTC.
- **In production?** Yes, with a database server, such as PostgreSQL, once more than one copy of the service writes, or the hotel group puts every hotel on one service. SQLAlchemy's code carries over with a new address and driver.

### 6.2 · Migrations with Alembic: the schema as versioned scripts

- **The problem.** `create_all` never changes a table that exists, so a new column would break the hotel's database, and deleting the file would delete every job.
- **Our approach.** Numbered migrations from Alembic's async template, run with `alembic upgrade head` and undone with `downgrade`, batch mode for SQLite, and a drift check that the migrations build exactly the tables the models describe.
- **In production?** Yes. Teams run the migrations as a step of each release, before the new code starts, and write each one so that the old code still works on the new schema while both run, such as adding a column that may be empty before any code needs it.

### 6.3 · The service on its database, with a readiness check that asks it

- **The problem.** The service and the database are two separate pieces, and the API that other systems call must not change when they meet.
- **Our approach.** A session per request from a dependency with `yield`, the session factory from the lifespan and from `dependency_overrides` in tests, **503 Service Unavailable** when the database fails, and `/ready` answering only when the database does.
- **In production?** Yes, with the pool's size and timeouts set for the expected load, and a readiness check that stays cheap, since the platform asks it every few seconds.

### 6.4 · Safe to repeat: idempotency keys kept in the database

- **The problem.** A lost answer and a retry make a second job for the same leak.
- **Our approach.** The `Idempotency-Key` and a fingerprint of the validated report kept with the job, a unique index, insert first and look second, the same job for a repeat, and **422 Unprocessable Content** for a key that comes back with another report.
- **In production?** Yes, with keys forgotten after a set time, and the same rule for every endpoint that creates something.

### 6.5 · Statuses and permissions: a job's life, and who may move it

- **The problem.** A job never leaves `reported`, a move can make no sense, and every caller can do everything.
- **Our approach.** Four statuses and one table of allowed moves; **409 Conflict** for a move that does not exist, a key for each role compared with both keys every time, and **403 Forbidden** for a move the role may not make.
- **In production?** Yes, with each person signed in, usually with OAuth 2.0 tokens from the customer's identity provider, so the service knows who did what, not only which role.

### 6.6 · No lost updates, and an audit trail of every change

- **The problem.** Two managers moving the same job at once overwrite each other silently, and nobody can say who changed what.
- **Our approach.** A version on every job, checked against the caller's and enforced by `version_id_col`'s `WHERE version = ...`, **409 Conflict** with "read it again", and an event for every change written in the same transaction as the change.
- **In production?** Yes. Some teams send the version as an `ETag` and expect `If-Match`, and keep the audit trail in a store where nobody, not even the service, can change a row.

### 6.7 · The daily summary in the hotel's time zone

- **The problem.** The duty manager needs one answer for each hotel day, which runs from 06:00 to 06:00, in UK time, and has 23 or 25 hours when the clocks change.
- **Our approach.** UTC in the database, `zoneinfo` for Europe/London, the two ends of the day worked out on the hotel's clock and turned into UTC, and what was reported, finished and left open, from the audit trail.
- **In production?** Yes, with the time zone a setting of each hotel, and a summary worked out once a day and kept, rather than read from every job on every request.

### 6.8 · Delivery: a pre-flight check, a CI workflow and a handover note

- **The problem.** A service that works on your laptop is not yet a service another team can run, change and trust.
- **Our approach.** `python main.py check` before a start; a GitHub Actions workflow that runs lint, layout, types, migrations, the drift check and the tests with a coverage floor on every change; and a handover note that tests keep in step with the settings and the endpoints.
- **In production?** Yes, with branch protection, so nothing is merged while the checks are red, and a deployment workflow after them, which [course 7 of the track, Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship) covers.

## What the course built

From step 0.2's ten-line script, which broke on the first missing room, to a service that a hotel can run: a project anyone installs the same way (Module 1), data checked at the door (Module 2), tests that fail when the behaviour breaks (Module 3), calls to other systems with timeouts, limits and retries (Module 4), a service with safe errors, logs and health checks (Module 5), and here its database, its rules and its handover. None of it uses AI. All of it is what an AI system stands on.

## Where it goes next

**[Course 2 of the track, Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models)** starts from this service. Its capstone, the acme-hotels guest message assistant, [hotels portfolio project 1](https://github.com/IcodeNet/icode-hotel-guest-assistant), turns a guest's free-text message into a request, with a language model where this module has a form. It reuses this course's validation, test fakes, retry and limit code, and the shape of the service: a model is one more system to call with timeouts and retries, and its answer is one more input to validate. The same course adds streaming answers, which step 5.3 leaves out.

Later on the path, [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) builds agents that use tools, and an agent's tool is often a service like this one.

## Check questions

```question
id: recap-status-codes
prompt: Match each case to its answer. A staff key assigning a job. A move from done back to in_progress. A move from a stale version. A key sent with a different report. The database file cannot be opened.
options:
  - 403 Forbidden, 409 Conflict, 409 Conflict, 422 Unprocessable Content, 503 Service Unavailable
  - 401 Unauthorized, 400 Bad Request, 412 Precondition Failed, 409 Conflict, 500 Internal Server Error
  - 403 Forbidden, 422 Unprocessable Content, 409 Conflict, 409 Conflict, 503 Service Unavailable
answer: 403 Forbidden, 409 Conflict, 409 Conflict, 422 Unprocessable Content, 503 Service Unavailable
explanation: >-
  The key is right and the role may not (403). The job's state does not allow the move, or has changed since it was
  read (409, with different words). The request contradicts the key's first use (422). The service cannot work right
  now, so try later (503).
```

```question
id: recap-database-decides
prompt: Steps 6.4 and 6.6 each stop a race between two requests. What do the two solutions have in common?
options:
  - Both wait one second before writing
  - Both let the database decide at the moment of writing, with a unique index or a WHERE on the version
  - Both lock the whole table
answer: Both let the database decide at the moment of writing, with a unique index or a WHERE on the version
explanation: >-
  No single request can see another. The database sees every write, so the rule that settles a race belongs there,
  and the code turns its refusal into a clear answer.
```

```question
id: recap-handover
prompt: In your own words, what would you show a hiring manager from this module, and why does each part matter to a customer?
answer: >-
  The repository with its green CI run, the handover note and the history of changes. The CI run shows that every
  change is checked the same way; the migrations show the schema can change without losing data; the tests show
  the races and the clock changes are handled; and the handover shows the customer's team can run it without me.
explanation: >-
  A forward deployed engineer is judged by what the customer can do after they leave, and each of these is evidence
  of it.
```

## Further reading

- [SQLAlchemy 2.1: ORM quick start](https://docs.sqlalchemy.org/en/21/orm/quickstart.html), [asyncio](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html) and [configuring a version counter](https://docs.sqlalchemy.org/en/21/orm/versioning.html)
- [aiosqlite](https://aiosqlite.omnilib.dev/en/stable/), and SQLite's pages on [foreign keys](https://www.sqlite.org/foreignkeys.html), [AUTOINCREMENT](https://www.sqlite.org/autoinc.html) and [locking](https://www.sqlite.org/lockingv3.html)
- [Alembic: tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html), [autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html) and [batch migrations](https://alembic.sqlalchemy.org/en/latest/batch.html)
- [The IETF draft on the Idempotency-Key header](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/)
- [RFC 9110: HTTP semantics](https://www.rfc-editor.org/rfc/rfc9110), with [403](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.4), [409](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.10) and [If-Match](https://www.rfc-editor.org/rfc/rfc9110#section-13.1.1)
- [Python: zoneinfo](https://docs.python.org/3/library/zoneinfo.html), and [the tzdata package](https://tzdata.readthedocs.io/en/latest/)
- [GitHub Actions: workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), and [coverage.py: configuration](https://coverage.readthedocs.io/en/latest/config.html)

**Next:** the course is complete. Run `npm run certificate -- --name "Your name"` once every coding task passes, then take the capstone into a repository of your own, as step 6.8 shows.
