# Delivery: a pre-flight check, a CI workflow and a handover note

## Concept

Steps 6.1 to 6.7 leave a service that works on your laptop and is tested there. A forward deployed engineer's job ends somewhere else: with the customer's team running it, changing it and trusting it after you have gone. Three things stand between the two. Whoever starts the service needs to know, before it takes traffic, that its database is the one the code expects. Every change the team makes needs the same checks you ran, every time, without anyone remembering to run them. And the team needs to know how to run, configure and operate the service, and what it does not do, written where they will look.

This step delivers all three: `python main.py check`, a **CI workflow** (continuous integration: the checks that run on every change, on a computer that is not yours), and a **handover note**. The workflow and the note are files you write, and the step's tests read them as GitHub and the customer's team would, checking them against the service itself.

## Theory

**A pre-flight check.** `/ready` says whether the service can use its database once it runs (step 6.3); it cannot say why not. `preflight(url)` says, in words, before the start:

- the database cannot be opened: check the address and the folder;
- it is behind: it is at revision `0003` and the code needs `0004`, so run `alembic upgrade head`;
- it has drifted: its tables differ from the models, because someone changed a table by hand or a model without a migration (step 6.2).

`current_revision` reads the database's `alembic_version`, and `newest_revision` the newest migration file. `python main.py check` reads the settings as the service would, prints each problem, and exits with 1 when there is one: a script or a platform can stop a release on it.

**The service as a project of its own.** In the customer's repository, this folder is the whole project, and its `pyproject.toml` says so: the pinned packages the service needs, a `dev` group with the tools only the checks need (step 1.1), and the settings of ruff, mypy and coverage. Run `uv lock` once in the folder, which needs the internet, as `uv add` does in step 1.1, and commit `uv.lock` with the code. `uv sync --locked` then installs exactly what the lock pins, and fails if the lock is out of date.

Coverage needs one setting that is easy to miss: `concurrency = ["greenlet", "thread"]`. SQLAlchemy's async mode runs its own work in greenlets, small threads of execution that switch back and forth with our code, and without the setting coverage loses track of our lines after each switch and reports them as never run ([coverage.py: concurrency](https://coverage.readthedocs.io/en/latest/config.html#run-concurrency)). A repository test measures this step's service tests both ways.

**The CI workflow.** GitHub Actions runs a **workflow**, a YAML file in `.github/workflows/`, on the events it names ([GitHub: workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)). The workshop does not show hidden folders, so you write it here as `ci.yml`, and in your own repository it goes in `.github/workflows/ci.yml`. The tests ask for:

- `on:` both `push` and `pull_request`, so every change is checked before and after it is merged. YAML 1.1, which GitHub and PyYAML follow, reads a bare `on` as the value `true`; the tests allow for that.
- `permissions: contents: read`, so the workflow's token can read the code and nothing else, and a `timeout-minutes` on the job, so a stuck run stops.
- `actions/checkout` and `astral-sh/setup-uv`, each pinned to a release such as `@v7`, or better, to the full commit id with the release in a comment, so the code that runs cannot change under the same name. This repository's own workflow does that. Give `setup-uv` the `version` of uv too, the release the course installs (`0.14.0`): without it, the action installs the newest uv, which may read or rewrite `uv.lock` differently from the uv that wrote it.
- Each check, through the locked environment: `uv sync --locked`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy main.py`, `uv run alembic upgrade head` and then `uv run alembic check`, which fails when the migrated database differs from the models, and `uv run pytest --cov=main` with `--cov-fail-under`, a **coverage floor** between 80 and 100. Step 3.4 says what a floor proves and what it does not: lines that no test runs fail the build, and lines that run unchecked do not.
- No key in the file: a workflow file is public to everyone who can read the repository. A service that needs secrets in CI gets them from the repository's encrypted secrets.

`test_service.py` is the service's own suite of tests, the kind step 5.4 asks you to write, so the workflow has something to measure. The tests also run ruff and mypy on this folder, as the workflow will.

**The handover note.** `HANDOVER.md` is for the people who run the service after you. The tests check that it has its six sections, in order, each written; and they check it against the code, so it cannot fall behind:

- **What the service does** names every endpoint in the service's own OpenAPI description, and every status the service answers, with its name: 409 Conflict, not just 409.
- **Run it** gives `uv sync`, `alembic upgrade head`, `python main.py check` and `uvicorn main:create_app --factory`, in the order they are run.
- **Configure it** names every setting, from `Settings` itself: add a setting and the test asks for its line.
- **Operate it** covers `/health`, `/ready`, the JSON logs, `X-Request-ID` and the pre-flight check.
- **Change the schema** covers making a migration with `alembic revision --autogenerate`, applying it, checking it and undoing it.
- **Known limits** lists at least three things the service does not do yet, and says how jobs from before migration `0004` show in the summary (step 6.7). Saying them plainly is what lets a team trust the rest.

Neither file may hold a key: show a placeholder, such as `<a key of 16 characters or more>`.

## Check questions

```question
id: preflight-why
prompt: /ready already says when the database cannot be used. What does python main.py check add?
options:
  - Nothing; it is the same check
  - It runs before the start and says why, such as a database one migration behind, with the command that fixes it
  - It restarts the service
