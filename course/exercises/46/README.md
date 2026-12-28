# Retries with tenacity: back-off, jitter, Retry-After and a deadline

## Concept

Steps 4.1 to 4.3 make every call to the rota system safe to send: four timeouts, a cap on calls in flight and a limit on calls per second. A call can still fail, and many failures last only a moment: a connection that drops, a rota system that is restarting, a 503 Service Unavailable while it is busy. Shown at once to the duty manager, each one is an error message for a problem that would have gone away a second later.

A **retry** sends the same request again after a failure. Done carelessly, it makes things worse. Retrying a request that is wrong, such as one with a refused key, fails again every time. Retrying at once, again and again, piles more calls onto a system that is already struggling, and if every client does it at the same moment, they all come back together. This step retries the way production teams do: only failures that mean "not now", after a growing and random wait, for as long as the other system asks when it says so, and with no new attempt once one deadline would be passed. [tenacity](https://tenacity.readthedocs.io/en/latest/), a Python library for retries, runs the attempts; the decisions are ours.

## Theory

**What to retry.** A failure is worth retrying when it says "not now", not "this request is wrong":

- **Retried:** timeouts and failures to connect, from step 4.1; **408** Request Timeout, **429** Too Many Requests, **502** Bad Gateway, **503** Service Unavailable and **504** Gateway Timeout. A gateway is a system in front of the rota system that passes requests on, so 502 and 504 mean it could not reach the rota system, or not in time.
- **Not retried:** **401** Unauthorized and **403** Forbidden (our key), **400** Bad Request and **404** Not Found, which mean that the request itself is wrong, and an answer that is not a rota. **500** Internal Server Error is not retried either: it usually means a bug in the rota system, which the same request meets again.

A retry is also safe only for a request that may be sent twice. This call is a GET, which is idempotent (step 4.1), so every attempt is safe. A POST needs more, and step 4.5 provides it. `engineers_on_shift`, one attempt, sets `safe_to_retry` on every `RotaError`, and the retry looks only at that.

**Back-off and jitter.** Wait before each retry, and wait longer each time: up to 0.5 seconds after the first failed attempt, 1 after the second, then 2, then 4, and never more than 4. Doubling like this is called **exponential back-off**, and it gives a struggling system room to recover. **Jitter** is randomness in the wait. With **full jitter**, each wait is a random time between 0 and that cap, `rng.uniform(0, cap)`: a thousand clients that failed at the same moment come back spread over the whole interval instead of together. `rng` is a `random.Random`, passed in as the clock is in step 4.3, so a test can choose the "random" numbers.

**Retry-After.** A 429 Too Many Requests or a 503 Service Unavailable may carry a `Retry-After` header that says how long to wait: a whole number of seconds, such as `120`, or a date, such as `Fri, 01 Jan 2027 00:00:30 GMT` ([RFC 9110, section 10.2.3](https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3)). When the rota system says it, wait for exactly that rather than for our own guess. `email.utils.parsedate_to_datetime` reads the date form, the same format that email dates use. A value that is neither is ignored, and the back-off applies. That includes a date the parser cannot read: it raises `TypeError` or `ValueError`, and on Python 3.12 `OverflowError` for a year too large for a date, so `retry_after_seconds` catches all three and gives `None`.

**One deadline for the retries.** Four attempts with a 5-second read timeout each, plus the waits, could keep the duty manager waiting for half a minute. So the retries have a **deadline**, 10 seconds from the start of the first attempt: no wait begins that would end after it, so no attempt begins after it. A Retry-After of 30 seconds therefore stops at once and shows the reason, rather than waiting half a minute to try. The deadline decides whether another attempt may begin; it does not stop an attempt that is running. One attempt is limited only by its four timeouts, so an attempt that begins at 9.9 seconds, or an answer that trickles in, can end after 10 seconds: one of this step's tests ends at 10.5. For a hard limit on the whole call, production code also wraps it in `async with asyncio.timeout(10):`, which cancels whatever is running when the time is up ([asyncio timeouts](https://docs.python.org/3/library/asyncio-task.html#timeouts)). The deadline is measured with the same injected `clock` as the rate limit, so the tests check it with a fake clock.

**Every attempt goes through the limit.** Each attempt waits for the rate limit from step 4.3 before it calls. Retries are extra calls, and a client whose retries skip its own limit sends most when the other system can take least.

**tenacity.** `AsyncRetrying` runs the attempts of an async call and takes each decision as a function:

```python
retrying = AsyncRetrying(retry=..., wait=..., stop=..., sleep=sleep, reraise=True)
async for attempt in retrying:
    with attempt:
        return await one_attempt()
```

- `retry=retry_if_exception(predicate)`: retry when the attempt raised an error for which `predicate(error)` is true.
- `wait=`: a function of the `RetryCallState`, tenacity's record of the call so far, that returns the seconds to wait. `state.attempt_number` is the attempt that has just failed, counting from 1, and `state.outcome.exception()` is its error.
- `stop=`: a function of the same state that returns `True` to stop. tenacity works out the next wait before it asks, so `state.upcoming_sleep` holds it, which is what a deadline needs. The course's repository tests check this order.
- `sleep=`: the function that waits; `asyncio.sleep` in production, a fake in the tests.
- `reraise=True`: after the last attempt, raise its own error, our `RotaError`, rather than tenacity's `RetryError`.

A retry loop by hand is about fifteen lines, and tenacity does the same with each decision named. [Course 2 of the track, Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models) uses it for calls to language models, which fail in the same ways.

**A retry budget.** In a large service, teams also cap retries across all calls, for example at one retry for every ten calls, so that a slow rota system does not get many times its normal traffic. This step's limit of four attempts and a deadline for the retries is the same idea for a single call.

## Check questions

```question
id: what-to-retry
prompt: Which of these failures should the rota call retry?
options:
  - 401 Unauthorized, because the key may work next time
  - 503 Service Unavailable, because it means the rota system is busy or restarting for now
  - 404 Not Found, because the page may appear
answer: 503 Service Unavailable, because it means the rota system is busy or restarting for now
explanation: >-
  503 Service Unavailable says "not now". 401 Unauthorized and 404 Not Found say that the request itself is wrong, so the same request fails again every time,
  and retrying only adds load.
```

```question
id: why-jitter
prompt: Why does each wait have a random part, instead of exactly 0.5, 1, 2 and 4 seconds?
options:
  - So that clients that failed at the same moment do not all retry at the same moment
  - Because tenacity needs a random number
  - So that the waits are shorter on average
answer: So that clients that failed at the same moment do not all retry at the same moment
explanation: >-
  When a system goes down, all its callers fail together. With fixed waits they come back together too, again and
  again. Full jitter spreads them over the interval.
```

```question
id: retry-after-deadline
prompt: The rota system answers 429 Too Many Requests with Retry-After 30, and the deadline is 10 seconds. What happens?
options:
  - The call waits 30 seconds, then tries again
  - The call stops at once and raises the error, because the wait would end after the deadline
  - The call ignores Retry-After and waits 0.5 seconds
answer: The call stops at once and raises the error, because the wait would end after the deadline
explanation: >-
  tenacity works out the wait, 30 seconds, before it asks the stop function. Elapsed time plus 30 is past 10 seconds,
  so it stops, and the duty manager sees the reason now rather than in half a minute.
```

```question
id: retries-and-limit
prompt: In your own words, why does every attempt, not only the first, wait for the rate limit?
answer: >-
  Retries are extra calls, and they come exactly when the rota system is struggling. If they skipped the limit, a
  busy moment would make us send more calls a second than we promised, and make the problem worse.
explanation: >-
  The limit is a promise about every call that we send. A retry is a call like any other.
```

## Hands-on

Read `test_main.py` first: its fake rota system gives scripted answers, one per attempt, and `Highest` makes every jitter the longest allowed, so each test knows the waits exactly. Then, in `main.py`:

1. Implement `retry_after_seconds(value, now)`: the digits 0 to 9 are seconds (`value.isascii() and value.isdigit()`: `isdigit()` alone also accepts digits such as `²` and `٣`, which are not seconds), a date is read with `parsedate_to_datetime`, a date in the past is 0.0, and anything else is `None`.
2. Implement `backoff(attempt, rng)`: full jitter up to the doubling cap.
3. Implement `engineers_with_retries(...)` with `AsyncRetrying`, as its docstring says. Write `wait` and `stop` as functions inside it, so that they can use `clock`, `rng` and the start time.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/46    # this step's folder: 46 is step 4.4
python main.py                               # busy, then asked to wait 1 second, then an answer
mypy main.py
```

**Experiment:** in `flaky_rota`, change the first answer to `httpx.Response(401)` and run `python main.py`: no retry, and the reason at once. Put it back.

## Recap and next

The rota call now survives the failures that pass: it retries only "not now", waits longer and at random each time, does what the rota system asks, goes through the rate limit on every attempt, and begins no attempt past the deadline, giving up with the real reason. **Next:** step 4.5 makes a call that changes data, a POST, safe to retry, with an idempotency key.
