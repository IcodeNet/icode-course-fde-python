# Migrations with Alembic: the schema as versioned scripts

## Concept

Step 6.1 makes its tables with `create_all`, which makes any table that is missing and never touches one that exists. That is fine for an empty test database and wrong for the hotel's. Next month the service needs a new column for the engineer a job is given to. `create_all` would see that the jobs table exists and do nothing, and the service would fail on the first query that names the column. Deleting the file and starting again would delete every job.

A **migration** is a script that changes the database from one version of its **schema** (the tables, their columns and their rules) to the next, and back again. The scripts are numbered, kept in git with the code, and run in order, so every database, from a laptop to the hotel's, reaches the same schema by the same steps. This step writes the first migration with [Alembic](https://alembic.sqlalchemy.org/en/latest/), the migration tool from the authors of SQLAlchemy, and a check that the migrations and the table classes agree.

## Theory

**What Alembic keeps, and where.** `alembic init -t async migrations` made this step's set-up, from Alembic's template for async drivers ([Alembic: using asyncio](https://alembic.sqlalchemy.org/en/latest/cookbook.html#using-asyncio-with-alembic)):

- `alembic.ini`: the settings for the command line, such as where the migrations are and which database to use.
- `migrations/env.py`: how Alembic reaches the database, here through an async engine. It also names `Base.metadata`, the description of the tables from step 6.1, so Alembic can compare it with a database. When `ACME_DATABASE_URL` is set, the command line uses it, as the service does from step 6.3, so the two always work on the same file.
- `migrations/versions/`: one file per change. Each has a `revision` id and a `down_revision`, the one before it, so the files form a line. `0001` revises nothing.
- In the database, a table called `alembic_version` holds the revision the database is at.

`alembic upgrade head` runs every migration after the database's revision, up to **head**, the newest. `alembic downgrade base` runs the `downgrade` functions back to **base**, before the first. A database already at head is left alone, so the command is safe to run before every start ([Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)).

**A migration is code you read.** `upgrade()` describes the change with Alembic's operations, such as `op.create_table`, and `downgrade()` undoes it. `alembic revision --autogenerate -m "..."` writes a first draft by comparing `Base.metadata` with the database ([Alembic: autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html)), and the draft is a draft: Alembic writes a renamed column as a drop and an add, which loses its data, and it compares no CHECK rules and no `AUTOINCREMENT`. A repository test shows that it misses a CHECK rule. So you read every generated migration before you keep it, and this step's first migration is written by hand.

**SQLite and batch mode.** SQLite can change little of a table in place. Alembic's **batch mode** copies the table to a new one with the change, moves the rows across and swaps the two ([Alembic: batch migrations](https://alembic.sqlalchemy.org/en/latest/batch.html)). `env.py` turns it on with `render_as_batch=True`, and the migrations of steps 6.4 to 6.6 use `op.batch_alter_table`, so they work on SQLite as they would on a database server.

**From code, as well as from the terminal.** The tests and the service's own checks run migrations from Python:

- `alembic_config(url)` makes the settings in code: the migrations folder and the database address. Alembic's settings treat `%` as the start of a variable, so a `%` in the address is written `%%`.
- `migrate(url, to)` calls `alembic.command.upgrade`, or `downgrade` for `"base"`. Alembic runs `env.py`, which starts its own event loop with `asyncio.run`, so `migrate` is called from plain code, never from inside async code. That suits its job: migrations are a step of a release, run before the service starts, not by the service itself.

**Drift: do the migrations and the models agree?** A migration and a table class are two descriptions of the same table, written by hand, and they can disagree: a column in the class that no migration adds, or a length that differs. `drift(url)` asks Alembic's `compare_metadata` for every difference between a database and `Base.metadata`, and `[]` means none. Run it on a database that has just been migrated, and it checks the migrations against the models. The CI workflow of step 6.8 runs the same check with `alembic check`.

**Why the tests still use create_all sometimes.** Later steps' tests migrate their databases, which takes a few milliseconds. `create_all` stays for throwaway databases, and the drift check is what makes that safe: it proves the two ways give the same tables.

## Check questions

```question
id: why-not-create-all
prompt: A new release adds a column to the jobs table. What does create_all do to the hotel's existing database?
options:
  - Adds the column
  - Nothing, because the table exists, so the first query that names the column fails
  - Drops the table and makes it again
answer: Nothing, because the table exists, so the first query that names the column fails
explanation: >-
  create_all makes missing tables only. A migration says exactly what changes, and runs once on each database.
```

```question
id: upgrade-head-twice
prompt: You run alembic upgrade head on a database that is already at head. What happens?
options:
  - Every migration runs again
  - Nothing; alembic_version says the database is at head
  - An error, so it is run only once
answer: Nothing; alembic_version says the database is at head
explanation: >-
  The database records its revision, so upgrade runs only the migrations after it. That is why a release can run it
  before every start.
```

```question
id: autogenerate-read
prompt: Why do you read a migration that alembic revision --autogenerate wrote before you keep it?
options:
  - It is written in another language
  - It cannot see every change, such as a renamed column, which it writes as a drop and an add
  - It never writes a downgrade
answer: It cannot see every change, such as a renamed column, which it writes as a drop and an add
explanation: >-
  Autogenerate compares two descriptions and guesses the steps between them. A guess that drops a column loses its
  data, so a person checks it.
```

```question
id: drift-meaning
prompt: In your own words, what does drift(url) == [] prove, on a database that migrate has just made?
answer: >-
  That the migrations build exactly the tables the models describe: every column, type and whether it may be empty.
  So code written against the models works on a migrated database, and the tests' create_all tables match the real
  ones. It does not check CHECK rules or AUTOINCREMENT, which a test checks separately.
explanation: >-
  Two hand-written descriptions of one table drift apart unless something compares them on every change.
```

## Hands-on

Read `test_main.py` first. Then:

1. In `migrations/versions/0001_create_jobs.py`, write `upgrade` with `op.create_table` for every column of `JobRecord`, its two CHECK rules by name and `sqlite_autoincrement=True`, and `downgrade` with `op.drop_table`. `sa.DateTime()` stands for `UTCDateTime`: the database sees the same type.
2. In `main.py`, implement `alembic_config`, `migrate` and `drift`.

Press **Run tests**. Then, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/61    # this step's folder: 61 is step 6.2
python main.py                               # the drift before and after migrating maintenance.db
alembic current                              # the database's revision: 0001 (head)
alembic upgrade head --sql                   # the SQL a migration runs, written out instead of run
alembic downgrade base && alembic upgrade head
```

**Experiment:** change `sa.String(3)` for the room to `sa.String(30)`, delete `maintenance.db` and run `python main.py`. The drift names the column and both types.

## Recap and next

The schema is now a line of versioned scripts that every database runs in the same order, forwards with `upgrade` and back with `downgrade`, and a drift check proves that the scripts and the models agree. **Next:** step 6.3 puts the database behind the service of Module 5, without changing its API.
