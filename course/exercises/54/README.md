# Safe error replies and a limit on the request body

## Concept

Step 5.2 lets in only callers with the key. Their requests can still be wrong, and the service's answers to wrong requests break the rule of step 2.2. FastAPI's own **422 Unprocessable Content** answer repeats each bad value in an `input` field: a report whose issue names a guest sends the name straight back, into the tablet app's logs and any system in between. An error that the code did not expect, such as a database that is down, is answered by the server as plain text. And nothing stops a caller from sending a body of a gigabyte, which the service would try to read into memory.

This step makes every error answer one the service chose: a 422 that names each field and its problem in plain words and never the input, a **500 Internal Server Error** that says the service had a problem and nothing about where, and a **413 Content Too Large** for a body over 16 KiB (16,384 bytes) before it is read in full. Step 2.2 wrote the safe 422 for one function; here it covers the whole service.

## Theory

**Exception handlers.** When validation fails, FastAPI raises `RequestValidationError` and answers it with its own handler. An **exception handler** is a function that turns an error into a response, and `FastAPI(exception_handlers={...})` replaces the default for a type of error ([FastAPI: handling errors](https://fastapi.tiangolo.com/tutorial/handling-errors/)). `validation_failed` answers `RequestValidationError`, and `unexpected_failure` answers `Exception`, which is every error that no other handler takes.

**`hide_input_in_errors` is not enough here.** `Report` sets it, and FastAPI's 422 still repeats the input. The setting changes the text of a `ValidationError` when it is printed. FastAPI does not print the error: it sends `error.errors()`, the list of details, which holds the input. A repository test checks this with the installed FastAPI.

**FastAPI's locations.** Each detail's `loc` starts with where the value came from: `("body", "room")` for a field of the report, `("path", "day")` for a path parameter, `("body", 12)` for JSON that breaks at character 12. `safe_errors` leaves out that first part, so the caller sees `room` or `day`, as in step 2.2, and calls the whole body `report`. Two fields have a pattern now, `room` and `job_id`, so a pattern's words come from `PATTERNS`, by field. A body that is not a JSON object, such as a list, is `model_attributes_type`: "must be a JSON object". The rule for field names, the cap of 10 problems and `more_errors` are those of step 2.2.

**A safe 500.** An unexpected error's message can hold anything: a password in a connection string, a guest's name, a file path that tells an attacker how the service is built. `unexpected_failure` answers `{"detail": "the service had a problem of its own"}` and nothing more. The details are not lost: after the handler sends its answer, Starlette, the toolkit FastAPI is built on, raises the error again, so the server (uvicorn) logs it in full for the team that runs the service ([Starlette: exceptions](https://starlette.dev/exceptions/)). That is also why this step's tests use `httpx.ASGITransport(app=app, raise_app_exceptions=False)`: without it, the error reaches the test itself instead of the 500 answer. A repository test checks both.

**HTTPException answers are already safe.** The 401 Unauthorized, 404 Not Found and 503 Service Unavailable of steps 5.1 and 5.2 are `HTTPException`s, whose `detail` is words the service chose. FastAPI's default handler sends them as `{"detail": ...}`, which stays.

**A limit on the body.** A service that reads any body whole can be made to use all its memory by one caller. `app.include_router(router, max_body_size=MAX_BODY)` refuses a body over 16,384 bytes, for every endpoint on the router, with **413 Content Too Large** ([RFC 9110, section 15.5.14](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.14)). It checks two ways, as a repository test shows:

- **A body with a `Content-Length` header** (the size, sent before the body) over the limit is refused without reading it. Starlette answers it in plain text, `Content Too Large`.
- **A body sent in pieces with no length** (chunked) is counted as it arrives, and refused as soon as it passes the limit. This answer goes through FastAPI's handler, as `{"detail": "Content Too Large"}`.

Neither answer repeats the body, and no job is made. A report is a few hundred bytes, so 16 KiB leaves room for a long issue and refuses anything that is not a report. `FastAPI(max_body_size=...)` sets the same limit for the whole app instead. This service sets it on the router, because the app-wide limit sits outside any middleware: it can replace an answer after step 5.5's request log has seen it, so the log would say 200 OK when the caller got 413. A repository test shows both. Teams often set the same kind of limit in the proxy in front of the service as well, such as `client_max_body_size` in nginx; the service's own limit still holds when someone reaches it without the proxy.

## Check questions

```question
id: hide-input-not-enough
prompt: Report sets hide_input_in_errors=True. Why does FastAPI's own 422 answer still repeat the input?
options:
  - Because FastAPI ignores Pydantic models
  - Because the setting changes how the error prints, and FastAPI sends error.errors(), the details, which hold the input
  - Because the input is part of the HTTP standard for 422
answer: Because the setting changes how the error prints, and FastAPI sends error.errors(), the details, which hold the input
explanation: >-
  hide_input_in_errors hides the input from str(error), for logs. The list of details still has each input, and
  FastAPI's default handler sends that list. Our own handler builds the answer from the type and the rules only.
```

```question
id: safe-500
prompt: The store raises RuntimeError("database password hunter2"). What should the caller see?
options:
  - 500 Internal Server Error with the error's message, so they can report it
  - 500 Internal Server Error with the same few words for every unexpected error; the server logs the details
  - 200 OK, so the caller is not alarmed
answer: 500 Internal Server Error with the same few words for every unexpected error; the server logs the details
explanation: >-
  The caller cannot fix the service, and the message may hold secrets. The team that runs the service reads the
  full error in the server's log.
```

```question
id: body-limit-chunked
prompt: A caller sends 20 KiB in pieces, with no Content-Length header. What does max_body_size=16_384 do?
options:
  - Nothing, because the size is not known in advance
  - It counts the bytes as they arrive and answers 413 Content Too Large once they pass 16,384
  - It reads the whole body, then refuses it
answer: It counts the bytes as they arrive and answers 413 Content Too Large once they pass 16,384
explanation: >-
  A limit that only trusted Content-Length would be skipped by any caller who leaves it out. The limit counts what
  actually arrives, and stops reading as soon as it is passed.
```

```question
id: drop-location-source
prompt: In your own words, why does safe_errors leave out the first part of FastAPI's location, such as "body"?
answer: >-
  The first part says where the value came from, the body, the path, a query or a header, which the caller already
  knows. The rest is the field's name, such as room or day, which is what the caller needs to fix the request, and it
  keeps the answers the same as in step 2.2.
explanation: >-
  An error answer is for the caller to act on. Each word in it should help them fix the request.
```

## Hands-on

Read `test_main.py` first. Then, in `main.py`:

1. Implement `safe_errors(errors)`, as its docstring says. Step 2.2's `safe_errors` is a good start.
2. Implement `validation_failed`, the 422 answer with at most `MAX_ERRORS` problems.
3. Implement `unexpected_failure`, the 500 answer.

`create_app` already registers both handlers and sets `max_body_size` on the router. Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/54    # this step's folder: 54 is step 5.3
python main.py                               # four bad requests, and the answer to each
mypy main.py
```

**Experiment:** take `exception_handlers=...` out of `create_app` and run `python main.py` again. Compare FastAPI's own answers with yours: find the guest's name in them.

## Recap and next

Every error answer is now one the service chose: 422 names fields and problems and never the input, 500 says nothing about the inside of the service, and a body over 16 KiB is refused with 413 before it is read. The tests of this module call the service in memory, but none of them has been yours yet. **Next:** step 5.4 explains how that works, and you write the service's tests yourself, against planted bugs.
