"""What the Module 5 lessons say about FastAPI, Starlette, httpx's ASGI transport, uvicorn and secrets, checked
against the installed libraries. Each test names the step whose lesson makes the claim. They run offline."""

import asyncio
import inspect
import secrets
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field


class Report(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    room: str = Field(pattern=r"^[0-9]{3}$")


def send(app, method, path, *, raise_app_exceptions=True, **options):
    async def run():
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
        async with httpx.AsyncClient(transport=transport, base_url="http://serving.test") as client:
            return await client.request(method, path, **options)

    return asyncio.run(run())


def reports_app(**options):
    app = FastAPI(**options)

    @app.post("/reports", status_code=201)
    async def report(body: Report) -> Report:
        return body

    return app


# Steps 5.1 and 5.3


def test_fastapis_own_422_repeats_the_input_even_with_hide_input_in_errors():
    response = send(reports_app(), "POST", "/reports", json={"room": "Ms A. Example"})
    assert response.status_code == 422
    [detail] = response.json()["detail"]
    assert detail["loc"] == ["body", "room"]
    assert detail["input"] == "Ms A. Example"


# Step 5.3


def test_max_body_size_on_a_router_refuses_a_declared_length_in_plain_text_and_a_chunked_body_as_json():
    app = FastAPI()
    router = APIRouter()

    @router.post("/reports", status_code=201)
    async def report(body: Report) -> Report:
        return body

    app.include_router(router, max_body_size=100)
    declared = send(app, "POST", "/reports", json={"room": "1" * 200})
    assert (declared.status_code, declared.headers["content-type"]) == (413, "text/plain; charset=utf-8")
    assert declared.text == "Content Too Large"

    async def pieces():
        yield b'{"room": "'
        yield b"1" * 200
        yield b'"}'

    chunked = send(app, "POST", "/reports", content=pieces(), headers={"Content-Type": "application/json"})
    assert chunked.request.headers.get("Content-Length") is None
    assert (chunked.status_code, chunked.json()) == (413, {"detail": "Content Too Large"})
    body = b'{"room": "214"}' + b" " * 85
    at_limit = send(app, "POST", "/reports", content=body, headers={"Content-Type": "application/json"})
    assert (len(body), at_limit.status_code) == (100, 201)


@pytest.mark.parametrize("where", ["app", "router"])
def test_only_a_router_limit_runs_inside_the_middleware(where):
    # Step 5.5: a GET with a declared body over the limit. The app-wide limit replaces the answer outside the
    # middleware, which sees 200 OK while the caller gets 413; a router's limit is inside, so both see 413.
    seen = []
    app = FastAPI(max_body_size=100 if where == "app" else None)
    router = APIRouter()

    @router.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(router, max_body_size=100 if where == "router" else None)

    @app.middleware("http")
    async def watch(request, call_next):
        response = await call_next(request)
        seen.append(response.status_code)
        return response

    assert send(app, "GET", "/health", content=b"x" * 200).status_code == 413
    assert seen == ([413] if where == "router" else [200])


def broken_app():
    app = FastAPI()

    async def safe(request, error):
        return JSONResponse({"detail": "the service had a problem of its own"}, status_code=500)

    app.add_exception_handler(Exception, safe)

    @app.get("/broken")
    async def broken() -> None:
        raise RuntimeError("secret detail")

    return app


def test_after_the_500_handler_answers_the_error_is_raised_again_for_the_server():
    with pytest.raises(RuntimeError, match="secret detail"):
        send(broken_app(), "GET", "/broken")


def test_raise_app_exceptions_false_gives_the_answer_the_caller_sees():
    response = send(broken_app(), "GET", "/broken", raise_app_exceptions=False)
    assert (response.status_code, response.json()) == (500, {"detail": "the service had a problem of its own"})


# Step 5.2


def test_compare_digest_refuses_text_that_is_not_ascii_and_compares_any_bytes():
    with pytest.raises(TypeError):
        secrets.compare_digest("caf\u00e9", "cafe")
    assert secrets.compare_digest("caf\u00e9".encode(), "caf\u00e9".encode())


def test_the_service_reads_header_bytes_as_latin_1():
    app = FastAPI()

    @app.get("/key")
    async def key(request: Request) -> dict[str, str]:
        return {"key": request.headers["x-api-key"]}

    response = send(app, "GET", "/key", headers=[(b"X-API-Key", b"caf\xe9")])
    assert response.json() == {"key": "caf\u00e9"}


# Steps 5.4 and 5.5


def lifespan_app(events):
    @asynccontextmanager
    async def lifespan(app):
        events.append("start")
        yield
        events.append("stop")

    app = FastAPI(lifespan=lifespan)

    @app.get("/ping")
    async def ping() -> dict[str, str]:
        return {"ping": "pong"}

    return app


def test_asgi_transport_does_not_run_the_lifespan():
    events = []
    assert send(lifespan_app(events), "GET", "/ping").status_code == 200
    assert events == []


def test_lifespan_context_runs_start_up_and_shutdown():
    events = []
    app = lifespan_app(events)

    async def run():
        async with app.router.lifespan_context(app):
            events.append("inside")

    asyncio.run(run())
    assert events == ["start", "inside", "stop"]


def test_an_unexpected_error_comes_out_of_call_next_in_a_middleware():
    seen = []
    app = broken_app()

    @app.middleware("http")
    async def watch(request, call_next):
        try:
            return await call_next(request)
        except RuntimeError as error:
            seen.append(str(error))
            raise

    assert send(app, "GET", "/broken", raise_app_exceptions=False).status_code == 500
    assert seen == ["secret detail"]


def test_uvicorn_has_the_options_the_lessons_use():
    parameters = inspect.signature(uvicorn.Config).parameters
    for name in ("factory", "timeout_graceful_shutdown", "access_log"):
        assert name in parameters
