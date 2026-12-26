# A project anyone can install, with uv

## Concept

Module 0 ends with code that reads the hotel's reports safely, and nothing else: no list of what it needs, no way for a colleague to install it, no promise that the next person gets the same versions. That is "it works on my machine". A customer's team inherits the code, so it has to install the same way on their laptops, on the build server and in production.

This step makes the maintenance code a **project**: a folder that says what it is, what it needs and how to install it, with tools that read it. The tool is [uv](https://docs.astral.sh/uv/), a fast installer and project manager for Python. It is already in the course's environment.

**Already met uv?** The [Homer AI toolbox notebook on uv, Ruff and other tools](https://github.com/IcodeNet/homer-ai/blob/main/notebooks/A_toolbox/A_06_other_tools.ipynb) introduces `uv sync`, `uv run` and `uv add`, and the idea of `pyproject.toml` as the list of what a project needs. This step starts from there and covers what a customer's project also needs: how to make one, how its code is laid out, which dependencies are for everyone and which are for developers, and how to prove that the lock file is current.

## Theory

**Two files, two jobs.** `pyproject.toml` says what the project **asks for**: "httpx, version 0.28 or later" (`httpx>=0.28`), a range written by a person. `uv.lock` records what uv **chose**: one exact version of every package, including the packages those packages need, with a hash (a fingerprint of each file) so that a changed download is refused. People edit `pyproject.toml`; uv writes `uv.lock`. Both go into git.

**A lock file can go stale.** uv.lock also keeps a copy of what pyproject.toml asked for when the lock was made: for the project's own entry, `metadata.requires-dist` holds the dependencies and `metadata.requires-dev` the groups. If somebody edits pyproject.toml and does not re-lock, the two copies differ, and the lock no longer describes the project. `uv lock --check` reports exactly that ("The lockfile at `uv.lock` needs to be updated"), and `uv sync --locked` refuses to install from a stale lock. That is the command for CI. Your `lock_problems` does the first part of the same check by hand, so you see what the two files hold. uv's own check does more, such as markers and sources.

**The src layout.** `uv init --package` puts the code in `src/acme_maintenance/` rather than next to `pyproject.toml`. Python can then import the package only once it is installed, so the tests run against the installed code, the way a user gets it, and not against whatever file happens to sit in the current folder. The [Python Packaging User Guide compares the src and flat layouts](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/). `--package` also adds a build system, the part that turns the folder into an installable package, and an `acme-maintenance` command that runs `acme_maintenance.main()`.

**Dependencies and dev dependencies.** `uv add httpx` adds a dependency that the project needs to run, for everyone who installs it: [httpx](https://www.python-httpx.org/) is the library that Module 4 uses to call the hotel's other systems. `uv add --dev pytest ruff mypy` adds them to the `dev` [dependency group](https://docs.astral.sh/uv/concepts/projects/dependencies/): tools that developers need and production does not. Both are locked, so everyone tests with the same versions of the tools too.

**Package names have one standard form.** `Typing_Extensions`, `typing.extensions` and `typing-extensions` are the same package: lower case, with each run of `-`, `_` and `.` as one `-`. The [name normalisation rule](https://packaging.python.org/en/latest/specifications/name-normalization/) is why `normalise` exists in `main.py`.

**One trap: a project inside another project.** The course repository has a `pyproject.toml` at its root. Run `uv init` in a folder below it and uv makes the new project a member of a [workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/), a group of projects that share one lock file, and it edits the root `pyproject.toml` to say so. `--no-workspace` keeps the new project on its own. The course's repository tests check both behaviours.

## Check questions

```question
id: which-file-edits
prompt: Module 2 needs pydantic in the project. Which file do you change, and how?
options:
  - uv.lock, by adding the exact version of pydantic by hand
  - pyproject.toml, with `uv add pydantic`, which also updates uv.lock
  - 'Neither: you install it with pip'
answer: pyproject.toml, with `uv add pydantic`, which also updates uv.lock
explanation: >-
  People say what they need in pyproject.toml; uv chooses the exact versions and writes uv.lock. `uv add` does both
  in one go. A version installed with pip is in nobody else's project.
```

```question
id: stale-lock
prompt: A colleague adds "pydantic>=2.14" to pyproject.toml by hand and pushes without running uv. What does `uv lock --check` say, and why?
options:
  - Nothing, because uv.lock is still a valid file
  - That uv.lock needs to be updated, because its copy of what pyproject.toml asks for no longer matches
  - That pydantic is not installed
answer: That uv.lock needs to be updated, because its copy of what pyproject.toml asks for no longer matches
explanation: >-
  uv.lock keeps the requirements it was made from. When they differ from pyproject.toml, the lock is stale, and
  `uv lock --check` and `uv sync --locked` both fail. That is what stops a stale lock from reaching production.
```

```question
id: dev-group
prompt: Why do pytest, ruff and mypy go in the dev group, not in the project's dependencies?
options:
  - Because they are too large
  - Because developers and CI need them, and the service in production does not
  - Because uv cannot lock them otherwise
answer: Because developers and CI need them, and the service in production does not
explanation: >-
  Everything in the dependencies is installed wherever the project runs. Tools for checking the code belong to the
  people and machines that check it, and are still locked, so everyone uses the same versions.
```

```question
id: src-layout
prompt: In your own words, what does the src layout protect you from?
answer: >-
  With the code in src/, Python can import it only after it is installed, so the tests use the installed package, as a
  user would. With the code next to pyproject.toml, tests can import the folder directly and pass even when the
  installed package is broken or missing a file.
explanation: >-
  The Python Packaging User Guide's comparison of the src and flat layouts gives this reason. `uv init --package`
  chooses the src layout.
```

## Hands-on

`uv add` needs the internet once, to download the packages. If your computer has no Python 3.12, `--python 3.12` also makes uv download one, which is tens of megabytes. The tests never run it: they read the files that it writes, and run `uv lock --check --offline`, which answers from the lock file alone.

**1. Make the project.** Leave the terminal that runs `npm start` open. In a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                     # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/10   # this step's folder: 10 is step 1.1
uv init --package --no-workspace --name acme-maintenance --python 3.12 --vcs none
uv add httpx
uv add --dev pytest ruff mypy
```

`--vcs none` skips making a git repository, because the course folder is already one. Look at what uv made: `pyproject.toml`, `uv.lock`, `src/acme_maintenance/__init__.py`, `.python-version` (the Python version uv uses here) and a `.venv` folder (the project's own environment, which git ignores). Then:

```sh
uv run acme-maintenance          # runs the command that --package added
uv lock --check                  # "Resolved ... packages": the lock is current
```

If `uv run` warns that `VIRTUAL_ENV` "does not match the project environment path `.venv` and will be ignored", that is expected: the course's own environment is active, and uv uses this project's `.venv` instead, which is what you want here.

**2. Write the check.** Read `test_main.py`, then implement in `main.py`:

- `split_requirement(requirement)` splits `"pydantic>=2.14.4"` into `("pydantic", ">=2.14.4")`: the normalised name, and the specifier without spaces. Drop extras (`[standard]`) and anything after `;`.
- `lock_problems(pyproject, lock)` compares the two parsed files and returns one line per difference, in the order the docstring gives, or `[]` when they are in step.

Press **Run tests**, then run `uv run python main.py`: it says that the lock is in step.

**Experiment:** add `"pydantic>=2.14",` to the dependencies in `pyproject.toml` by hand, save, and run `python main.py` and `uv lock --check`. Both say the lock is stale. Run `uv lock` and both are happy again. Take pydantic out and run `uv lock` once more before you go on.

## Recap and next

The project now says what it needs, installs the same way everywhere, and can prove that its lock file is current. **Next:** step 1.2, where the project gets the rules that its code must follow, checked by ruff.
