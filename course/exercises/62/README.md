# The service on its database, with a readiness check that asks it

## Concept

Steps 6.1 and 6.2 keep the jobs in a migrated SQLite file, and the service of Module 5 still keeps them in a dictionary. This step joins the two. The tablet app, the front desk and the duty manager's screen already call the service, so the rule for the change is strict: **the API stays as it is**. The same request gets the same answer, `job-0001` and its `Location` included, the same 404 Not Found, the same safe 422 Unprocessable Content. What changes is underneath: the jobs survive a restart, and their numbers carry on.

The database also gives the service its first dependency that can fail while it runs. Step 5.5 says that readiness earns its keep then, and here it does: `/ready` asks the database, and says no when it cannot answer.

## Theory

**What the service is given.** Module 5's code that this module does not change, the report and its rules, the safe error answers, the request log and its request id, is in `web.py`, the same file in every Module 6 step. `rota.py` is the rota client of Module 4, as in Module 5. `main.py` holds the database code of steps 6.1 and 6.2 and the service.

**One session for each request.** A session is one conversation with the database (step 6.1), so each request gets its own: two requests sharing one would see each other's half-finished changes. FastAPI gives each request a fresh one through a **dependency with `yield`** ([FastAPI: dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/)):

```python
async def get_session(sessions: ...) -> AsyncIterator[AsyncSession]:
    async with sessions() as session:
        yield session
```

FastAPI runs the code before `yield` before the endpoint and gives it the session; the code after `yield`, here the end of the `async with`, runs once the endpoint is done, whether it succeeded or raised. Closing the session hands its connection back to the engine's pool. A test counts the connections still out after four requests: a session that is never closed keeps its connection, and under load the pool runs dry.

The **session factory** comes from the lifespan (step 5.2): at start-up the service makes one engine from `settings.database_url` and one factory, and at shutdown it disposes of the engine, which closes its connections. `get_sessions` hands the factory to `get_session`, so a test replaces just that one dependency.

**Test databases through overrides.** The tests do not run the lifespan (step 5.4), so they give their own factory with `app.dependency_overrides[get_sessions]`, on a database file in pytest's `tmp_path`, migrated as `alembic upgrade head` would ([FastAPI: testing dependencies with overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/)). Why a file, and not SQLite's `:memory:` database? An in-memory database belongs to one connection: a second connection gets an empty database of its own, as a repository test shows, and the engine's pool opens several connections. A file in `tmp_path` is shared by every connection, costs a few milliseconds, and is removed for you.

The clock is a dependency too, `get_now`, so a test fixes the time a job is reported at.

**The service never makes its own tables.** At start-up the service opens the database and nothing more. Tables come from the migrations. A service that called `create_all` at start-up would make tables with no migration history, and the first real migration would then fail on that database. A test starts the service on an empty file and checks that it is still empty.

**When the database cannot be used.** An `OperationalError` from SQLAlchemy means the database itself failed: the file cannot be opened, a table is missing, or another program held a lock for longer than SQLite waits (five seconds by default). `database_failed` answers every such error with **503 Service Unavailable** and the words "the service could not use its database", which tell the caller to try again later; the log line `database_failed` gives the error's type only, since a database's message can quote the SQL and its values (step 5.5). Any other error is still the safe **500 Internal Server Error** of step 5.3.

**Readiness that asks the database.** `database_ready` runs the cheapest query that proves the database works: `select(JobRecord.number).limit(1)` reads at most one row, and fails when the file cannot be opened or has no jobs table, as a database that nobody has migrated has not. It runs inside `asyncio.timeout(1.0)`, since a probe that hangs is worse than one that says no ([asyncio.timeout](https://docs.python.org/3/library/asyncio-task.html#asyncio.timeout)). The timeout stops our wait, not the query: on a locked database, aiosqlite's thread for that connection keeps waiting for up to SQLite's own busy timeout, 5 seconds by default, and only then gives the connection back. `/ready` answers **200 OK** only when start-up is done and the database answers; otherwise **503 Service Unavailable**. So `/ready` now turns false while the service runs, and a test drops the jobs table under a running service to see it happen. `/health` still checks nothing but the process: restarting the service does not mend its database.

## Check questions

```question
id: session-per-request
prompt: Why does each request get its own session, closed when the request ends?
options:
  - Sessions cannot be shared between functions
  - So no request sees another's half-finished changes, and every connection goes back to the pool
  - Because SQLite allows one session per file
answer: So no request sees another's half-finished changes, and every connection goes back to the pool
explanation: >-
  A session tracks one piece of work. Closing it in the dependency's yield block hands its connection back, even
  when the endpoint raises.
```

```question
id: memory-database
prompt: "Why do the tests use a file in tmp_path rather than SQLite's in-memory database, :memory:?"
options:
  - In-memory databases are slower
  - "Each connection to :memory: gets an empty database of its own, and the engine opens several connections"
  - "aiosqlite cannot open :memory:"
answer: "Each connection to :memory: gets an empty database of its own, and the engine opens several connections"
explanation: >-
  The tables made on one connection would be missing on the next. A file is shared by every connection and is
  removed with tmp_path.
```

```question
id: ready-database
prompt: Someone restores an empty copy of the database file while the service runs. What do /health and /ready answer?
options:
  - Both 200 OK
  - /health 200 OK, /ready 503 Service Unavailable
  - Both 503 Service Unavailable
answer: /health 200 OK, /ready 503 Service Unavailable
explanation: >-
  The process is alive, so liveness stays green and the platform does not restart it. The jobs table is missing, so
  readiness says no and the platform sends no traffic until someone fixes the database.
```

```question
id: no-create-all-at-start
prompt: In your own words, why does the service not make its tables when it starts?
answer: >-
  The tables come from the migrations, which also record the revision in alembic_version. Tables made with
  create_all have no revision, so the next migration would try to make them again and fail, and nobody would know
  which version the database is at.
explanation: >-
  One way to make the schema keeps every database on the same line of migrations.
```

## Hands-on

Read `test_main.py` first: its `calls` helper replaces the settings, the session factory, the clock and the rota system. Then, in `main.py`:

1. Implement `get_session`, the dependency with `yield`.
2. Implement `report_a_problem`, `get_job` and `queue` with the store functions of step 6.1.
3. Implement `database_ready` and `ready`.

Press **Run tests**. Then, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/62    # this step's folder: 62 is step 6.3
python main.py                               # the service in memory, on a database in a temporary folder
mypy main.py
alembic upgrade head                         # makes maintenance.db here
ACME_SERVICE_API_KEY=local-key-0123456789 ACME_ROTA_API_KEY=demo uvicorn main:create_app --factory --no-access-log
```

On Windows, set the two keys first, as in step 2.3. While it runs, `curl -i http://127.0.0.1:8000/ready` answers 200 OK. Stop the service, rename `maintenance.db`, start it again, and `/ready` answers 503 Service Unavailable: the service opened an empty new file and found no jobs table.

## Recap and next

The service keeps Module 5's API and keeps its jobs in the database: one session per request from a dependency, test databases given through overrides, 503 Service Unavailable when the database fails, and a readiness check that asks the database. **Next:** step 6.4 makes a report safe to send twice.
