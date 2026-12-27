# Recap: what we learned

Module 5 answers "how do other systems use our code, safely?". Modules 2 to 4 leave the maintenance code validated, tested and ready to call the staff rota system; this module serves it as an HTTP API with FastAPI, step by step, on the same service: endpoints from Module 2's models, dependencies and an API key, error answers that never leak, tests of the whole service in memory, and logs and health checks for the team that runs it. Every test runs offline, with `httpx.ASGITransport` and the fakes of Modules 3 and 4. This recap goes back over each step: the problem, our approach, and what a team does at work.

There is no hands-on in this step. `notes.md` is yours to fill in.

## What each step solved

### 5.1 · A FastAPI service: a report in, a job out

- **The problem.** The maintenance code is a set of Python functions, and the tablet app, the front desk and the duty manager's screen are other programs on other computers.
- **Our approach.** A FastAPI app from a factory, `create_app()`: `POST /reports` validates the body with Module 2's `Report` and answers **201 Created** with the job and a `Location` header; `GET /jobs/{job_id}` answers the job or **404 Not Found** with words that never repeat the id. FastAPI writes the OpenAPI description, with the field rules in it, and the `/docs` page from it.
- **In production?** Yes. Teams publish the OpenAPI description with each release and generate clients from it, and add a version to the path, such as `/v1/reports`, before the first outside caller depends on it. The jobs live in a database, which Module 6 adds.

### 5.2 · Dependencies: settings, the rota client and an API-key check

- **The problem.** Endpoints that build what they need cannot be tested with fakes, a new rota client for each request wastes connections, and anyone who can reach the service can use it.
- **Our approach.** Dependencies for the settings, the store and the rota service, opened once in the lifespan and replaced in tests with `app.dependency_overrides`. An API key in `X-API-Key`, compared as bytes with `secrets.compare_digest`, checked on every endpoint of the router, refused with **401 Unauthorized** and the same words for a missing or wrong key. A rota failure is **503 Service Unavailable** with its reason.
- **In production?** Yes, with keys kept in a secrets store rather than a file, one key per caller so that one can be withdrawn without the others, and keys changed on a schedule. Services that act for people, such as staff and the duty manager, usually add sign-in with OAuth 2.0 tokens, and check permissions with **403 Forbidden**.

### 5.3 · Safe error replies and a limit on the request body

- **The problem.** FastAPI's own 422 repeats the input, even with `hide_input_in_errors`, an unexpected error's message can hold secrets, and a caller can send a body of any size.
- **Our approach.** Exception handlers: **422 Unprocessable Content** with step 2.2's safe words for every field, **500 Internal Server Error** with the same few words for every unexpected error while the server logs it in full, and `max_body_size=16_384` on the router for **413 Content Too Large**, with or without a `Content-Length` header.
- **In production?** Yes, and the proxy in front of the service sets a body limit too. Some teams answer errors in the format of RFC 9457, "problem details", so every service of the company answers errors the same way. AI services also stream long answers piece by piece; course 2 of the track, [Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models), covers streaming, where a model produces the pieces.

### 5.4 · Testing the service in memory with httpx.ASGITransport

- **The problem.** Every change to a service needs tests that fail when it breaks, and starting a server for each test is slow and flaky.
- **Our approach.** `httpx.ASGITransport` calls the app in memory, through the body limit, the key, validation, the endpoints and the handlers; `dependency_overrides` gives test settings and a fake rota system, since the lifespan does not run there; `raise_app_exceptions=False` shows the 500 a caller sees. Your own tests catch seven planted bugs.
- **In production?** Yes, as the bulk of a service's tests, run on every change. A few smoke tests after each deployment call the running service, such as its health check, to cover what in-memory tests leave out: the server, the network and the proxy.

### 5.5 · Structured logs, a request id and health checks

