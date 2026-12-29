# What coverage proves, and what it does not

## Concept

Steps 3.1 to 3.3 write tests, and each step checks them with bugs it plants. At work nobody plants bugs for you, so teams ask a simpler question: how much of the code do the tests run? **Coverage** is the answer, measured while the tests run: the share of the code's lines, and of the ways through each `if`, that ran at least once. Many teams set a floor, such as 90%, and their CI run fails below it.

Coverage is useful in one direction. A line that no test runs is a line that no test checks, and the report shows you exactly which lines those are. The other direction does not hold. A line that runs is not a line that is checked: a test that calls a function and asserts nothing covers every line it runs. This step measures a colleague's tests of `on_shift`, the function that says whether a shift is under way. They run every line and every branch of it, 100%, and they pass on four different wrong versions of it.

## Theory

**Measuring it.** [coverage.py](https://coverage.readthedocs.io/en/7.18.1/) records which lines run, and [pytest-cov](https://pytest-cov.readthedocs.io/en/latest/) runs it around pytest. `--cov=main` measures `main.py`, `--cov-branch` adds branches, and `--cov-report=term-missing` prints a table with the lines that never ran. For the colleague's tests:

```text
Name      Stmts   Miss Branch BrPart  Cover   Missing
-----------------------------------------------------
main.py      15      4      8      1    70%   34, 38-39, 43
-----------------------------------------------------
TOTAL        15      4      8      1    70%
```

- **Stmts** is the number of statements, the lines that do something, and **Miss** is how many never ran.
- **Branch** is the number of ways the code can go at a decision: an `if` has two, true and false. **BrPart** counts the decisions that went only one way, here the `if __name__ == "__main__":` at the end, which is false under pytest.
- **Cover** combines the two: 70% of statements and branches together. **Missing** lists the lines that never ran: 34 is `who_is_on`, and 38, 39 and 43 belong to `main`. None of them is in `on_shift`.

**Branch coverage.** Line coverage alone asks whether each line ran. An `if` with no `else` can run every line while it is always true, so the false side, where the code skips ahead, is never tried. Branch coverage asks whether each decision went both ways. The [coverage.py guide to branch coverage](https://coverage.readthedocs.io/en/latest/branch.html) explains how it is measured.

**What 100% does not tell you.**

- **Whether anything was checked.** Coverage records what ran, not what was asserted. Take the word `assert` out of every test, keeping the calls, and the coverage stays the same.
- **Whether the edges were tried.** `start <= at < end` runs whether `at` is in the middle of the shift or at its very end. A bug that moves an edge by one minute, such as `<=` where `<` belongs, runs the same lines.
- **Whether each part of a condition was decided.** Coverage counts lines and the jumps between them, not the parts of one line. `return at >= start or at < end` counts as covered when a test at 23:30 decides it with `at >= start` alone, and the `at < end` part, the hours after midnight, never runs.

The four bugs that the step plants are of these kinds: the end of a shift counted as inside it, the start counted as outside it, a night shift that stops at midnight, and a night shift that is under way all day. The course's repository tests check that the colleague's tests reach 100% of `on_shift`'s lines and branches with each of them in place.

**Use it to find gaps, not to prove quality.** Read the Missing column, ask what each line does, and write a test that checks it. A floor such as `--cov-fail-under=90` makes a CI run fail when the total coverage of the whole code falls below 90%. It does not catch every piece of untested code: a small untested addition to well-tested code can leave the total above 90%. To find out whether the tests check the code, plant bugs, as Module 3 does, or use a property, as step 3.3 does.

**The edges of a shift.** A boundary is where the behaviour changes, and a bug is most likely just next to one. For each kind of shift, test a minute before the start, the start, the middle, a minute before the end, and the end. The night shift has two more: midnight itself, and a time between midnight and its end. In `on_shift` the start belongs to the shift and the end does not, so at 14:00 the early engineer is off and the late one is on. A shift whose start equals its end, such as 08:00 to 08:00, lasts 24 hours: the duty manager on call.

## Check questions

```question
id: coverage-measures
prompt: What does a line coverage of 100% tell you?
options:
  - That every line ran during the tests at least once
  - That every line is correct
  - That every line was checked by an assert
answer: That every line ran during the tests at least once
explanation: >-
  Coverage is measured while the tests run: it records which lines ran. It knows nothing of what the tests
  asserted, so a test with no assert still counts.
```

```question
id: brpart
prompt: In the table, BrPart is 1. What does that mean?
options:
  - One test failed
  - One decision went only one way during the tests, so one of its two branches never ran
  - One line was left out of the count
answer: One decision went only one way during the tests, so one of its two branches never ran
explanation: >-
  A partial branch is an if that was always true, or always false. Here it is the if __name__ == "__main__": line,
  which is false whenever pytest imports main.py.
```

```question
id: boundary-bug
prompt: on_shift uses `start <= at <= end` where `start <= at < end` belongs. Why does coverage not show the bug?
options:
  - Because the wrong line runs exactly as often as the right one, so the same lines and branches are covered
  - Because coverage skips comparisons
  - Because the bug is in a comment
answer: Because the wrong line runs exactly as often as the right one, so the same lines and branches are covered
explanation: >-
  The bug changes the answer only when at equals end. Only a test that tries the end of a shift, and checks the
  answer, can see it.
```

```question
id: use-coverage
prompt: In your own words, how should a team use coverage?
answer: >-
  As a map of what the tests never run: read the lines in the Missing column and write tests that check them, and
  keep a floor in CI so untested code shows up. Not as proof that the code is right, because covered code can still
  be wrong at its edges or never be checked by an assert.
explanation: >-
  A low number is a reliable warning. A high number is only the absence of that warning.
```

## Hands-on

Read `test_main.py` first: the specification of `on_shift`, the coverage checks and the four bugs. Then:

1. In `main.py`, implement `on_shift(start, end, at)` as its docstring says, with three cases: a start equal to the end, a start before the end, and a shift across midnight.
2. Press **Run tests**. The colleague's tests in `test_shifts.py` pass, and so do the two coverage checks. The four bug checks fail: 100% coverage, four bugs missed.
3. Make the tests in `test_shifts.py` catch every bug: one parametrised test with the edges of a day shift, a night shift and a 24-hour shift, each with the answer it must give. Keep every line and branch of `on_shift` covered.

Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/36    # this step's folder: 36 is step 3.4
python -m pytest test_shifts.py --cov=main --cov-branch --cov-report=term-missing
python main.py
```

The first command prints the table above for your tests. Coverage writes its data to a file named `.coverage` in the folder; git leaves it out. **Experiment:** add `--cov-fail-under=100` to the command and run it: the tests pass and the run still fails, because the total for `main.py` is under 100%, with `who_is_on` and `main` never run. Then try `--cov-fail-under=60`: it passes. A floor is a number that a team chooses for a whole project; it cannot say which lines matter, which is why the step measures `on_shift` on its own.

## Recap and next

Coverage shows which lines and branches the tests never run, and your tests now run all of `on_shift` and check it at every edge, which is what coverage alone cannot see. **Next:** the Module 3 recap.
