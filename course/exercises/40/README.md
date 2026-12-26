# Timeouts: the four limits on every call

## Concept

Step 3.2 tests the call to the staff rota system with a fake, and gives the client one timeout, `httpx.Timeout(5.0, connect=2.0)`, without saying where the numbers come from. It also turns every timeout into the same message, "did not answer in time". Module 4 makes that call ready for a real rota system, which is sometimes slow, sometimes busy and sometimes down. It starts with the timeouts, because every other defence in this module (retries, limits, a deadline) depends on knowing when to stop waiting.

A **timeout** is the longest the code waits for something before it gives up. httpx does not have one timeout per call but four, one for each thing that a call waits for. This step sets all four on purpose, chooses the read timeout from measured answers instead of guessing, and answers the question that comes straight after a timeout: may we send the same request again? The answer depends on which of the four limits ran out.

## Theory

**The four limits.** The [httpx guide to timeouts](https://www.python-httpx.org/advanced/timeouts/) names them:

| Limit | What it waits for | A timeout raises | Did the request reach the rota system? |
|---|---|---|---|
| connect | a connection to the rota system to open | `httpx.ConnectTimeout` | No |
| write | each piece of our request to be sent | `httpx.WriteTimeout` | Maybe part of it |
| read | each piece of the answer to arrive | `httpx.ReadTimeout` | Yes, and it may have done the work |
| pool | a free connection from the client's own pool | `httpx.PoolTimeout` | No: it never left this program |

All four are subclasses of `httpx.TimeoutException`, which is why step 3.2 can catch them together. `httpx.Timeout(connect=2.0, read=5.0, write=5.0, pool=1.0)` sets each one; `httpx.Timeout(5.0, connect=2.0)` sets 5 seconds for all four and then 2 for connect. A client with no timeout of its own waits 5 seconds for each, and `timeout=None` waits for ever. `request.extensions["timeout"]` shows the four values on every request, as in step 3.2.

**The pool.** A client keeps connections open and reuses them, which saves the time it takes to open a new one. Those open connections are its **pool**, and httpx allows at most 100 at once by default ([resource limits](https://www.python-httpx.org/advanced/resource-limits/)). When all of them are in use, the next call waits for one to come free, and the pool timeout limits that wait. Running out of it means that this program is making too many calls at once, not that the rota system is slow: step 4.2 sends many calls at once and caps them.

**Each limit is for one wait, not the whole call.** The read timeout restarts every time a piece of the answer arrives. A rota system that sends one byte every 4 seconds never trips a 5-second read timeout, and the call can take minutes. A limit across attempts, a **deadline**, is a separate thing: step 4.4 adds one that decides whether another attempt may begin. Even then, one attempt is limited only by its four timeouts; a hard limit on the whole call wraps it in `asyncio.timeout(...)`, from Python's [asyncio](https://docs.python.org/3/library/asyncio-task.html#timeouts).

**Choosing the four.**

- **Connect: short.** A healthy system on the hotel's network accepts a connection in a few milliseconds. 2 seconds leaves room for a busy moment and still fails fast when it is down.
- **Write: a few seconds.** A request for one day's rota is a few hundred bytes. 5 seconds is generous.
- **Pool: short.** Waiting for our own connection means that we are overloaded, and a longer wait only hides it. 1 second.
- **Read: from measurements.** How long the rota system takes to answer is a fact that you can measure, from its logs or from your own calls over a normal day. Take the **99th percentile**: the time that 99% of the answers took at most. Use the nearest-rank method: sort the times and take the one at position ceil(0.99 × n), counting from 1, where ceil rounds up to a whole number. Then double it for headroom, and round up to a half second, with at least 1 second. If the 99th percentile is 2.3 seconds, the read timeout is 5.0. The slowest 1% are left out on purpose: one answer that took 30 seconds on a bad day should not make every call wait 60. A timeout that is too short fails good calls; one that is too long keeps the duty manager waiting for an answer that is not coming.

**After a timeout: may we send it again?** Sending a request again is a **retry**, and step 4.4 builds them. Whether one is safe depends on two things:

- **Did the request arrive?** After a connect or pool timeout, it never left: sending it again is always safe. After a read timeout, the rota system had the whole request and may have done the work. After a write timeout, part of it may have arrived.
- **Is the method idempotent?** A method is **idempotent** when sending the same request twice has the same effect as sending it once. [RFC 9110, section 9.2.2](https://www.rfc-editor.org/rfc/rfc9110#section-9.2.2), the standard that defines HTTP, lists them: GET, HEAD, OPTIONS and TRACE, which only read, and PUT and DELETE, which set something to a given state. POST and PATCH are not: two POSTs that each create a job make two jobs. Step 4.5 shows how a POST can be made safe to repeat.

So after a read or write timeout, a GET may be sent again and a POST may not. `after_timeout(error, method)` returns both facts as an `AfterTimeout`: the reason to show, and whether the request may be sent again. `RotaError` keeps the second in `safe_to_retry`. The call to the rota system is a GET, so every timeout of it is safe to retry; the method matters for the calls that change data.

## Check questions

```question
id: four-limits
prompt: A call to the rota system fails with httpx.PoolTimeout. What does that tell you?
options:
  - The rota system is too slow to answer
  - Every connection in this client's pool was in use, so the request never left this program
  - The rota system refused the connection
answer: Every connection in this client's pool was in use, so the request never left this program
explanation: >-
  The pool timeout limits the wait for one of the client's own open connections. It runs out when this program makes
  too many calls at once, before anything is sent, so the fix is in our code, and sending the request again is safe.
```

```question
id: read-restarts
prompt: The read timeout is 5 seconds. Can a call still take a minute?
options:
  - No, httpx stops every call after 5 seconds
  - Yes, because the read timeout restarts each time a piece of the answer arrives, so a slow trickle never trips it
  - Only if the connect timeout is longer
answer: Yes, because the read timeout restarts each time a piece of the answer arrives, so a slow trickle never trips it
explanation: >-
  Each of httpx's four limits covers one wait. Step 4.4's deadline decides whether another attempt may begin, and a
  hard limit on the whole call wraps it in asyncio.timeout(...).
```

```question
id: post-after-read-timeout
prompt: A POST that creates a job fails with httpx.ReadTimeout. Why is it not safe to send it again as it is?
options:
  - Because the other system had the whole request and may have created the job, so a second POST may create a second one
  - Because httpx refuses to send a POST twice
  - Because a read timeout means the request was never sent
answer: Because the other system had the whole request and may have created the job, so a second POST may create a second one
explanation: >-
  A read timeout happens after the request has been sent. POST is not idempotent, so repeating it can repeat its
  effect. A GET only reads, so it is safe to repeat.
```

```question
id: why-percentile
prompt: In your own words, why does the read timeout come from the 99th percentile of measured answers rather than from the slowest one?
answer: >-
  The slowest answer may be one bad moment, and a timeout built on it would make every call wait far too long when
  the system is down. The 99th percentile covers almost every normal answer, and doubling it leaves headroom, so good
  calls rarely fail and bad ones fail in seconds.
explanation: >-
  A timeout trades two mistakes: too short fails good calls, too long keeps people waiting for an answer that is not
  coming. Measurements make the trade a decision rather than a guess.
```

## Hands-on

Read `test_main.py` first. Then, in `main.py`:

1. Implement `read_timeout_from(seconds)`: twice the nearest-rank 99th percentile, rounded up to the next half second (`math.ceil(x * 2) / 2`), at least 1.0, and `ValueError` when there are no times.
2. Implement `rota_timeout(read)`: an `httpx.Timeout` with `CONNECT`, `read`, `WRITE` and `POOL`. `rota_client` uses it with `READ`.
3. Implement `after_timeout(error, method)` as its docstring says. Check the most specific error first, with `isinstance`. `engineers_on_shift` already uses it.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/40    # this step's folder: 40 is step 4.1
python main.py                               # one day answers, the next times out
mypy main.py                                 # the step's settings, in pyproject.toml, are strict
```

**Experiment:** in `fake_rota`, raise `httpx.ConnectTimeout` instead of `httpx.ReadTimeout` and run `python main.py` again: the reason changes. Put it back.

## Recap and next

Every call to the rota system now has four limits, each chosen for a reason, and every timeout says which limit ran out and whether the request may be sent again. **Next:** step 4.2 asks for a whole week of rotas at once, with async, and caps how many calls are in flight.
