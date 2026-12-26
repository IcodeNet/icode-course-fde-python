# Lint and format with ruff

## Concept

Step 1.1 makes the code a project that installs the same way everywhere. It says nothing about the code itself: a project can install perfectly and still hold a bug that every reviewer reads past. This step adds the project's rules for its code, checked by a machine on every change.

A colleague has written the night handover list for the Acme Riverside Hotel: the open jobs, most urgent first, for the night engineer. It runs, and it looks fine. It has two real bugs:

- `add_job(job, jobs=[])` gives every call that leaves out `jobs` **the same list**. Python builds a default value once, when it defines the function, not on each call. So the second "new" list already holds the first night's jobs.
- `handover` wraps its work in `try: ... except: return jobs`. A misspelt urgency, such as `"urgnet"`, raises a `KeyError`, the bare `except` swallows it, and the engineer gets every job, done ones included, in the order they were added rather than by urgency. Nobody is told.

A linter finds both without running the code. **Lint** means an automatic check of the code for known mistakes and untidy patterns. [ruff](https://docs.astral.sh/ruff/) does it in this course, and it also formats code.

## Theory

**Rules come in families.** Each ruff rule has a code: a family prefix and a number. The ones this course turns on:

| Prefix | Family | An example it finds here |
|---|---|---|
| `E` | pycodestyle: Python's style guide, PEP 8 | `E722` bare `except`; `E712` `job.done == False` instead of `not job.done` |
| `F` | Pyflakes: names that are wrong or unused | `F401` an import that nothing uses |
| `B` | flake8-bugbear: likely bugs | `B006` a mutable default, such as `jobs=[]` |
| `I` | isort: the order of imports | `I001` imports out of order |
| `UP` | pyupgrade: older forms that newer Python replaces | `UP006` `List[Job]` where `list[Job]` works since Python 3.9 |

**What a linter sees depends on what you turn on.** The starter's `pyproject.toml` selects only `E` and `F`. With those, ruff reports the bare `except`, the `== False` and two unused imports, and **does not report the shared list**: `B006` belongs to bugbear, and bugbear is off. The rule set is a decision the team writes down once, in `[tool.ruff.lint]`, and every developer and CI run uses the same one. The [ruff configuration guide](https://docs.astral.sh/ruff/configuration/) lists the settings. `ruff rule B006` prints any rule's explanation in the terminal, offline.

**Fix the cause, do not silence the rule.** A rule can be switched off for one line with a comment, `# noqa: B006`. That is right only when the rule is wrong for that line, and then the comment names the rule and says why. Here every finding is a real problem, so the fix is in the code:

- the default becomes `jobs: list[Job] | None = None`, with a new list made inside the function;
- the bare `except` goes. `handover` checks each urgency and raises `ValueError("Unknown urgency 'urgnet' for room 214")`. If you catch the `KeyError` and raise a `ValueError` inside the `except`, ruff's `B904` asks you to write `raise ... from err`, so the original error stays attached;
- `job.done == False` becomes `not job.done`.

`ruff check --fix` makes the fixes that ruff knows are safe, such as removing an unused import or sorting imports. It leaves the ones that change behaviour to you.

**Formatting is not a matter of taste.** `ruff format` lays the code out one fixed way: quotes, spaces, line breaks. `ruff format --check` changes nothing and fails if a file would change. In CI it means that a review is about the logic, never about the layout. The [ruff formatter guide](https://docs.astral.sh/ruff/formatter/) explains its choices.

**Lint and tests catch different things.** The tests in this step catch both bugs by their behaviour. Ruff catches them by their shape, before any test is written, and also in code that has no tests yet. A project uses both.

## Check questions

```question
id: shared-default
prompt: Why does `add_job(job)` return the jobs from earlier calls in the starter?
options:
  - Because dataclasses remember their instances
  - Because the default `[]` is built once, when the function is defined, and every call without `jobs` shares that one list
  - Because `append` copies the list
answer: Because the default `[]` is built once, when the function is defined, and every call without `jobs` shares that one list
explanation: >-
  Default values are evaluated once. A mutable default, such as a list or a dictionary, therefore keeps what earlier
  calls put in it. ruff's B006 finds it; the fix is a default of None and a new list inside the function.
```

```question
id: rule-off
prompt: With `select = ["E", "F"]`, ruff passes over `jobs=[]` without a word. Why?
options:
  - Because the code is correct
  - Because the rule that finds it, B006, is in the bugbear family (B), which is not selected
  - Because ruff only checks style
answer: Because the rule that finds it, B006, is in the bugbear family (B), which is not selected
explanation: >-
  A linter reports only the rules that are turned on. Which rules a project uses is a decision written in
  `[tool.ruff.lint]`, so that everyone and CI check the same things.
```

```question
id: noqa
prompt: 'When is `# noqa: B006` the right answer?'
options:
  - Whenever the rule is annoying
  - Only when the rule is wrong for that one line, with the rule named and a reason given, and never to hide a real bug
  - 'Never, because noqa comments are not allowed in Python'
answer: Only when the rule is wrong for that one line, with the rule named and a reason given, and never to hide a real bug
explanation: >-
  A noqa comment turns a check off. Used on a real bug, it hides the bug from every future reader and from CI. This
  step's tests check that main.py has no noqa at all, because every finding here is a real problem.
```

```question
id: format-check
prompt: In your own words, why do teams run `ruff format --check` in CI rather than leave the layout to each developer?
answer: >-
  So that the code has one layout whoever wrote it. Reviews then show only changes to the logic, not changes of
  spaces and quotes, and nobody argues about style. The check fails if any file would change, so the rule holds.
explanation: >-
  `ruff format` writes the files; `ruff format --check` only reports. CI uses the check, and developers run the
  formatter, often on save.
```

## Hands-on

Read `test_main.py` first. Then, in a second terminal from the `course` folder:

```sh
source .venv/bin/activate                     # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/12   # this step's folder: 12 is step 1.2
ruff check .                                  # what the starter's rules find
```

1. In `pyproject.toml`, add the missing families, so that `select` is `["E", "F", "B", "I", "UP"]`. Run `ruff check .` again: `B006` and the `UP` and `I` findings appear.
2. Run `ruff check --fix .` and read what is left. Fix the shared list and the bare `except` by hand, as the Theory describes, and write `not job.done`.
3. Implement `handover_lines(jobs)`: one line per open job, most urgent first, such as `"urgent: room 214, leaking tap in the bathroom"`, or `["Nothing open."]` when there are none.
4. Run `ruff format .`, then **Run tests**. The last tests run `ruff check` and `ruff format --check` on your code.

Then run `python main.py`: three open jobs, urgent first, and the done one left out.

## Recap and next

The project now has rules for its code, and ruff finds two real bugs that a quick read misses: a shared default list and an `except` that hides errors. **Next:** step 1.3, where type hints say what each value is, and mypy finds what neither ruff nor the tests catch.
