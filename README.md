# Production Python for AI engineers

AI engineers spend most of their time on ordinary software: reading a customer's data, checking it, calling other systems, handling failures, testing and serving an API. Many people who come to AI from notebooks or scripts can make a model answer once, and their code breaks on the first bad input, slow service or second user. This course teaches that software as engineering in its own right, in Python, before any AI is added.

**The goal:** write Python the way production AI teams do: a project anyone can install the same way, typed and checked code, validated data, tests that fail when the behaviour breaks, calls to other systems with timeouts, limits and retries, and a small API service that a customer's team can run and take over.

**What we build:** step by step, the acme-hotels maintenance log, the housekeeping and maintenance service of an invented hotel group, and the first version of [hotels portfolio project 5, icode-hotel-ops-log](https://github.com/IcodeNet/icode-hotel-ops-log).

**Why:** hotel staff report broken things on paper and in chat, and jobs get lost or done twice. At the end you can show an employer or a customer a tested, documented service that their own team can run and change.

**Who it is for:** people who know basic Python (variables, functions, lists, dictionaries, loops and `if`) and can use a terminal and git at a basic level. No AI knowledge is needed.

**Free and offline.** There is no account, no API key and no charge. Every example follows the Acme Riverside Hotel, part of acme-hotels, an invented hotel group: every room, report and member of staff is made up. `npm run setup` installs the tools and libraries the lessons use (pytest, [uv](https://docs.astral.sh/uv/), [ruff](https://docs.astral.sh/ruff/), [mypy](https://mypy.readthedocs.io/en/stable/), [Pydantic](https://pydantic.dev/docs/validation/latest/get-started/), [pydantic-settings](https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/), [httpx](https://www.python-httpx.org/), [Hypothesis](https://hypothesis.readthedocs.io/en/latest/), [pytest-cov](https://pytest-cov.readthedocs.io/en/latest/), [tenacity](https://tenacity.readthedocs.io/en/latest/), [FastAPI](https://fastapi.tiangolo.com/), [uvicorn](https://uvicorn.dev/), [structlog](https://www.structlog.org/en/stable/), [SQLAlchemy](https://docs.sqlalchemy.org/en/21/) with [aiosqlite](https://aiosqlite.omnilib.dev/en/stable/) and greenlet, [Alembic](https://alembic.sqlalchemy.org/en/latest/), tzdata and [PyYAML](https://pyyaml.org/wiki/PyYAMLDocumentation)) into the course's own Python environment, at the versions pinned in [`pyproject.toml`](pyproject.toml) and [`requirements.lock`](requirements.lock).

Every lesson connects a concept, the theory with links to official sources, check questions with explained answers, and a coding task with tests, in [Icode Workshop](https://github.com/IcodeNet/Icode-workshop), the course engine. The reviewed plan of the whole course is [`docs/course-plan.md`](docs/course-plan.md).

## The lessons

| # | Lesson | The idea | You build | Status |
|---|---|---|---|---|
| 0.1 | Start here | The goal, the main terms and the path | A check that this computer has the tools Module 1 uses, comparing versions as numbers | Written |
| 0.2 | A ten-line script meets real reports | Code that trusts the shape of typed data breaks on a missing room, a room that does not exist and a report in capitals | A reader that keeps every good report and sets the unclear ones aside, with a reason | Written |
| 0.3 | Recap | What Module 0 solved | | Written |
| 1.1 | A project anyone can install, with uv | `pyproject.toml` and `uv.lock`, the src layout, dev groups, a stale lock | The acme-maintenance project, and a check that its lock file is in step | Written |
| 1.2 | Lint and format with ruff | Rule families, fixing rather than silencing, one layout | A colleague's handover list with its two hidden bugs found and fixed | Written |
| 1.3 | Type hints, checked by mypy | `X \| None`, narrowing, `Literal`, strict mode | Directions for the engineer's round that handle a room that does not exist | Written |
| 1.4 | Recap | What Module 1 solved | | Written |
| 2.1 | Pydantic models and field rules | A model of a report: a room pattern, text lengths, a `Literal`, refusing unknown fields | A batch reader that keeps every good report from the tablet and names the fields of each bad one | Written |
| 2.2 | Custom validators and safe error messages | Before and after validators, `PydanticCustomError`, errors that never repeat the input | The service's answer: a job, or a 422 that names each field and problem in plain words | Written |
| 2.3 | Settings and secrets from the environment | pydantic-settings, `.env` that git ignores, `SecretStr`, failing at start-up | Settings for the rota system, with a key that never prints and a clear stop when it is missing | Written |
| 2.4 | Recap | What Module 2 solved | | Written |
| 3.1 | Your own tests: fixtures and parametrised cases | Fixtures, `parametrize`, checking the whole answer, tests that catch planted bugs | Tests of the report code from Module 2, and the duty manager's queue order | Written |
| 3.2 | A fake rota system with httpx.MockTransport | A fake behind the real client, what each call sends, timeouts and error answers on demand | A call to the staff rota system, tested with no network, where every failure is one clear error | Written |
| 3.3 | Property-based tests with Hypothesis | Properties, strategies, shrinking, Unicode categories | Properties that find an issue no one can see, and the rule that refuses it | Written |
| 3.4 | What coverage proves, and what it does not | pytest-cov, line and branch coverage, a function that is 100% covered and wrong | Who is on shift across midnight, with tests at every edge | Written |
| 3.5 | Recap | What Module 3 solved | | Written |
| 4.1 | Timeouts: the four limits on every call | httpx's connect, read, write and pool timeouts, a read timeout from measured answers, idempotent methods | A rota client whose every timeout says which limit ran out and whether the request may be sent again | Written |
| 4.2 | A week at once: async calls and a cap on how many are in flight | `httpx.AsyncClient`, `asyncio.TaskGroup`, `asyncio.Semaphore`, `except*` | The duty manager's week view: seven days at once, never more than four calls in flight | Written |
| 4.3 | A rate limit of our own, tested with a fake clock | Evenly spaced starts, claiming before `await`, `time.monotonic`, injected clocks | At most 5 calls a second to the rota system, proved in a millisecond with a fake clock | Written |
| 4.4 | Retries with tenacity: back-off, jitter, Retry-After and a deadline | Which failures to retry, exponential back-off with full jitter, `Retry-After`, one deadline | A rota call that survives failures that pass, and gives up with the real reason | Written |
| 4.5 | Safe to repeat: a POST retried with an idempotency key | Idempotency keys, 409 Conflict, 422 Unprocessable Content, requests that never left | A call-out that a lost answer never turns into a second engineer | Written |
| 4.6 | Recap | What Module 4 solved | | Written |
| 5.1 | A FastAPI service: a report in, a job out | Endpoints from Pydantic models, 201 Created and 404 Not Found, the OpenAPI description, an app factory | The maintenance service: a report in, a job out, with its own `/docs` page | Written |
| 5.2 | Dependencies: settings, the rota client and an API-key check | `Depends`, the lifespan, `dependency_overrides`, `secrets.compare_digest` on bytes, 401 Unauthorized | Every endpoint behind one key check, and who is on shift from Module 4's rota client | Written |
| 5.3 | Safe error replies and a limit on the request body | Exception handlers, why `hide_input_in_errors` is not enough, a safe 500, `max_body_size` and 413 Content Too Large | Error answers that never repeat the input or show the inside of the service | Written |
| 5.4 | Testing the service in memory with httpx.ASGITransport | ASGI, what the transport does and does not run, `raise_app_exceptions`, smoke tests | Your own tests of the whole service, and the duty manager's queue, catching seven planted bugs | Written |
| 5.5 | Structured logs, a request id and health checks | structlog, context variables, middleware, what never to log, liveness and readiness | One JSON line per request, tied by an id the caller sees, and `/health` and `/ready` | Written |
| 5.6 | Recap | What Module 5 solved | | Written |
| 6.1 | Job records in SQLite with SQLAlchemy 2 | Typed table classes, an async engine on aiosqlite, sessions, transactions, rules the database enforces, times in UTC | Jobs that outlive the process, saved all together or not at all | Written |
| 6.2 | Migrations with Alembic: the schema as versioned scripts | Alembic's async template, upgrade and downgrade, `alembic upgrade head`, a check that migrations and models agree | The first migration, and the drift check the CI runs | Written |
| 6.3 | The service on its database, with a readiness check that asks it | A session per request from a dependency, test databases through overrides, 503 Service Unavailable, `/ready` from the database | Module 5's API, unchanged, on SQLite, ready only when its database is | Written |
| 6.4 | Safe to repeat: idempotency keys kept in the database | A unique index, insert first and look second, a fingerprint of the report, 422 for a reused key | One job for a report sent five times at once | Written |
| 6.5 | Statuses and permissions: a job's life, and who may move it | Set statuses, 409 Conflict for a wrong move, a key per role, 403 Forbidden | Staff and the duty manager, each allowed their own moves | Written |
| 6.6 | No lost updates, and an audit trail of every change | Optimistic locking with `version_id_col`, `StaleDataError`, one transaction for a change and its record | Two managers at once, one told to read again, and every change in a history | Written |
| 6.7 | The daily summary in the hotel's time zone | UTC in the database, `zoneinfo`, a day of 23 or 25 hours, one clock reading that is two moments | What each hotel day reported, finished and left open | Written |
| 6.8 | Delivery: a pre-flight check, a CI workflow and a handover note | `python main.py check`, GitHub Actions with a coverage floor, a handover that tests keep in step with the code | A service the customer's team can run and take over | Written |
| 6.9 | Recap | What Module 6 solved, and where course 2 picks it up | | Written |

The # column is the step number that the workshop shows: the module, a dot, and the step's place in the module.

## Where this course fits

It is course 1 of the **forward deployed AI engineer** track. A forward deployed engineer works inside a customer's organisation: they find the problem, build a working AI system, take it into production and stay until the customer's team has adopted it.

1. **This course:** the engineering under every AI system. Its capstone builds the first version of [icode-hotel-ops-log](https://github.com/IcodeNet/icode-hotel-ops-log), a project in iCode's hotels portfolio.
2. [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models): its capstone, the acme-hotels guest message assistant, reuses this course's validation, test fakes, retry and limit code, and the shape of the service.
3. [MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents).
4. [Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval).
5. [Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals).
6. [Data pipelines for AI](https://github.com/IcodeNet/icode-course-fde-data).
7. [Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship).
8. [The field engagement capstone](https://github.com/IcodeNet/icode-course-fde-capstone).

Later on the path, [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) builds agents that use tools.

## What you need

- **Python 3.12 or later**, from [python.org](https://www.python.org/downloads/).
- **Node.js 22.13 or later**, with npm. You write Python; Node.js runs Icode Workshop.
- **Git.**
- **The internet once in step 1.1**, for `uv add`, and once in step 6.8, for `uv lock`. The tests never need it.

## Start

```sh
git clone https://github.com/IcodeNet/icode-course-fde-python.git
cd icode-course-fde-python/course
npm run help     # shows the set-up step by step; it only looks, so run it whenever you are unsure
npm run setup    # installs the course engine and a private Python environment in course/.venv
npm run doctor   # checks the engine, Node.js, Python, and the uv, ruff and mypy commands
npm start        # opens the workshop at http://127.0.0.1:5173
```

Run every `npm` command in the `course` folder. `npm run setup` installs the exact package versions from `requirements.lock` into a virtual environment, a private folder of Python packages, so nothing is installed system-wide.

Pick a lesson, edit **Your code**, then choose **Run tests**. Your work is saved in `course/.workshop/`, which git ignores. **Reset your code to the starter** brings the starter back and keeps a backup.

Each lesson has commands to run yourself, in the step's own folder:

```sh
cd course
source .venv/bin/activate                          # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/10          # the step's folder: 10 for step 1.1
uv lock --check
```

The folder is the step's ID; [`docs/authoring.md`](docs/authoring.md#reserved-ids) lists every ID with its step number.

### Run it in the cloud (GitHub Codespaces)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/IcodeNet/icode-course-fde-python)

The dev container comes with Node.js 22, Python 3.12 and Git. When the codespace is created it runs `cd course && npm run setup`; each time a client attaches, the workshop starts and opens in a browser tab (port 5173). Keep the forwarded ports private, the default. A codespace runs under your own GitHub account and uses its monthly allowance ([how Codespaces use is measured](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)). Stop it when you take a break. Your progress in `course/.workshop/` lives in the codespace, not in git, so pushing does not save it, and deleting the codespace deletes your progress. Before you delete it, download that folder or copy the files you want to keep.

## Course commands

From `course/`:

| Command | What it does |
|---|---|
| `npm run help` | A set-up tutorial in the terminal: shows what is done, explains each step and gives the next command. It changes nothing |
| `npm run setup` | Installs the engine and the Python environment, with pytest, uv, ruff, mypy, Pydantic, pydantic-settings, httpx, Hypothesis, pytest-cov, tenacity, FastAPI, uvicorn, structlog, SQLAlchemy, aiosqlite, greenlet, Alembic, tzdata and PyYAML |
| `npm run doctor` | Checks the engine, Node.js, Python, the packages and the uv, ruff and mypy commands |
| `npm start` | Starts the workshop |
| `npm run validate` | Checks the course structure and the check questions |
| `npm test` | Checks that every starter fails, every solution passes, and the learner journey works. Each step runs within its own time limit, the one a learner gets: 15 seconds, or the `testTimeoutSeconds` in its `lab.json` |
| `npm run test:tools` | Unit tests for the course's runner scripts |
| `npm run certificate -- --name "Your name"` | Issues a certificate once every coding task passes |

From the repository root, with the course's environment active:

| Command | What it does |
|---|---|
| `python -m pytest` | The repository's own tests: the pins agree, every step has the same tests in its starter and solution, and ruff, mypy, uv, Pydantic, pydantic-settings, httpx, Hypothesis, coverage, tenacity, FastAPI, Starlette, uvicorn, SQLAlchemy, SQLite, Alembic, zoneinfo and PyYAML behave as the lessons say |
| `ruff check .` and `ruff format --check .` | Lint and layout checks of every starter and solution. Step 1.2's starter breaks the rules on purpose, so it is excluded |

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push and pull request: the link checker's unit tests and a JSON check of the manifests (`verify`), then set-up, lint, the repository tests, the runner scripts' tests, `validate` and the engine acceptance (`course`). Only one repository test, the stale lock check, reads the package index. [`.github/workflows/links.yml`](.github/workflows/links.yml) checks external links in changed Markdown files on pull requests, and every link every night.

## Reporting a problem

In the workshop, the flag in each step header (**Report a problem with this step**) opens a new issue with the step and versions filled in. You can also open one from [Issues](https://github.com/IcodeNet/icode-course-fde-python/issues/new/choose). Never include keys, tokens or personal data.

## Licence

[MIT](LICENSE), copyright iCode.net Limited.
