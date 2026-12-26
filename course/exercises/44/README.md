# A rate limit of our own, tested with a fake clock

## Concept

Step 4.2 caps how many calls to the rota system are in flight at once. It leaves open how many start each second: when the rota system answers quickly, four places used again and again can still be hundreds of calls a second, and the rota system's team asks for at most 5. A **rate limit** is a cap that we put on ourselves, on calls per second, so that we never overload the other system, however fast it answers and however many people open the week view.

A rate limit is about time, and a test of it has the problem that step 3.2 had with the network: a real clock makes the test slow, and the exact times change on every run. So the limit takes its clock and its way of waiting as parameters, and the tests pass **fakes** of both. A fake clock moves only when the code asks to wait, so a test of a whole minute of calls runs in a millisecond and gives the same times every time.

## Theory

**Evenly spaced starts.** The simplest rate limit gives each call its own start time, one **interval** after the one before: at 5 calls a second, the interval is 1 / 5 = 0.2 seconds. `RateLimit` keeps one number, `next_start`, the earliest time at which the next call may start. `wait()` does three things:

1. **Find the start.** The call starts at the later of now and `next_start`.
2. **Claim it.** Move `next_start` on by one interval.
3. **Wait for it.** Sleep until the start, if it is later than now.

A call that arrives after a quiet minute starts at once, and the minute is not saved up: the next call still waits its 0.2 seconds. Other designs allow a short **burst**, several calls at once after a quiet spell, and then slow down; the token bucket (a store of permits that refills at a steady rate) is the usual one. Evenly spaced calls keep the promise "at most 5 a second" in every second, which is the simplest to explain to another team.

**Claim before you wait.** In async code, other tasks run only at an `await`. Steps 1 and 2 have no `await` between them, so no other task can read `next_start` before it has moved on, and seven tasks that call `wait()` at the same moment claim seven different starts: 0, 0.2, 0.4 and so on up to 1.2 seconds. If `wait()` slept first and claimed afterwards, all seven would see the same `next_start` and start together. The order of these lines is the whole design, and no lock is needed.

**Which clock.** `time.monotonic()` is a clock that only goes forward. `time.time()`, the time of day, can jump back or forward when the computer corrects its clock or the clocks change, and a limit built on it could let a burst through or stop for an hour. The [time module](https://docs.python.org/3/library/time.html#time.monotonic) explains both. `asyncio.sleep(seconds)` waits without stopping the other tasks.

**A fake clock.** `RateLimit(5.0, clock=fake.clock, sleep=fake.sleep)` uses the test's own time. In `test_main.py`, `FakeTime.sleep` records each wait and moves the fake time on by it, as a real wait would; `FrozenTime` records the waits and never moves, as if every call arrived at the same moment. The production code is the same, with `time.monotonic` and `asyncio.sleep` as the defaults. Passing what a function depends on, rather than reaching for it inside, is called **dependency injection**.

**The limit and the cap together.** In `week_of_engineers`, each day's task first waits for the limit, and only then takes a place from the semaphore and calls. A task never holds one of the four places while it sleeps on the rate, so the places go to calls that are ready. The limit says when a call may start; the cap says how many may be in flight. Step 4.4 sends every retry through the same limit, so retries cannot overload the rota system either.

**Our limit and theirs.** Many systems also limit their callers and answer **429 Too Many Requests** when a caller goes too fast, often with a **Retry-After** header that says how long to wait ([RFC 6585, section 4](https://www.rfc-editor.org/rfc/rfc6585#section-4)). Our own limit keeps us from getting there; step 4.4 handles a 429 when it comes anyway. Libraries such as [aiolimiter](https://pypi.org/project/aiolimiter/) offer a ready-made async rate limit with bursts. It reads the event loop's own clock, which a test can fake only by replacing the event loop's clock, so this course passes its own clock in instead, and writes the small limit above.

## Check questions

```question
id: claim-first
prompt: Why does wait() move next_start on before it sleeps, and not after?
options:
  - Because sleeping first would take longer
  - Because other tasks run only at an await, so claiming the start before the await means two tasks never claim the same one
  - Because asyncio.sleep changes next_start
answer: Because other tasks run only at an await, so claiming the start before the await means two tasks never claim the same one
explanation: >-
  Between reading next_start and moving it on there is no await, so no other task can run in between. If the claim
  came after the sleep, every task waiting at the same moment would read the same start.
```

```question
id: quiet-minute
prompt: The limit is 5 calls a second, and no call has been made for a minute. Three calls arrive together. When do they start?
options:
  - All three at once, because the quiet minute saved up permits
  - At once, after 0.2 seconds and after 0.4 seconds
  - After 1 second each
answer: At once, after 0.2 seconds and after 0.4 seconds
explanation: >-
  The first call starts at once, because next_start is in the past. Each claim moves next_start on by 0.2 seconds, so
  the others wait their turn. Unused time is not saved up for a burst.
```

```question
id: monotonic
prompt: Why does the limit use time.monotonic() rather than time.time()?
options:
  - Because time.monotonic() is more precise
  - Because time.time() can jump back or forward when the computer's clock is corrected, and time.monotonic() only goes forward
  - Because time.time() does not work with async code
answer: Because time.time() can jump back or forward when the computer's clock is corrected, and time.monotonic() only goes forward
explanation: >-
  A limit measures gaps between calls, not the time of day. A clock that jumps could let a burst through or make a
  call wait for an hour.
```

```question
id: fake-clock
prompt: In your own words, why does RateLimit take clock and sleep as parameters?
answer: >-
  So that a test can pass a fake clock and a fake sleep that move time on without waiting. The test then checks the
  exact waits, 0.2 seconds and so on, in a millisecond, and gets the same result every run, while production uses the
  real clock and asyncio.sleep by default.
explanation: >-
  It is the same idea as the MockTransport in step 3.2: the code under test stays the same, and only what it depends
  on is replaced.
```

## Hands-on

Read `test_main.py` first, and its two fake clocks. Then, in `main.py`:

1. Implement `RateLimit.wait()`: find the start, claim it by moving `next_start` on by `self.interval`, then sleep with `await self.sleep(...)` only when the start is later than now.
2. Implement `week_of_engineers(client, first_day, limit, at_once)`: step 4.2's week view, where each task first awaits `limit.wait()`, then takes a place from the semaphore and calls.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/44    # this step's folder: 44 is step 4.3
python main.py                               # the real clock: the seven calls start 0.2 seconds apart
mypy main.py
```

**Experiment:** in `wait()`, move the line that claims the start below the sleep and run the tests: the test of calls that arrive together fails, because they all start at once. Put it back.

## Recap and next

The rota system now gets at most 5 calls a second from us, evenly spaced, and the tests prove it with a fake clock in a millisecond. **Next:** step 4.4 tries a failed call again, with tenacity: only the failures worth retrying, with growing waits, the rota system's own Retry-After, and one deadline for all the attempts.
