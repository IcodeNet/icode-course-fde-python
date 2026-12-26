# Structured logs, a request id and health checks

## Concept

Step 5.4 proves the service in memory. Once it runs for real, nobody watches it. At three in the morning the duty manager says "the screen said the rota system could not be reached"; the team that runs the service needs to find that request among thousands, see what happened before and after it, and know whether the service was up at all. A line printed with `print("got report")` cannot be searched by room or status, and gives no way to tell which lines belong to the same request.

This step makes the service observable. Every log line is one JSON object, so a log search tool can filter it by any field. Every request gets a **request id**, written on every line it causes and sent back in the answer, so the duty manager's screen can show it and the team can find every line for that one request. And two **health checks** let whatever runs the service, such as a container platform, ask whether it is alive and whether it is ready for requests.

## Theory

**Structured logs.** A structured log line is data, not a sentence:

```json
{"method": "POST", "path": "/reports", "status": 201, "duration_ms": 2.4, "event": "request", "request_id": "5d5692d6...", "level": "info", "timestamp": "2026-12-28T03:12:42.376769Z"}
```

A tool can then answer "every 503 Service Unavailable last night" or "requests that took over a second". [structlog](https://www.structlog.org/en/stable/) writes such lines: `log.info("job_reported", job=job.id, room=job.room)` gives the event's name and its values as keywords. `configure_logging` sets up a chain of **processors**, each of which adds to the line or changes it: the values bound to this request, the level, the time in UTC (ISO 8601, ending in `Z` for UTC), and last, the JSON. A test passes a `StringIO` (text kept in memory) as the stream and reads the lines back, so the tests check the logs as exactly as the answers.

**Context variables carry the request id.** `structlog.contextvars.bind_contextvars(request_id=...)` stores a value in a **context variable**, Python's way of keeping a value for the code that runs as part of one task, such as one request, without passing it to every function ([contextvars](https://docs.python.org/3/library/contextvars.html), [structlog: context variables](https://www.structlog.org/en/stable/contextvars.html)). The first processor, `merge_contextvars`, adds it to every line. So the endpoint's `job_reported` line carries the same id as the middleware's `request` line, though the endpoint never sees the id. Clearing first matters wherever one task runs several requests: uvicorn starts a new task for each request, but `httpx.ASGITransport` runs the app in the test's own task, and without `clear_contextvars()` each request there would start with the last one's values. Clearing costs nothing and keeps the middleware right wherever it runs.

**Middleware sees every request.** A **middleware** is code that runs around every request: before it, and after the answer is ready. `log_requests` binds the id, starts a clock, calls `call_next(request)` to run the rest of the service, and logs one `request` line with the method, the path, the status and the time taken. `time.perf_counter` is a clock for measuring intervals, which never goes back when the computer's clock is set. An unexpected error comes out of `call_next` itself, because the 500 handler of step 5.3 runs outside the middleware, so `log_requests` logs status 500 and raises the error again for the server to log in full. For the same reason, the 500 handler adds `X-Request-ID` to its answer itself. The body limit of step 5.3 is set on the routers, which run inside the middleware, so a 413 Content Too Large is logged as 413 and carries its id like any other answer.

**The caller's id, when it is safe.** When the tablet app sends `X-Request-ID: tablet-7f3a9c21`, the service keeps that id, so one id follows the report through the app, the service and its logs. A caller's id is input, though: a line break in it could forge a log line, and a megabyte of it would fill the logs. So it is kept only when it is plain, 8 to 64 letters, digits or `-`, and otherwise the service makes its own with `uuid.uuid4().hex`, 32 hexadecimal digits. Production services also send the id on to the systems they call, such as the rota system, so its logs carry it too; this course does not.

**What never goes in a log.** Logs are copied to more places, and kept longer, than any answer. The rule of step 2.2 holds here twice over: no issue text, which could name a guest; no keys; and no query string, which could carry anything. The `request` line logs the template of the route that matched, such as `/jobs/{job_id}`, rather than the path that was sent: a caller can put anything in a path, such as `/jobs/` followed by a guest's name, and the template also lets a search count every request to one endpoint together. A request that matched no route logs `unmatched`. `job_reported` logs the job's id, room and urgency only, and the `unexpected_error` line logs the error's type, such as `RuntimeError`, not its message.

These rules cover the service's own lines, not the server's. When an unexpected error reaches uvicorn, uvicorn logs its full traceback, message included, through Python's `logging` module, outside structlog. That is what the team needs to fix the bug, and it is also why a log store is a place for private data to end up. Teams either send that error log only to a store with tight access, or configure the server's error logger to drop the message; this course does neither, so treat uvicorn's error lines as sensitive.

**Liveness and readiness.** A platform that runs the service asks two questions every few seconds ([Kubernetes: liveness, readiness and startup probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/)):

- **`GET /health`, liveness: is the process alive?** Always **200 OK** while it answers at all. When it stops answering, the platform restarts it. It checks nothing else on purpose: if a slow rota system made it fail, the platform would restart a healthy service over and over.
- **`GET /ready`, readiness: may requests be sent here?** **200 OK** while `app.state.ready` is true, and **503 Service Unavailable** otherwise. A platform sends traffic only to copies of the service that are ready.

Both are outside the router of step 5.2, so they need no key: the platform has none.

**Start-up and shutdown, and what `/ready` can show.** The lifespan of step 5.2 sets `app.state.ready` once the settings are read and the rota client is open, and clears it at shutdown. Be clear about what that means under uvicorn. uvicorn runs the lifespan's start-up before it opens the port, so no request over the network can arrive while start-up runs. When it is told to stop (Ctrl+C, or the signal a platform sends), it stops taking new requests, or keeps serving for `--timeout-lame-duck` seconds without telling the app, lets the requests in flight finish, for at most `--timeout-graceful-shutdown` seconds when that is set, and only then runs the lifespan's shutdown, which clears `ready` and closes the rota client ([uvicorn: settings](https://uvicorn.dev/settings/)). So over the network this service's `/ready` answers 200 OK whenever it answers at all, just as `/health` does: the platform learns of a shutdown from the stop signal it sent, not from `/ready`. The 503 shows in memory, where `python main.py` and the tests never run the lifespan, and inside the app while start-up runs; one test runs the lifespan with `app.router.lifespan_context(app)` to check both. Readiness earns its keep when it can turn false while the service runs, such as when a database the service cannot work without goes down; step 6.3 has one, on the capstone's database.

## Check questions

```question
id: why-json-logs
prompt: Why does the service write each log line as one JSON object?
options:
  - JSON lines are shorter than sentences
  - A log search tool can filter them by any field, such as status, path or request_id
  - Python cannot print sentences to a log
answer: A log search tool can filter them by any field, such as status, path or request_id
explanation: >-
  A sentence has to be matched by its words, which change. A field has a name and a value, so "every 503 last night"
  or "every line of request tablet-7f3a9c21" is a query.
```

```question
id: liveness-not-rota
prompt: Should GET /health fail when the rota system cannot be reached?
options:
  - Yes, the service cannot answer GET /on-shift without it
  - No; liveness says only whether the process is alive, and failing it would make the platform restart a healthy service
  - Yes, but only after three failures
answer: No; liveness says only whether the process is alive, and failing it would make the platform restart a healthy service
explanation: >-
  Restarting the service does not fix the rota system. The service already answers that case with 503 Service
  Unavailable and the reason, and reports and the queue keep working.
```

```question
id: request-id-from-caller
prompt: A caller sends X-Request-ID with a line break in it. What does the service do?
options:
  - Keeps it, so the caller can find its request
  - Makes its own id instead, because a line break could forge a log line
  - Refuses the request with 400 Bad Request
answer: Makes its own id instead, because a line break could forge a log line
explanation: >-
  A caller's id is useful only when it is safe. The service keeps a plain one and replaces anything else, and the
  request still goes ahead.
```

```question
id: contextvars-why
prompt: In your own words, how does the endpoint's job_reported line get the request id, when report_a_problem never receives it?
answer: >-
  The middleware binds the id in a context variable, which belongs to the code running for this request. Every log
  line goes through merge_contextvars, which adds the values bound there, so any line written while the request runs
  carries the id, wherever it is written.
explanation: >-
  Passing the id to every function would change every signature. A context variable carries it for one request only,
  and clearing it first keeps one request's values out of the next.
```

## Hands-on

Read `test_main.py` first: its `lines` fixture reads the log lines back. Then, in `main.py`:

1. Implement `request_id_for`, as its docstring says.
2. Implement `log_requests`, the middleware. `create_app` already registers it.
3. Implement `health` and `ready`.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/58    # this step's folder: 58 is step 5.5
python main.py                               # four requests, and the JSON line of each
mypy main.py
ACME_SERVICE_API_KEY=local-key-0123456789 ACME_ROTA_API_KEY=demo uvicorn main:create_app --factory --no-access-log
```

On Windows, set the two keys first, as in step 5.2. `--no-access-log` turns off uvicorn's own line for each request, since `log_requests` writes a better one. While it runs, in a third terminal, `curl -i http://127.0.0.1:8000/ready -H "X-Request-ID: tablet-7f3a9c21"` (`curl.exe` on Windows) shows the answer and its `X-Request-ID`. Stop uvicorn with Ctrl+C, and watch for `service_stopping`.

**Experiment:** take `structlog.contextvars.clear_contextvars()` out of `log_requests` and run the tests. One test fails: read it to see what a request would inherit from the one before.

## Recap and next

The service now tells its team what it does: one searchable line per request, every line of a request tied by one id that the caller also sees, nothing private in any of them, and two health checks for whatever runs it. **Next:** the Module 5 recap.
