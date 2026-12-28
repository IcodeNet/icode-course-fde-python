# Job records in SQLite with SQLAlchemy 2

## Concept

Module 5 ends with a service that other systems can call, and step 5.1 says plainly what it lacks: the jobs live in a dictionary, so a restart loses every one of them, and two copies of the service each have their own. A hotel cannot run on that. The night shift's leak in room 214 has to be there when the morning shift arrives, whatever happened to the process in between.

This module is the capstone: the **acme-hotels maintenance log**, the service behind our [hotels portfolio project 5](https://github.com/IcodeNet/icode-hotel-ops-log), the housekeeping and maintenance log for a synthetic hotel group. It builds on every module before it, and it starts where the jobs are kept. This step keeps them in **SQLite**, a database that lives in a single file, through **SQLAlchemy 2**, the library that most Python services use to talk to a database. Nothing here is the web service yet: the step writes the functions that save and read jobs, and step 6.3 puts them behind the API.

## Theory

**A table, described by a class.** A database keeps rows in tables, and every row of a table has the same columns. SQLAlchemy's ORM (object-relational mapper) lets a Python class describe a table, and an object of that class stand for a row ([SQLAlchemy: ORM quick start](https://docs.sqlalchemy.org/en/21/orm/quickstart.html)):

```python
class JobRecord(Base):
    __tablename__ = "jobs"
    number: Mapped[int] = mapped_column(primary_key=True)
    room: Mapped[str] = mapped_column(String(3))
    reported_at: Mapped[datetime] = mapped_column(UTCDateTime)
```

`Mapped[int]` is a type hint, so mypy checks every use of `record.number` as it checks any other `int` (step 1.3). The **primary key** is the column that names each row; SQLite gives each new job the next number. The callers still see `job-0001`: `job_id(1)` makes the text from the number, and `job_number("job-0001")` reads it back, so the API of Module 5 stays as it is. SQLite stores whole numbers up to 2^63 - 1, about nine million million million, and `int()` refuses text of more than 4,300 digits, so `job_number` gives 0, a number no job has, for an id beyond either limit: such an id finds no job, rather than raising an error that a caller would see as 500 Internal Server Error.

**Rules the database keeps.** Pydantic already refuses an urgency of `"panic"` (step 2.1). The table refuses it too, with a **CHECK constraint**, a rule the database applies to every row it stores: `urgency IN ('low', 'normal', 'urgent')`. The status column has one for the four statuses of a job's life, which step 6.5 puts to work. Two layers may look like one too many; the second one catches the bug in our own code, or the script someone runs by hand at night, that the first never sees. A test in this step makes such a bug on purpose, with `Report.model_construct`, which skips validation.

`sqlite_autoincrement=True` makes SQLite remember the highest number it has given, so a job's number is never used again, even if the newest job were deleted; without it, SQLite would reuse the number of a deleted newest row. A repository test checks both.

**Async, and why there is a driver called aiosqlite.** The service's endpoints are `async` (step 5.1), so a slow call must not stop the event loop, the part of async Python that switches between waiting tasks (step 4.2). Python's own `sqlite3` module blocks while it works. [aiosqlite](https://aiosqlite.omnilib.dev/en/stable/) runs each connection's work in a thread of its own and lets the event loop go on. SQLAlchemy's async mode uses it when the address starts with `sqlite+aiosqlite://` ([SQLAlchemy: asyncio](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html)). SQLite still lets only one writer in at a time, so writes wait their turn: fine for one hotel, and the handover of step 6.8 says when it stops being fine.

**The engine, sessions and transactions.**

- The **engine** (`create_async_engine`) holds a pool of connections to the database, opened when needed and reused. A service makes one at start-up.
- A **session** is one conversation with the database: it tracks the objects you add or change, and sends them when you **flush** or **commit**.
- A **transaction** is a group of changes that the database keeps all together or not at all. `async with session.begin():` starts one, commits it when the block ends, and **rolls it back** (undoes every change in it) if anything in the block raises. `add_jobs` records a batch of reports in one transaction, so the tablet's three reports from room 214 are saved together or not at all.

`flush()` inside the block sends the inserts, which gives each record its number before the commit.

**Two settings that async mode needs.**

- **expire_on_commit=False.** By default, a commit marks every object as out of date, so reading `record.room` afterwards loads it from the database again. In async mode that hidden load cannot run, and raises `MissingGreenlet`. With `expire_on_commit=False`, the values read before the commit stay usable ([SQLAlchemy: preventing implicit IO](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html#asyncio-orm-avoid-lazyloads)).
- **Foreign keys on.** SQLite checks foreign keys (a column that must name a row of another table, which step 6.6 adds) only when each connection asks with `PRAGMA foreign_keys=ON`, and the setting does nothing inside a transaction ([SQLite: foreign keys](https://www.sqlite.org/foreignkeys.html)). `make_engine` asks the moment each connection opens, with an event listener on the engine.

**Times in UTC.** A report's time is a moment, and the same moment has a different clock reading in London and in UTC (Coordinated Universal Time, the reference the world's clocks are set from). SQLite has no type for a moment with its time zone, so SQLAlchemy's `DateTime` gives back a **naive** datetime, one with no time zone, even when an aware one went in. The given `UTCDateTime` type refuses a naive time, stores every time in UTC and marks it as UTC when it comes back. Step 6.7 shows the times in the hotel's own zone.

**Tables for the tests.** `create_tables` makes the tables from the classes with `Base.metadata.create_all`. That is enough for a new, empty test database. A real database needs a history of changes, which step 6.2 adds.

## Check questions

```question
id: why-database
prompt: What does a database add that Module 5's dictionary of jobs does not have?
options:
  - Faster lookups by job id
  - The jobs outlive the process, and every copy of the service sees the same jobs
  - Validation of each report
answer: The jobs outlive the process, and every copy of the service sees the same jobs
explanation: >-
  A dictionary lives in one process's memory. The database file stays when the process stops, and a test in this step
  reads the jobs back with a second engine, as a restart would.
```

```question
id: transaction-all-or-none
prompt: add_jobs saves three reports, and the third breaks a rule of the table. What is saved?
options:
  - The first two
  - None of them, because the transaction rolls back
  - All three, with the third marked as broken
answer: None of them, because the transaction rolls back
explanation: >-
  The three inserts are one transaction. An error inside async with session.begin() undoes every change in it, so the
  database is as it was before.
```

```question
id: check-constraint-why
prompt: Pydantic already refuses an unknown urgency. Why does the table have a CHECK rule as well?
options:
  - SQLite needs it to store text
  - It catches what never goes through Pydantic, such as a bug in our own code or a script run by hand
  - It makes the queries faster
answer: It catches what never goes through Pydantic, such as a bug in our own code or a script run by hand
explanation: >-
  Validation guards one door. The database's own rules guard every door, so a row that breaks them is never stored.
```

```question
id: expire-on-commit
prompt: In your own words, why does this step's session factory use expire_on_commit=False?
answer: >-
  By default a commit marks every object as out of date, so the next read of an attribute loads it again. In async
  mode that load cannot happen without an await, so SQLAlchemy raises MissingGreenlet. With expire_on_commit=False
  the values read before the commit stay usable, such as the number of a job just saved.
explanation: >-
  Async mode makes every trip to the database visible as an await. A hidden load on attribute access would be a trip
  nobody awaited.
```

## Hands-on

Read `test_main.py` first: its `url` fixture makes a new database file for each test, with `make_engine`. So until you write `make_engine`, every test stops in that fixture, and pytest reports 11 errors rather than failures. Then, in `main.py`:

1. Implement `make_engine` and `make_sessions`, as their docstrings say.
2. Implement `add_jobs`, with one transaction for the whole batch.
3. Implement `find_job` and `open_jobs`. `select(JobRecord).where(...).order_by(...)` builds the query, and `await session.scalars(query)` runs it and gives the records.

Press **Run tests**. Then, in a terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/60    # this step's folder: 60 is step 6.1
python main.py                               # two jobs, read back by a second engine
python main.py                               # again: job-0003 and job-0004, and the first two are still there
mypy main.py
```

**Experiment:** delete `maintenance.db` and run `python main.py` again: the numbers start at job-0001. That file is the whole database; step 6.8's handover says how to back it up.

## Recap and next

The jobs now live in a file that outlives the process: typed table classes, an async engine, a session per piece of work, transactions that keep a batch together, and rules that the database enforces itself. **Next:** step 6.2 makes the tables with migrations, so the schema can change after the customer's team has data in it.