answer: It runs before the start and says why, such as a database one migration behind, with the command that fixes it
explanation: >-
  A probe answers yes or no for a platform. A person starting a release needs the reason, and a script needs an exit
  code to stop on.
```

```question
id: locked
prompt: Why does the workflow install with uv sync --locked rather than uv sync?
options:
  - It is faster
  - It installs exactly what uv.lock pins, and fails if the lock is out of date, so CI tests what production runs
  - It skips the dev tools
answer: It installs exactly what uv.lock pins, and fails if the lock is out of date, so CI tests what production runs
explanation: >-
  Without --locked, uv may update the lock to match pyproject.toml, and the run would test packages nobody chose.
```

```question
id: alembic-check-ci
prompt: A colleague adds a column to JobRecord and forgets the migration. Which step of the workflow fails?
options:
  - uv run ruff check
  - uv run alembic check, after alembic upgrade head, because the migrated database differs from the models
  - None of them
answer: uv run alembic check, after alembic upgrade head, because the migrated database differs from the models
explanation: >-
  The migrations build the tables without the column, and the models have it. alembic check compares the two, as
  drift does in step 6.2.
```

```question
id: handover-tests
prompt: In your own words, why do the tests check the handover against the service, rather than only its headings?
answer: >-
  A handover that is right on the day it is written goes wrong the day someone adds a setting or an endpoint. Reading
  the settings and the endpoints from the code means that change fails the tests until the note says what changed,
  so the note stays true for as long as the tests run.
explanation: >-
  Documentation that a test reads is documentation that cannot quietly fall behind.
```

## Hands-on

Read `test_main.py`, `test_service.py` and `pyproject.toml` first. Then:

1. In `main.py`, implement `preflight`.
2. Write `ci.yml`.
3. Write `HANDOVER.md`, for a reader who has never seen the service.

Press **Run tests**: a failing test says what is missing. Then, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/67    # this step's folder: 67 is step 6.8
export ACME_STAFF_API_KEY=staff-key-0123456789 ACME_MANAGER_API_KEY=manager-key-0123456789 ACME_ROTA_API_KEY=demo
python main.py check                         # problem: the database is at revision none ...
alembic upgrade head
python main.py check                         # ready to start
pytest --cov=main --cov=web --cov-report=term-missing
```

On Windows, set the three keys with `set` in Command Prompt or `$env:` in PowerShell, as in step 2.3.

**Take it with you:** copy this folder into a new repository of your own, move `ci.yml` to `.github/workflows/ci.yml`, run `uv lock`, and push. The workflow runs on GitHub, and the green check, the handover and the history of the repository are what you show a hiring manager. `test_main.py` goes with it: it reads the workflow from `.github/workflows/ci.yml` when there is no `ci.yml` beside it, so the same tests pass there. Commit `uv.lock`, and leave out `.venv` and any `.db` file.

## Recap and next

The service is ready to hand over: a pre-flight check that names what is wrong before a start, a CI workflow that runs every check with a coverage floor on every change, and a handover note that the tests keep in step with the code. **Next:** the Module 6 recap, and the course's end.
