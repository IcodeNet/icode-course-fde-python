# A fake rota system with httpx.MockTransport

## Concept

Step 3.1 tests code that only computes: a report goes in, an answer comes out. The maintenance service also asks the hotel's staff rota system who is on shift, so that a job can go to an engineer who is at work. That call goes over the network to another team's system, and a test of it has three problems. The rota system may not exist on your computer, or in the CI run. A real call is slow, and it may give a different answer tomorrow. And the cases that matter most, a rota system that is down, slow or sends nonsense, are the ones you cannot make it do on demand.

A **fake** stands in for the other system inside the test. It answers like the real one, from data that the test chooses, and it can fail in exactly the way the test needs: time out, answer 503 (service unavailable), or send a web page where a rota should be. [httpx](https://www.python-httpx.org/), the library that makes the calls, has a fake built in: `httpx.MockTransport`. With it the code under test runs unchanged, and the test changes only where the requests go.

## Theory

**Status codes.** Every web answer starts with a three-digit status code. The ones this step meets are 200 OK (the answer you asked for), 401 Unauthorized (no key or a key the system does not know), 403 Forbidden (a known key that may not do this), 404 Not Found, 500 Internal Server Error, 502 Bad Gateway (a system in front could not reach the one behind it) and 503 Service Unavailable (down or too busy for now). The codes from 500 up mean the other system has a problem of its own.

**The address is HTTPS.** `rota_client` puts our key in the `Authorization` header of every request, so its address, `ROTA_URL`, starts with `https://`: over plain `http://` anyone on the network between us and the rota system could read the key. A test checks the scheme of every request the fake receives.

**A client and its transport.** An `httpx.Client` builds each request: its address, its headers, its timeout. Then its **transport** sends it and brings back the response. The default transport uses the network. `httpx.MockTransport(handler)` is a transport that calls `handler(request)`, a function you write, and returns the `httpx.Response` that the function returns. Nothing leaves your program. The [httpx guide to transports](https://www.python-httpx.org/advanced/transports/) describes it.

```python
def fake(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"day": "2026-12-26", "on_shift": [{"name": "Robin", "role": "engineer"}]})


client = rota_client(KEY, transport=httpx.MockTransport(fake))
```

**Test the client you ship.** `rota_client(key, transport=None)` makes the one client the service uses: the rota system's address, the key in an `Authorization` header, and a timeout. A test passes only `transport`, so everything else is the production set-up. A test that builds its own `httpx.Client` instead would test a client that nobody uses, and two of the planted bugs, a missing key and a missing timeout, are in `rota_client`.

**What the fake sees.** The handler receives the real request, so the test can check what was sent: `request.method`, `request.url.path`, `request.url.params["day"]` and `request.headers["Authorization"]`. Append each request to a list, which a fixture can provide, and check the list after the call. `request.extensions["timeout"]` holds the four limits the client set, in seconds, such as `{"connect": 2.0, "read": 5.0, "write": 5.0, "pool": 5.0}`. A client made with `timeout=None` sends `None` for all four: it would wait for ever. httpx gives a client a 5-second timeout when you set none, and this service sets its own, so the value is written in one place, `TIMEOUT`. Step 4.1 explains the four limits and what to do after one runs out.

**Faking a failure.** A handler can raise as well as answer. `raise httpx.ReadTimeout("...", request=request)` makes the call fail as a slow system would, at once: `MockTransport` never waits, so a fake that sleeps is not stopped by the timeout, and makes the test slow for nothing. `httpx.ConnectError` stands for a system that cannot be reached. Every httpx timeout is an `httpx.TimeoutException`, and every failure to send or receive is an `httpx.TransportError`, so the code catches those two families rather than each error by name. One more failure arrives with status 200 OK: a body that cannot be decoded. A `Content-Encoding: gzip` header says that the body is compressed, and when the bytes are not, httpx raises `httpx.DecodingError`, which is neither of the two families. The body is not a rota, so the code turns it into NOT_A_ROTA too.

**One error of our own.** `engineers_on_shift` turns every way the call can fail into a `RotaError` with one of five messages: timed out, unreachable, our key refused (401 Unauthorized or 403 Forbidden), a problem of the rota system's own (any other status that is not 200 OK), or an answer that is not the day's rota, including a body that cannot be decoded. The caller then handles one kind of error, and the duty manager's screen shows words that a person understands. `raise RotaError(TIMED_OUT) from None` leaves httpx's error out of the traceback, as `from None` does in step 2.3. The answer itself is checked with a Pydantic model, `Rota`, exactly as a report is in Module 2: an answer from another system is input too.

**An empty list is an answer.** "No engineer on shift" and "we could not ask" are different facts, and the service must not mix them up: a job assigned because the rota looked empty goes to nobody. Three of the planted bugs turn a failure into an empty list, or let httpx's own error escape. Your tests catch them by checking the error and its message, not only that something went wrong.

**Fakes elsewhere.** A fake model stands in for a language model in the same way: [LangChain and LangGraph, lesson 13](https://github.com/IcodeNet/langchain-langgraph-course/blob/main/course/exercises/13/README.md) tests an agent with one, and adds evaluation of the real model's answers.

## Check questions

```question
id: why-transport
prompt: Why do the tests pass a MockTransport to rota_client rather than build an httpx.Client of their own?
options:
  - Because MockTransport works only with rota_client
  - Because the test then runs the client that production uses, with its address, key and timeout, and replaces only where the requests go
  - Because an httpx.Client cannot take a transport
answer: Because the test then runs the client that production uses, with its address, key and timeout, and replaces only where the requests go
explanation: >-
  The transport is the one part that touches the network. Everything else, including the key and the timeout, is
  the real set-up, so a bug in it shows in the tests.
```

```question
id: fake-timeout
prompt: How does a fake make a call time out?
options:
  - It sleeps for longer than the client's timeout
  - It raises httpx.ReadTimeout, because MockTransport never waits and so never times out by itself
  - It returns status 408 Request Timeout
answer: It raises httpx.ReadTimeout, because MockTransport never waits and so never times out by itself
explanation: >-
  The timeout belongs to the network transport. MockTransport calls the handler and returns what it returns, so a
  sleeping handler only makes the test slow. Raising the error the real transport would raise is instant.
```

```question
id: empty-list
prompt: The rota system answers 503 Service Unavailable. Why must engineers_on_shift raise RotaError rather than return an empty list?
options:
  - Because an empty list would say that no engineer is on shift, which is a different fact from "we could not ask"
  - Because Python cannot return an empty list after a 503
  - Because httpx raises an error for every 503
answer: Because an empty list would say that no engineer is on shift, which is a different fact from "we could not ask"
explanation: >-
  The caller acts on the list. A failure that looks like an answer leads to a wrong decision, such as a job with no
  engineer, while a RotaError can be retried or shown to the duty manager.
```

```question
id: what-to-check
prompt: In your own words, what can a test check about a request, through the fake that received it?
answer: >-
  Everything the code sent: the method, the path, the query, such as the day, the headers, such as the key, and the
  timeout the client set, in request.extensions["timeout"]. The fake records each request, and the test checks the
  record after the call.
explanation: >-
  A fake is not only something that answers. It is also a witness of what the code asked for, which is how two of
  the planted bugs are caught.
```

## Hands-on

Read `test_main.py` first: the specification of `engineers_on_shift`, which uses fakes too, then the checks of your own tests and the six bugs. Then:

1. In `main.py`, implement `engineers_on_shift(client, day)` as its docstring says: the call, the two families of httpx errors, the status codes, and the `Rota` model, including a rota for another day.
2. In `test_rota.py`, write the five tests that the comments describe. Every client comes from `client_for(handler)`, which calls `rota_client`. Use the fixture `requests` to record what the fakes receive.

Press **Run tests**. A message such as `your tests pass with this bug planted: ...` names a bug that your tests miss. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/32    # this step's folder: 32 is step 3.2
python -m pytest test_rota.py -v
python main.py                               # asks main.py's own fake rota system: no network
```

**Experiment:** in `test_every_call_carries_the_key_and_a_timeout`, print `request.extensions["timeout"]` and run `python -m pytest test_rota.py -s` (`-s` shows what tests print). Then change the 5.0 in `TIMEOUT`, in `main.py`, and see the test that checks it fail. Put it back.

## Recap and next

Your tests call the rota system's real client with a fake behind it, check what each call sends, and make the system answer, fail, time out and send nonsense on demand, with no network. **Next:** step 3.3 lets the computer choose the inputs, and finds an edge case in the report model from Module 2.
