# Your own tests: fixtures and parametrised cases

## Concept

Since step 0.1 every step has come with its tests, in `test_main.py`, and they have told you when your code was right. Module 2 leaves the report code with those tests and no others. At work nobody hands you the tests: you write them, with the code, and a colleague trusts your change because your tests pass. This step is where you start writing your own.

A test is only worth having if it fails when the code is wrong. A test that calls the code and checks nothing passes on good code and bad code alike. So this step checks your tests the way a reviewer would: it plants a bug in a copy of the code, runs your tests on it, and expects at least one of them to fail. A copy of the code with one small bug planted on purpose is called a **mutant**, and a test that fails on it has **caught** (or killed) it. The step plants six, one at a time.

Two pytest features keep tests short and clear. A **fixture** prepares something that many tests need, such as a good report, so each test starts from the same place and says only what it changes. A **parametrised test** runs the same check on a table of cases, one row per case, so six queue cases or five bad reports are six or five lines, not six or five copies of a function.

## Theory

**A test is a function.** pytest finds files named `test_*.py`, and in them functions named `test_*`, and runs each one. A test passes when it ends without an error. `assert` checks a fact: when the fact is false, pytest stops the test and shows both sides of the comparison. `with pytest.raises(ValidationError):` passes only when the code inside raises that error. The [pytest guide to assertions](https://docs.pytest.org/en/stable/how-to/assert.html) has the details.

**A fixture.** A function decorated with `@pytest.fixture` is a fixture. A test asks for it by naming it as a parameter, `def test_job_priority(good):`, and pytest calls the fixture and passes in what it returns. By default it calls the fixture again for every test, so a test that changes its copy of the report never changes another test's. That is why the tests here write `{**good, "urgency": "low"}`: a new dictionary with one field changed, and `good` itself untouched. A fixture can also set something up and clean it away afterwards, with `yield`; this step does not need that. The [pytest guide to fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) explains both.

**Parametrised cases.** `@pytest.mark.parametrize(("urgency", "guest_in_room", "place"), [...])` above a test names its parameters, then lists the cases, one tuple per case. pytest runs the test once for each case and reports each as its own test, with the case's values in its name: `test_job_priority[urgent-True-1]` is the first case of `test_job_priority`. When the values make a poor name, `ids=[...]` gives each case a short one, such as `room-not-on-the-list`. When one case fails, the others still run, and the report says which case broke. The [pytest guide to parametrising](https://docs.pytest.org/en/stable/how-to/parametrize.html) has every option.

**What a good case checks.** The service answers a good report with status 201 Created and the job, and a bad report with 422 Unprocessable Content (the request is well formed, and its content breaks a rule) and a list of problems. A test that checks only `status == 422` passes on many wrong answers: a room refused with the wrong reason gets 422 too. Check the whole answer, `{"errors": [{"field": "room", "problem": "..."}]}`, and a case catches a wrong field, a wrong reason or an extra problem as well.

**How the step checks your tests.** `test_main.py` runs `test_report.py` in a pytest of its own, three ways:

- on your code as it is: every test must pass, because a test that fails on good code is wrong;
- on six copies of `main.py`, each with one bug planted: at least one test must fail on each, and the step names any bug that your tests miss;
- by reading it: it must have a fixture that a test uses, and a parametrised test, and it must not skip tests, mark them as expected to fail, or read files, the environment or the code's text. Each of those lets a test pass without checking what the code does.

The planted bugs are in the code that `main.py` gives you, so keep that code as it is. The bugs are small and realistic: a room list that is not checked, a room pattern that is too loose, an urgency that is not lower-cased, an unknown field that is dropped, and two mistakes in the queue order.

**The queue order.** `job_priority(report)` gives a job its place in the duty manager's queue, from 1 (do it first) to 6 (do it last). Each urgency has two places: urgent jobs are 1 and 2, normal jobs 3 and 4, low jobs 5 and 6. A guest in the room takes the first of the two, so it moves a job ahead of the jobs of the same urgency without a guest, and never ahead of a more urgent job.

## Check questions

```question
id: fixture-fresh
prompt: Two tests both ask for the fixture `good`, and the first changes its dictionary. What does the second test get?
options:
  - The dictionary as the first test left it
  - A fresh dictionary, because pytest calls the fixture again for each test by default
  - Nothing, because a fixture can be used by one test only
answer: A fresh dictionary, because pytest calls the fixture again for each test by default
explanation: >-
  The default scope of a fixture is one test (function scope). Each test gets its own result of calling the fixture,
  so no test can change what another one starts from.
```

```question
id: parametrise-report
prompt: One case of a parametrised test with six cases fails. What does pytest report?
options:
  - One failed test, named with that case's values or id, and five passed
  - One failed test for the whole table, because the cases run as one test
  - Nothing, because parametrised tests stop at the first failure
answer: One failed test, named with that case's values or id, and five passed
explanation: >-
  Each case is its own test, such as test_job_priority[urgent-True-1]. The other cases still run, so the report shows
  exactly which row of the table broke.
```

```question
id: status-only
prompt: Why does a good case for a bad report check the whole answer, not only the status 422?
options:
  - Because pytest cannot compare numbers
  - Because a wrong answer can have status 422 too, such as room 21 refused as not on the list instead of for its shape
  - Because the status is always 422
answer: Because a wrong answer can have status 422 too, such as room 21 refused as not on the list instead of for its shape
explanation: >-
  The status only says that something was wrong. The field and the problem say what, and they are what the person
  at the tablet reads. One of the planted bugs gives the right status for the wrong reason.
```

```question
id: why-mutants
prompt: In your own words, why does the step plant bugs in copies of the code and run your tests on them?
answer: >-
  Passing on good code proves only that a test does not fail without reason. A test is useful when it fails on bad
  code, so the step makes bad code on purpose, one small bug at a time, and checks that at least one test fails on
  each. A bug that no test catches shows a case the tests are missing.
explanation: >-
  This is mutation testing, done by hand for six bugs. Tools exist that make hundreds of mutants automatically, from
  every operator and constant in the code.
```

## Hands-on

Read `test_main.py` first: the specification of `job_priority`, then the checks of your own tests and the six bugs. Then:

1. In `main.py`, implement `job_priority(report)`. `PLACE` gives the first place of each urgency.
2. In `test_report.py`, make the fixture `good` return a report that passes every rule, as a dictionary.
3. Write the four tests that the comments describe. Make `test_job_priority` parametrised, with all six cases: each urgency, with and without a guest in the room. Make the capitals test and the bad report test parametrised too, and give the bad reports short `ids`.

Press **Run tests**. Your own tests run too, and appear in the results under `test_report.py`. A message such as `your tests pass with this bug planted: ...` names a bug that your tests miss: add the case that catches it. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/30    # this step's folder: 30 is step 3.1
python -m pytest test_report.py -v           # only your tests, one line each, with each case's name
python main.py
```

**Experiment:** delete the case for room 21 and press **Run tests**: the step names the loose room pattern as a bug your tests now miss. Put it back.

## Recap and next

Your tests prepare a good report once, with a fixture, run tables of cases with `parametrize`, check the whole answer, and catch every bug the step plants. **Next:** step 3.2 tests code that calls another system, the staff rota, with a fake in place of the network.
