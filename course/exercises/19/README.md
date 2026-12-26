# Recap: what we learned

Module 1 answers "it works on my machine". The maintenance code becomes a project that installs the same way everywhere, follows written rules, and says what each value is, with a machine checking all three. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 1.1 · A project anyone can install, with uv

- **The problem.** Code with no list of what it needs installs differently on every machine, and a lock file that nobody re-made no longer describes the project.
- **Our approach.** `uv init --package --no-workspace` for a package in the src layout; `uv add` for dependencies and `uv add --dev` for the tools; `uv.lock` for exact versions. A hand-written check that compares pyproject.toml with the lock's copy of it, next to `uv lock --check`.
- **In production?** Yes. CI installs with `uv sync --locked`, which fails on a stale lock, so what is tested is what is shipped. A tool such as Renovate or Dependabot proposes version updates as pull requests, and the lock changes only in a reviewed change.

### 1.2 · Lint and format with ruff

- **The problem.** Code that runs and reads well can still share one default list between calls, and hide a misspelt urgency behind a bare `except`.
- **Our approach.** One rule set for the project in `[tool.ruff.lint]`, with bugbear (`B`) turned on; every finding fixed in the code, none silenced; one layout from `ruff format`.
- **In production?** Yes. `ruff check` and `ruff format --check` run in CI on every change, and often in the editor on save. A `# noqa` comment names its rule and its reason, and a reviewer questions it.

### 1.3 · Type hints, checked by mypy

- **The problem.** A function that may return `None`, used as if it always returns a room, crashes on the first missing room; a misspelt urgency goes into the list without a word. Tests that never take that path pass.
- **Our approach.** Hints on every function, `Room | None` where a value may be missing, a `Literal` for the three urgencies, and mypy in strict mode. No `type: ignore` and no `Any`.
- **In production?** Yes. mypy runs in CI next to ruff and the tests. A team that inherits untyped code adds hints one module at a time, and turns strictness on for each module as it is done.

## Check questions

```question
id: recap-three-checks
prompt: Which check stops a stale uv.lock from reaching production?
options:
  - ruff check, because it reads pyproject.toml
  - '`uv sync --locked` (or `uv lock --check`) in CI, because it fails when the lock no longer matches pyproject.toml'
  - mypy, because it checks types
answer: "`uv sync --locked` (or `uv lock --check`) in CI, because it fails when the lock no longer matches pyproject.toml"
explanation: >-
  Only uv compares the two files. ruff and mypy check the code, not what the project installs.
```

```question
id: recap-which-tool
prompt: The bug is `def add_job(job, jobs=[])`. Which tool finds it before any test is written?
options:
  - mypy in strict mode
  - ruff, with the bugbear rules (B006) turned on
  - uv lock --check
answer: ruff, with the bugbear rules (B006) turned on
explanation: >-
  The types are fine: it is a list of jobs. The problem is the pattern, a mutable default, which is exactly what
  bugbear's B006 looks for. With only E and F selected, ruff says nothing.
```

```question
id: recap-handover
prompt: In your own words, why does a customer's team care that the project runs uv, ruff and mypy in CI?
answer: >-
  They inherit the code. With the checks in CI, every change they make is held to the same rules that we followed:
  the same versions install, the same mistakes are caught and the layout stays the same, without anyone having to
  remember. The checks are part of the handover, not a habit of the people who wrote the code first.
explanation: >-
  The capstone in Module 6 ends with a CI workflow and a written handover note for exactly this reason.
```

## Further reading

- [uv: locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/), for `uv lock --check` and `uv sync --locked`
- [uv: creating projects](https://docs.astral.sh/uv/concepts/projects/init/), for `--package` and the src layout
- [Python Packaging User Guide: src layout and flat layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)
- [ruff: the rules](https://docs.astral.sh/ruff/rules/), with every code and family
- [mypy: using mypy with an existing code base](https://mypy.readthedocs.io/en/stable/existing_code.html)
- [Homer AI: the toolbox notebook on uv, Ruff and other tools](https://github.com/IcodeNet/homer-ai/blob/main/notebooks/A_toolbox/A_06_other_tools.ipynb), for using uv with notebooks

**Next:** Module 2 (planned) turns to the data that arrives from outside: the reports themselves, checked with Pydantic.
