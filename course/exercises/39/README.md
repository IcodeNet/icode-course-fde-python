# Recap: what we learned

Module 3 answers "how do we know the code works?". Module 2 checks the data that arrives; this module checks our own code, with tests that we write, and checks the tests too: every step plants bugs in copies of the code, and the tests must catch them. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 3.1 · Your own tests: fixtures and parametrised cases

- **The problem.** The steps so far bring their own tests. At work you write them, and a test that checks nothing passes on good and bad code alike.
- **Our approach.** A fixture, `good`, that gives each test a fresh good report; parametrised tables of cases for the queue order, for urgencies in capitals and for bad reports; and checks of the whole answer, not only its status. Six planted bugs, each of which a test must catch.
- **In production?** Yes. Teams keep shared fixtures in a `conftest.py` file, which pytest reads for every test file in its folder, and tools such as mutmut plant hundreds of bugs automatically, which is called mutation testing. A team runs those now and then, because they are slow, rather than on every change.

### 3.2 · A fake rota system with httpx.MockTransport

- **The problem.** The code calls another team's system over the network. A test of it would be slow, would need that system, and could never make it fail on demand.
- **Our approach.** The service's own client, `rota_client`, with an `httpx.MockTransport` as its transport. Each fake answers, raises `httpx.ReadTimeout`, returns 503 Service Unavailable or sends a web page, and records what it was sent, so the tests check the key, the day and the timeout as well. Every failure becomes one `RotaError`, never an empty list.
- **In production?** Yes, and with a second kind of test as well: a contract test, which checks the fake's answers against the real system's published description of its API, so the fake cannot drift from it. Module 4 adds timeouts, limits and retries to the same client, and the capstone, Module 6, calls it from its service.

### 3.3 · Property-based tests with Hypothesis

- **The problem.** Examples hold only the cases somebody thought of, and Module 2's rule, `min_length=3`, accepts three characters that no one can see.
- **Our approach.** Three properties with `@given`: invisible text is refused, text of letters and digits in any alphabet is accepted as sent, and no request body crashes the service. Hypothesis found `'\x7f\x7f\x7f'` and shrank it to that, and a validator that counts visible characters fixed the model.
- **In production?** Yes. Teams keep the `.hypothesis` folder of failing inputs between CI runs, so that a failure found once is tried again, and run more inputs per property in a nightly job than on each change.

### 3.4 · What coverage proves, and what it does not

- **The problem.** "How much of the code do the tests run?" is easy to measure, and easy to read as "the code is right".
- **Our approach.** pytest-cov with branch coverage, a colleague's tests that reach 100% of `on_shift` and miss four bugs, and tests at the edges of each shift that catch them.
- **In production?** Yes. Teams set a floor with `--cov-fail-under` in CI and read the Missing column in review. They treat a low number as a warning and a high one as no proof.

## Check questions

```question
id: recap-planted-bug
prompt: Your tests pass on the code, and also on a copy with a bug planted. What does that tell you?
options:
  - That the tests are good, because they pass
  - That no test checks the behaviour the bug changes, so a case is missing
  - That the bug is harmless
answer: That no test checks the behaviour the bug changes, so a case is missing
explanation: >-
  A useful test fails when the behaviour it checks breaks. A planted bug that every test survives points to the
  behaviour that no test checks.
```

```question
id: recap-which-tool
prompt: Which tool fits each job? A fake rota system, many generated inputs, a table of known cases.
options:
  - httpx.MockTransport, Hypothesis, pytest.mark.parametrize
  - Hypothesis, pytest.mark.parametrize, httpx.MockTransport
  - pytest-cov, httpx.MockTransport, Hypothesis
answer: httpx.MockTransport, Hypothesis, pytest.mark.parametrize
explanation: >-
  MockTransport answers in place of the network, Hypothesis generates the inputs for a property, and parametrize
  runs one test on each row of a table you write.
```

```question
id: recap-coverage
prompt: In your own words, why can a function be 100% covered and still wrong?
answer: >-
  Coverage records which lines and branches ran, not what the tests checked. A test can run a line without an
  assert, or only in the middle of a range, so a bug at an edge, such as the end of a shift, runs the same lines and
  passes.
explanation: >-
  Coverage finds code that no test runs. Checking the answers, at the edges, is what finds the bugs.
```

## Further reading

- [pytest: how to use fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html)
- [pytest: how to parametrise tests](https://docs.pytest.org/en/stable/how-to/parametrize.html)
- [httpx: transports](https://www.python-httpx.org/advanced/transports/), with `MockTransport`
- [Hypothesis: quick start](https://hypothesis.readthedocs.io/en/latest/quickstart.html)
- [Hypothesis: strategies reference](https://hypothesis.readthedocs.io/en/latest/reference/strategies.html)
- [coverage.py: branch coverage](https://coverage.readthedocs.io/en/latest/branch.html)
- [pytest-cov](https://pytest-cov.readthedocs.io/en/latest/)
- [LangChain and LangGraph, lesson 13: Testing and evaluation](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/13/README.md), which tests an agent with a fake model and evaluates the real one

**Next:** Module 4 talks to other systems for real, on the rota client from step 3.2: step 4.1 starts with the four timeouts on every call, then async calls, a rate limit, retries and idempotency keys.