- **The problem.** Nobody can find one request among thousands of lines, or tell whether the service is up.
- **Our approach.** structlog writes one JSON line per request from a middleware, with the method, path, status and time taken; a request id, the caller's when it is plain, is bound with context variables, written on every line and sent back in `X-Request-ID`; no line of the service's own holds an issue, a key, a query or the path that was sent: the route's template stands in for it. uvicorn's own traceback of an unexpected error still holds the error's message, so its error log is treated as sensitive. `GET /health` says the process is alive, and `GET /ready` says start-up is done, **503 Service Unavailable** otherwise; under uvicorn, start-up ends before the port opens and shutdown begins after it stops taking requests, so over the network `/ready` answers like `/health`, and the 503 shows in memory and in the tests.
- **In production?** Yes, with a readiness check that can turn false while the service runs, such as when its database goes down. The lines go to a log store where they are searched and kept for a set time, and the request id is sent on to every system the service calls. Teams also add **metrics**, numbers such as requests a second and the slowest 1% of answers, and **traces**, which follow one request across services, often with OpenTelemetry; [course 5 of the track, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals), covers monitoring.

## Check questions

```question
id: recap-which-status
prompt: Match each answer to its case. A report with room 999. A request with no key. A job id that does not exist. The rota system down. A 1 MB body.
options:
  - 422 Unprocessable Content, 401 Unauthorized, 404 Not Found, 503 Service Unavailable, 413 Content Too Large
  - 400 Bad Request, 403 Forbidden, 404 Not Found, 500 Internal Server Error, 413 Content Too Large
  - 422 Unprocessable Content, 403 Forbidden, 410 Gone, 502 Bad Gateway, 400 Bad Request
answer: 422 Unprocessable Content, 401 Unauthorized, 404 Not Found, 503 Service Unavailable, 413 Content Too Large
explanation: >-
  Each status tells the caller what to do next: fix the content, send a key, stop asking for that job, try again
  later, or send less.
```

```question
id: recap-override
prompt: Why can this module's tests replace the rota system without changing a line of the endpoints?
options:
  - Because the endpoints catch every error
  - Because each endpoint asks for the rota service through a dependency, and app.dependency_overrides swaps the dependency
  - Because ASGITransport skips the rota system
answer: Because each endpoint asks for the rota service through a dependency, and app.dependency_overrides swaps the dependency
explanation: >-
  The endpoint names what it needs; who provides it is decided outside. It is the same idea as passing a clock or a
  transport in, as Modules 3 and 4 do.
```

```question
id: recap-never-echo
prompt: In your own words, name three places in this module where the service avoids repeating what a caller sent, and why each matters.
answer: >-
  The 422 answer gives the field and the rule, never the value, so a guest's name in a report does not travel back
  into other systems' logs. The 404 answer does not repeat the job id. The logs leave out the issue, the key and the
  query string, and keep a caller's request id only when it is plain, so a line cannot be forged or filled with
  private data.
explanation: >-
  Input that comes back out, in an answer or a log, is how private data spreads and how logs are attacked. The rule
  from step 2.2 applies to every output of a service.
```

## Further reading

- [FastAPI: tutorial](https://fastapi.tiangolo.com/tutorial/), with [dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/), [handling errors](https://fastapi.tiangolo.com/tutorial/handling-errors/) and [testing](https://fastapi.tiangolo.com/tutorial/testing/)
- [FastAPI: lifespan events](https://fastapi.tiangolo.com/advanced/events/) and [testing dependencies with overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/)
- [The ASGI specification](https://asgi.readthedocs.io/en/latest/), and [httpx: transports](https://www.python-httpx.org/advanced/transports/)
- [Python: secrets.compare_digest](https://docs.python.org/3/library/secrets.html#secrets.compare_digest) and [contextvars](https://docs.python.org/3/library/contextvars.html)
- [structlog](https://www.structlog.org/en/stable/) and [uvicorn: settings](https://uvicorn.dev/settings/)
- [RFC 9110: HTTP semantics, section 15 on status codes](https://www.rfc-editor.org/rfc/rfc9110#section-15), and [RFC 9457: problem details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457)
- [OpenAPI specification](https://spec.openapis.org/oas/latest.html)
- [OWASP API Security Top 10](https://owasp.org/API-Security/)

**Next:** Module 6, the capstone, turns this service into the acme-hotels maintenance log: jobs in a database, set statuses, an idempotency key on every new job, permissions and an audit trail.
