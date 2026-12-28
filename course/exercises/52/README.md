# Dependencies: settings, the rota client and an API-key check

## Concept

Step 5.1 serves two endpoints that anyone who can reach the service may call, and that reach their store through the function that made them. Two things are still missing. The service holds the hotel's maintenance jobs, so it should answer only the callers that acme-hotels has given a key to. And the duty manager's screen asks who is on shift, so the service needs the rota client from Module 4, with its timeouts, its cap on calls in flight, its rate limit and its retries.

Where does an endpoint get its settings, its store and its rota client? It could build them itself, or read them from module-level names. Then a test cannot swap the real rota system for a fake, and every request would open a new client. FastAPI's answer is **dependencies**: an endpoint names what it needs as a parameter, and FastAPI calls a function that provides it, for each request. A test replaces any of those functions with one line. The API-key check is a dependency too, one that provides nothing and refuses the request when the key is wrong.

## Theory

**A dependency is a function that FastAPI calls for you.** A parameter written `store: Annotated[JobStore, Depends(get_store)]` tells FastAPI to call `get_store(...)` before the endpoint and pass in what it returns. A dependency can take parameters of its own, the request, a header or another dependency, and FastAPI works them out the same way ([FastAPI: dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/)). Here the three dependencies read from `request.app.state`, the app's own place for shared things:

- `get_store` gives the store, made with the app;
- `get_settings` gives the settings, read at start-up;
- `get_rota` gives the `RotaService`: one `httpx.AsyncClient`, one `RateLimit` and one `asyncio.Semaphore` for at most four calls in flight, opened at start-up and shared by every request, as the Module 4 recap advises. However many duty managers ask at once, the rota system sees the limits that its team agreed to. `rota.py` holds the Module 4 code, written for you, with two joins: the cap of step 4.2 is let go during each back-off wait, and an attempt whose turn in the rate limit would come after the 10-second deadline does not begin, nor does one whose wait for its turn ends late, after the deadline. Its address is `https://`, so the key never travels in clear text, and a `Retry-After` date it cannot read counts as no header.

