# Recap: what we learned

Module 0 sets the goal of the course and shows the problem it solves: code that works on the input it was written for and breaks on the input people really send. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 0.1 · Start here: the goal, the terms and the path

- **The problem.** Engineers who come to AI from notebooks can make a model answer once, and their code breaks on the first bad input, slow service or second user. The words for the fixes (type hints, validation, fakes, rate limits, retries) are easy to mix up.
- **Our approach.** One table of terms with an example of each, and how they differ: type hints check our code before it runs, validation checks other people's data while it runs, tests check the behaviour we decided on; a rate limit stops us sending too much, a retry deals with a call that has already failed. A readiness check that compares tool versions as numbers.
- **In production?** Yes. Teams write the versions they need in one place and check them in set-up scripts and in CI (continuous integration: the checks that run on every change), with messages that say what to run next. Comparing versions as text is a classic bug: `"0.9.30"` sorts after `"0.14.0"`.

### 0.2 · A ten-line script meets real reports

- **The problem.** A ten-line script crashes on a report with no room number, makes a job for a room that does not exist without a word, and misreads capitals; one crash loses the whole night's reports.
- **Our approach.** Read each report on its own; be forgiving about form (capitals, spaces) and strict about meaning (the room list, the urgencies); return the jobs and, separately, the reports a person must check, each with a plain reason.
- **In production?** Yes, with a library rather than hand-written checks: Module 2 describes a report once as a Pydantic class, with field rules and clear errors. The rule stays the same: never guess, never stop the batch, always say why.

## Check questions

```question
id: recap-silent-failure
prompt: Which is worse in production, a script that crashes on a bad report or one that accepts it and produces a wrong job?
options:
  - The crash, because it stops the work
  - The wrong job, because nobody is told anything is wrong
  - They are equally bad
answer: The wrong job, because nobody is told anything is wrong
explanation: >-
  A crash is seen and fixed. A wrong job looks like a right one, so it travels on to the people who act on it. The
  safe reader turns both into a clear "set aside, with a reason".
```

```question
id: recap-versions
prompt: Why does the readiness check in step 0.1 compare versions as tuples of numbers?
options:
  - Tuples are faster than strings
  - As text, "0.9.30" sorts after "0.14.0", so an old tool would pass the check
  - Version strings cannot be compared in Python
answer: As text, "0.9.30" sorts after "0.14.0", so an old tool would pass the check
explanation: >-
  Text compares character by character, and "9" comes after "1". As numbers, (0, 9, 30) is less than (0, 14, 0),
  which is the order people mean.
```

```question
id: recap-which-check
prompt: In your own words, which check catches each of the first script's three failures?
answer: >-
  The missing room number and the missing urgency are caught by checking the shape of the report. Room 999 has the
  right shape, so only checking its value against the hotel's list of rooms catches it.
explanation: >-
  Shape checks and value checks are both validation. Module 2 does both with Pydantic: types and field rules for the
  shape, custom validators for checks that need outside knowledge, such as the room list.
```

## Further reading

- [Python: the `re` module](https://docs.python.org/3/library/re.html), for the room pattern in step 0.2
- [Python: dataclasses](https://docs.python.org/3/library/dataclasses.html), for `Job` and `NeedsCheck`
- [Python: comparing sequences](https://docs.python.org/3/tutorial/datastructures.html#comparing-sequences-and-other-types), why `(0, 9, 30) < (0, 14, 0)`

**Next:** Module 1 makes the code a real project: installed the same way everywhere with uv, linted with ruff and type-checked with mypy.
