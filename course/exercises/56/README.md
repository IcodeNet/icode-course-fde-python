# Testing the service in memory with httpx.ASGITransport

## Concept

Steps 5.1 to 5.3 each come with tests that call the service, and every one of them runs in a fraction of a second, with no server started and no port opened. You have run them; you have not written them. A service that a customer's team takes over needs tests that they can read, change and trust, and each change to the service, a new endpoint or a new check, needs a test that fails when it breaks.

This step shows how those tests work, then hands the pen to you. You add the duty manager's queue, `GET /jobs`, and write the tests for the whole service in `test_service.py`: the key, the reports, the safe errors, the body limit, the rota system and the queue. As in step 3.1, the step then plants seven bugs in copies of the service, and your tests must catch every one.

## Theory

**ASGI: how a Python web app talks to a server.** FastAPI apps follow **ASGI** (Asynchronous Server Gateway Interface), a standard shape for a web app in Python: the app is an async function that takes a description of the request and two functions, one to receive the body and one to send the answer ([the ASGI specification](https://asgi.readthedocs.io/en/latest/)). A server such as uvicorn reads HTTP from the network and calls that function. Anything else that calls it the same way can stand in for the server.

**httpx.ASGITransport calls the app directly.** Step 3.2 replaces the network under an httpx client with `httpx.MockTransport`, so the client talks to a fake. `httpx.ASGITransport(app=app)` replaces it with the app itself: the client's request becomes a call to the ASGI function, and the app's answer becomes the response ([httpx: ASGI transport](https://www.python-httpx.org/advanced/transports/#asgi-transport)).

```python
transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
async with httpx.AsyncClient(transport=transport, base_url="http://maintenance.test") as client:
    response = await client.post("/reports", json=report)
```

The request goes through everything a real one does: the body limit, the key check, validation, the endpoint, the error handlers. Only the network and the server are left out, so a test takes about a millisecond. The `base_url` is any address: nothing is sent to it.

**Two things the transport does not do.**

- **It does not run the lifespan.** The start-up code of step 5.2, which reads the settings and opens the rota client, never runs, so `request.app.state` has no settings and no rota service. The tests give both with `app.dependency_overrides`, which is what overrides are for: test settings with a known key, and a `RotaService` whose client talks to a fake rota system through `httpx.MockTransport`. When a test needs the lifespan itself, as step 5.5's do, it runs it with `async with app.router.lifespan_context(app):`. A repository test checks both facts with the installed libraries.
- **By default, it raises the app's errors in the test.** With `raise_app_exceptions=True`, the default, an error that reaches the server, such as the store failing, comes out of `client.request(...)` in the test, even when a handler has answered 500. `raise_app_exceptions=False` gives back the answer that a caller would see, which is what a test of the service checks.

**One new service for each test.** The `app` fixture calls `create_app()` every time, so each test has its own empty store and its own overrides, and the order of the tests never matters. The fake rota system is a fixture too, so a test can tell it what to answer and look at what it was asked.

**Async calls from a plain test.** Module 4's tests run async code from ordinary test functions with `asyncio.run(...)`, and so does `send`: each call starts an event loop, makes one request and closes it. A pytest plugin such as `pytest-asyncio` lets a test itself be `async def`; this course has no need of one.

**FastAPI's TestClient.** FastAPI's documentation tests with `fastapi.testclient.TestClient`, which wraps the same idea in a client you call without `await`, and runs the lifespan when used in a `with` block ([FastAPI: testing](https://fastapi.tiangolo.com/tutorial/testing/)). It suits a test of a synchronous app. This service and its rota client are async, so its tests call it the way its callers do, with an `httpx.AsyncClient`.

**What these tests do not cover.** They never start uvicorn, open a port or send bytes over a network, so a wrong `uvicorn` command, a proxy in front of the service or a firewall is outside them. Teams add a few **smoke tests** for that: after each deployment, a script calls the running service, such as its health check from step 5.5, and stops the release if it fails.

## Check questions

```question
id: asgi-transport-what
prompt: What does httpx.ASGITransport(app=app) replace?
options:
  - The app, with a fake one
  - The network and the server, so the client's requests call the app directly, in memory
  - Pydantic's validation
answer: The network and the server, so the client's requests call the app directly, in memory
explanation: >-
  The app runs in full: the limit, the key, validation, the endpoint and the handlers. Only the way the request gets
  to it changes.
```

```question
id: lifespan-not-run
prompt: A test calls the service through httpx.ASGITransport and gets an error that app.state has no attribute 'rota'. Why?
options:
  - The rota system is down
  - ASGITransport does not run the lifespan, so nothing opened the rota client; the test should give it with app.dependency_overrides
  - The key is wrong
answer: ASGITransport does not run the lifespan, so nothing opened the rota client; the test should give it with app.dependency_overrides
explanation: >-
  The lifespan is the server's job. In memory, the test provides what start-up would have provided, usually a fake.
```

```question
id: raise-app-exceptions
prompt: Why does send use raise_app_exceptions=False?
options:
  - To make the tests faster
  - So that an error in the service comes back as the 500 Internal Server Error answer a caller sees, rather than being raised in the test
  - To hide bugs from the tests
answer: So that an error in the service comes back as the 500 Internal Server Error answer a caller sees, rather than being raised in the test
explanation: >-
  Starlette raises an unexpected error again after its handler answers, so the server can log it. In memory, that
  would reach the test. The test of a service checks the answer instead.
```

```question
id: what-in-memory-misses
prompt: In your own words, what can go wrong in production that these in-memory tests never see, and what checks it?
answer: >-
  Anything between the caller and the app: the uvicorn command, the port, a proxy, a firewall or the network. A smoke
  test after each deployment calls the running service, such as its health check, and stops the release when it fails.
explanation: >-
  Each kind of test proves only what it runs. In-memory tests prove the app; a smoke test proves the deployment.
```

## Hands-on

Read `test_main.py` first, then `test_service.py`. The fake rota system, `FakeRota`, is written for you.

1. In `main.py`, implement `queue`, the endpoint for `GET /jobs`: every job, ordered by `job_priority`, and jobs with the same place in the order they were reported.
2. In `test_service.py`, implement the `app` fixture and `send`, as their docstrings say. The `calls` helpers in steps 5.2 and 5.3 are good models.
3. Write the seven tests. Each comment says what to check.

Press **Run tests**. `test_main.py` runs your tests on your code, and then once for each planted bug; a bug your tests miss is named, with what it does. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/56    # this step's folder: 56 is step 5.4
python main.py                               # three reports, then the queue
python -m pytest -q test_service.py          # only your own tests
```

**Experiment:** in your `send`, use `raise_app_exceptions=True` and plant the bug "rota-failure-is-500" by hand: change `except RotaError` to `except LookupError` in `main.py`. What does your rota test show now? Put both back.

## Recap and next

You can now test the whole service the way its callers use it, in milliseconds, with the settings and the rota system replaced by fakes, and your tests catch seven kinds of mistake. When the service runs for real, though, nobody can see what it is doing, or whether it is up. **Next:** step 5.5 adds structured logs with a request id, and a health check.