**Start-up and shutdown: the lifespan.** `create_app` gives FastAPI a **lifespan**, a function that runs once when the service starts, up to its `yield`, and the rest when it stops ([FastAPI: lifespan events](https://fastapi.tiangolo.com/advanced/events/)). Here it reads the settings, so a missing key stops the service at once with a message that names it (step 2.3), opens the rota client, and closes it at shutdown, which ends its connections cleanly.

**Tests replace a dependency.** `app.dependency_overrides[get_rota] = lambda: fake_service` makes every endpoint that asks for `get_rota` get the fake instead ([FastAPI: testing dependencies with overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/)). This step's tests give test settings and a rota client whose transport is a fake rota system, as in step 3.2. The endpoints do not change at all.

**An API key, checked as a dependency.** A caller sends its key in the `X-API-Key` header. `require_api_key` compares it with `settings.service_api_key` and raises **401 Unauthorized** when it is missing or wrong. 401 means "who are you?": the request carries no credentials we accept. 403 Forbidden means "I know who you are, and you may not", which this service does not need yet; step 6.5 gives staff and the duty manager different permissions. The 401 answer carries a `WWW-Authenticate` header naming the scheme, as [RFC 9110, section 15.5.2](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2) asks, and its words are the same for a missing key and a wrong one, so a caller learns nothing about which keys exist.

**Compare keys in constant time, as bytes.** `key == expected` stops at the first character that differs, so a wrong key that starts right takes a little longer to refuse. Measured over many requests, that difference can reveal a key one character at a time. `secrets.compare_digest(a, b)` takes the same time however much of the key matches ([secrets](https://docs.python.org/3/library/secrets.html#secrets.compare_digest)). Compare **bytes**, `key.encode()`: given text, `compare_digest` raises `TypeError` for any character that is not ASCII, and the service reads header bytes as Latin-1, so a caller who sends byte `0xE9` would get **500 Internal Server Error** instead of 401. One of this step's tests sends exactly that.

**The key comes from settings, never the code.** `service_api_key` is a `SecretStr` with at least 16 characters, read from `ACME_SERVICE_API_KEY` as in step 2.3, so it never prints and a short key stops the service at start-up.

**One check for the whole router.** The endpoints live on an `APIRouter`, a group of endpoints that `create_app` adds to the app. `APIRouter(dependencies=[Security(require_api_key)])` runs the check before every endpoint on it, so a new endpoint cannot forget it. `APIKeyHeader` is a **security scheme**, so any dependency that uses it records the key in the OpenAPI description: `/docs` gets an **Authorize** button, and each endpoint shows that it needs the key. `Security` is `Depends` with room for OAuth scopes (named permissions, which this service does not use); it is used here to mark the check as a security check for whoever reads the code. Step 5.5 adds a health check outside the router, which needs no key.

**A rota failure is 503 Service Unavailable.** When the rota system cannot answer, even after the retries, `on_shift` answers 503 with the `RotaError`'s reason, such as "the rota system could not be reached". The reasons are the service's own words from Module 4, so they are safe to send, and the duty manager sees why.

## Check questions

```question
id: why-dependency
prompt: Why does on_shift ask for the rota service with Depends(get_rota), instead of opening a client itself?
options:
  - Because FastAPI cannot call httpx inside an endpoint
  - So that every request shares one client opened at start-up, and a test can replace it with a fake in one line
  - Because Depends makes the call faster
answer: So that every request shares one client opened at start-up, and a test can replace it with a fake in one line
explanation: >-
  The endpoint says what it needs, not how to make it. The lifespan makes it once, and app.dependency_overrides
  swaps it in a test without changing the endpoint.
```

```question
id: status-401
prompt: A request arrives with no X-API-Key header. What does the service answer?
options:
  - 400 Bad Request
  - 401 Unauthorized, with WWW-Authenticate APIKey and the same words as for a wrong key
  - 403 Forbidden
  - 404 Not Found
answer: 401 Unauthorized, with WWW-Authenticate APIKey and the same words as for a wrong key
explanation: >-
  401 means the request has no credentials the service accepts. The same words for both cases tell an attacker
  nothing about which keys exist.
```

```question
id: compare-digest-bytes
prompt: Why does require_api_key compare key.encode() with secrets.compare_digest, rather than key == expected?
options:
  - It is shorter to write
  - compare_digest takes the same time however much of the key matches, and bytes avoid a TypeError for characters that are not ASCII
  - == does not work on SecretStr
answer: compare_digest takes the same time however much of the key matches, and bytes avoid a TypeError for characters that are not ASCII
explanation: >-
  == stops at the first difference, which leaks timing. compare_digest on text refuses any character outside ASCII
  with TypeError, which would be a 500 Internal Server Error; on bytes it compares anything.
```

```question
id: router-dependency
prompt: In your own words, what does APIRouter(dependencies=[Security(require_api_key)]) protect against?
answer: >-
  Forgetting the check. Every endpoint on the router runs require_api_key before it runs, including one added
  later, so no endpoint is left open by mistake. The OpenAPI description also shows that each one needs the key.
explanation: >-
  A check that each endpoint must remember is a check that one endpoint will forget.
```

## Hands-on

Read `test_main.py` first: its `calls` helper shows the two overrides. Then, in `main.py`:

1. Implement `require_api_key`, as its docstring says.
2. Implement `on_shift`: ask `rota.engineers(day)`, and turn a `RotaError` into 503 Service Unavailable with its reason.

Press **Run tests**. Then, in a second terminal, from the `course` folder:

```sh
source .venv/bin/activate                    # Windows: .venv\Scripts\activate
cd .workshop/tracks/python/playgrounds/52    # this step's folder: 52 is step 5.2
python main.py                               # no key, a wrong key and the right one
mypy main.py
```

To serve it, give the service its two keys first. On macOS and Linux:

```sh
ACME_SERVICE_API_KEY=local-key-0123456789 ACME_ROTA_API_KEY=demo uvicorn main:create_app --factory
```

On Windows, set each with `$env:ACME_SERVICE_API_KEY = "local-key-0123456789"` in PowerShell first. At http://127.0.0.1:8000/docs, choose **Authorize** and enter the key, then try **GET /on-shift/{day}**: the rota system does not exist, so after the retries the answer is 503 Service Unavailable, "the rota system could not be reached". Start `uvicorn` without the keys to see the service refuse to start: uvicorn prints a traceback first, and the line to read is the last one, after `SystemExit:`, which names the missing settings.

**Experiment:** in `require_api_key`, compare `key` and the expected key as text, with `secrets.compare_digest(key, ...)`, and run the tests. Which test fails, and with which status?

## Recap and next

Every endpoint now gets what it needs from a dependency, and refuses a caller without the key. A test swaps the settings and the rota system for fakes without touching the endpoints. The answers to bad input are still FastAPI's own, though, and they repeat what the caller sent. **Next:** step 5.3 makes every error answer safe, and limits the size of a request body.
