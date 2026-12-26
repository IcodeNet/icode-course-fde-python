# Recap: what we learned

Module 4 answers "what happens when the other system is slow, busy or down?". Module 3 tests the call to the staff rota system with a fake; this module makes the same call ready for a real one, step by step, on the same client: limits on every wait, many calls at once without overloading anyone, retries that help rather than harm, and a call that changes data made safe to repeat. Every test runs offline, with `httpx.MockTransport` and fake clocks, so not one of them waits. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 4.1 · Timeouts: the four limits on every call

- **The problem.** One timeout of 5 seconds, from nowhere, and one message for every way of running out of time, so nobody knows whether the request may be sent again.
- **Our approach.** httpx's four limits set on purpose: connect 2 seconds, write 5, pool 1, and read 5, chosen as twice the 99th percentile of measured answers. `after_timeout` says which limit ran out and whether the request may be sent again: always after a connect or pool timeout, and after a read or write timeout only for an idempotent method.
- **In production?** Yes. Teams take the answer times from their monitoring rather than a list in the code, and look at the timeouts again when the other system changes. Each of the four limits is for one wait, so they also set a deadline for the retries, as step 4.4 does, and wrap the whole call in `asyncio.timeout(...)` when it needs a hard limit.

### 4.2 · A week at once: async calls and a cap on how many are in flight

- **The problem.** Seven calls one after another wait seven times over, and seven at once, multiplied by every screen, can overload the rota system.
- **Our approach.** `httpx.AsyncClient`, the seven days in an `asyncio.TaskGroup`, and an `asyncio.Semaphore(4)` around each call. A failed day is one `RotaError`, taken out of the TaskGroup's ExceptionGroup with `except*`, and the calls still waiting are cancelled.
- **In production?** Yes. A service keeps one `AsyncClient` for its whole life, rather than one per request, so the pool of connections is shared, and sets its cap from what the other team says it can take.

### 4.3 · A rate limit of our own, tested with a fake clock

- **The problem.** A cap on calls in flight does not limit calls per second, and a limit tested with a real clock is slow and changes on every run.
- **Our approach.** `RateLimit`: evenly spaced starts, 0.2 seconds apart at 5 a second, each claimed before any `await`, with the clock and the sleep passed in. Tests with a fake clock check every wait exactly, in a millisecond.
- **In production?** Yes, with two changes when a service runs as several copies: each copy's share of the limit is divided between them, or the limit lives in a shared store, such as a cache server that every copy asks. A ready-made library such as aiolimiter is common when the limit lives in one program and bursts are welcome.

### 4.4 · Retries with tenacity: back-off, jitter, Retry-After and a deadline

- **The problem.** Many failures pass in a moment, and careless retries make them worse: they retry requests that are wrong, pile onto a struggling system, and all come back at once.
- **Our approach.** tenacity's `AsyncRetrying`, retrying only timeouts, failures to connect and the statuses that mean "not now" (408 Request Timeout, 429 Too Many Requests, 502 Bad Gateway, 503 Service Unavailable and 504 Gateway Timeout), with full jitter up to a doubling cap, the rota system's own Retry-After when it sends one, every attempt through the rate limit, and at most four attempts, none begun after a 10-second deadline.
- **In production?** Yes. Teams also log each retry, so that a system that needs many shows up before it fails, and cap retries across the whole service with a retry budget. When a system keeps failing, a **circuit breaker** stops calling it for a while, so that callers get an answer at once instead of waiting through every retry; this course does not build one.

### 4.5 · Safe to repeat: a POST retried with an idempotency key

- **The problem.** A call-out whose answer is lost cannot be retried without risking a second engineer, and cannot be left without risking none.
- **Our approach.** One idempotency key, a random UUID made before the first attempt, sent in the `Idempotency-Key` header with every attempt; without a key, a POST is retried only when it never left. 409 Conflict means "still working", and 422 Unprocessable Content means a key reused for another call-out, which is never retried.
- **In production?** Yes, when the other system supports keys, which the two teams agree on. A service that accepts keys keeps them for a set time, such as a day, and Module 6 (planned) builds that side for the maintenance log's jobs.

## Check questions

```question
id: recap-which-defence
prompt: Which defence answers which question? How long do we wait? How many calls at once? How many calls a second? Should we try again?
options:
  - A timeout, a semaphore, a rate limit, a retry policy
  - A rate limit, a timeout, a semaphore, a retry policy
  - A retry policy, a rate limit, a timeout, a semaphore
answer: A timeout, a semaphore, a rate limit, a retry policy
explanation: >-
  Each defence answers one question, and a call to another system needs all four. A semaphore caps the calls in
  flight; a rate limit caps the calls that start each second.
```

```question
id: recap-retry-or-not
prompt: A POST with an idempotency key gets 503 Service Unavailable, and a GET gets 404 Not Found. Which is retried?
options:
  - Both
  - The POST, because 503 Service Unavailable means "not now" and the key makes it safe to repeat; 404 Not Found means the request is wrong
  - The GET, because GET is idempotent
answer: The POST, because 503 Service Unavailable means "not now" and the key makes it safe to repeat; 404 Not Found means the request is wrong
explanation: >-
  A retry needs two things: a failure that may pass, and a request that may be sent twice. The 404 Not Found fails the first,
  however safe a GET is to repeat.
```

```question
id: recap-fake-clock
prompt: In your own words, how do this module's tests check waits of seconds without waiting?
answer: >-
  The code takes its clock and its sleep as parameters, and the tests pass fakes: the fake sleep records each wait
  and moves the fake clock on by it. The tests then check the exact waits and the deadline in a millisecond, and get
  the same result on every run. MockTransport does the same for the network.
explanation: >-
  Passing in what the code depends on, rather than reaching for it inside, is what makes time and the network
  testable.
```

## Further reading

- [httpx: timeouts](https://www.python-httpx.org/advanced/timeouts/) and [resource limits](https://www.python-httpx.org/advanced/resource-limits/)
- [httpx: async support](https://www.python-httpx.org/async/)
- [Python: asyncio tasks and task groups](https://docs.python.org/3/library/asyncio-task.html#task-groups)
- [Python: asyncio synchronisation primitives](https://docs.python.org/3/library/asyncio-sync.html), with `Semaphore`
- [tenacity](https://tenacity.readthedocs.io/en/latest/)
- [RFC 9110, section 9.2.2: idempotent methods](https://www.rfc-editor.org/rfc/rfc9110#section-9.2.2), and [section 10.2.3: Retry-After](https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3)
- [RFC 6585, section 4: 429 Too Many Requests](https://www.rfc-editor.org/rfc/rfc6585#section-4)
- [IETF draft: the Idempotency-Key header](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/)

**Next:** Module 5 (planned) serves the maintenance code as a FastAPI service, with an API-key check, safe errors, logs and a health check.
