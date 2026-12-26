"""The maintenance service of steps 5.1 to 5.3, with the duty manager's queue: GET /jobs.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`, which reports three problems in memory and prints the queue. Your tests for the whole
service go in test_service.py.
"""

import asyncio
import re
import secrets
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request, Response, Security, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict

from rota import PER_SECOND, RateLimit, RotaError, RotaService, rota_client

ROOMS = frozenset({"101", "102", "103", "201", "202", "214", "215", "301", "312"})
# A job's id: "job-" and its number, in four digits or more (step 5.1).
JOB_ID = r"^job-(?:[0-9]{4}|[1-9][0-9]{4,})$"
NO_SUCH_JOB = "no job has this id"
# The header that carries a caller's key, and the words of the 401 Unauthorized answer. The words are the same for a
# missing key and a wrong one, so the answer never tells a caller which it was.
KEY_HEADER = "X-API-Key"
NO_KEY = "a valid X-API-Key header is required"

# The largest request body the service reads, in bytes: 16 KiB (16 x 1,024 bytes). A report is a few hundred bytes.
MAX_BODY = 16_384

# The words of each problem in a 422 answer, by Pydantic's error type, as in step 2.2. Placeholders such as
# {min_length} come from the model's own rules, never from the input.
PROBLEMS = {
    "missing": "is required",
    "extra_forbidden": "is not a field this service accepts",
    "string_type": "must be text",
    "string_too_short": "must have at least {min_length} characters",
    "string_too_long": "must have at most {max_length} characters",
    "literal_error": "must be one of {expected}",
    "bool_parsing": "must be true or false",
    "bool_type": "must be true or false",
    "unknown_room": "is not on the hotel's room list",
    "model_attributes_type": "must be a JSON object",
    "json_invalid": "is not valid JSON",
    "date_from_datetime_parsing": "must be a date, such as 2026-12-28",
}
# A pattern's words depend on the field, since two fields have one.
PATTERNS = {
    "room": "must be a room number of three digits, such as 214",
    "job_id": "must be a job id, such as job-0001",
}
# The words for any other error type, or a pattern on another field.
FALLBACK = "is not valid"
# A field name is repeated only when it is short and plain (step 2.2); any other name is UNKNOWN_FIELD.
PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,40}")
UNKNOWN_FIELD = "unknown field"
# An answer lists at most this many problems, and says how many more there are.
MAX_ERRORS = 10
# The words of every 500 Internal Server Error answer, whatever went wrong.
BROKEN = "the service had a problem of its own"


class Report(BaseModel):
    """One maintenance report, with the field rules and validators of step 2.2."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True, hide_input_in_errors=True)

    room: str = Field(pattern=r"^[0-9]{3}$", examples=["214"])
    issue: str = Field(min_length=3, max_length=200, examples=["leaking tap in the bathroom"])
    urgency: Literal["low", "normal", "urgent"]
    guest_in_room: bool = False

    @field_validator("urgency", mode="before")
    @classmethod
    def urgency_in_lower_case(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("room")
    @classmethod
    def room_exists(cls, room: str) -> str:
        if room not in ROOMS:
            raise PydanticCustomError("unknown_room", "this room is not on the hotel's room list")
        return room


class Job(BaseModel):
    """A job made from a report: the service's id for it, its status, and the report's fields."""

    id: str = Field(pattern=JOB_ID, examples=["job-0001"])
    status: Literal["reported"] = "reported"
    room: str
    issue: str
    urgency: Literal["low", "normal", "urgent"]
    guest_in_room: bool


class Queue(BaseModel):
    """The answer to GET /jobs: every job, in the order the duty manager deals with them."""

    jobs: list[Job]


class OnShift(BaseModel):
    """The answer to GET /on-shift/{day}: the engineers on shift that day."""

    day: date
    engineers: list[str]


class JobStore:
    """The jobs, kept in memory while the service runs (step 5.1)."""

    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        # How many jobs the store has made: the next job's number is one more.
        self.made = 0

    def add(self, report: Report) -> Job:
        self.made += 1
        job = Job(id=f"job-{self.made:04d}", **report.model_dump())
        self.jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)


# Each urgency's first place in the queue (step 3.1).
PLACE = {"urgent": 1, "normal": 3, "low": 5}


def job_priority(job: Job) -> int:
    """The job's place in the duty manager's queue, from 1 (do it first) to 6 (do it last), as in step 3.1.

    Urgent jobs are 1 and 2, normal jobs 3 and 4, low jobs 5 and 6; a guest in the room takes the first of the two.
    """
    place = PLACE[job.urgency]
    return place if job.guest_in_room else place + 1


class Settings(BaseSettings):
    """What the service needs to start, from environment variables named ACME_<FIELD> or from .env (step 2.3)."""

    model_config = SettingsConfigDict(env_prefix="ACME_", extra="ignore", hide_input_in_errors=True)

    # The key that callers of this service must send in X-API-Key. At least 16 characters, so it cannot be guessed.
    service_api_key: SecretStr = Field(min_length=16)
    # The key that the rota system gives this service.
    rota_api_key: SecretStr = Field(min_length=1)


def load_settings() -> Settings:
    """The settings from the environment and .env, or a stop at start-up that names each problem, never a value."""
    try:
        return Settings(_env_file=".env")
    except ValidationError as error:
        names = sorted({f"ACME_{str(detail['loc'][0]).upper()}" for detail in error.errors(include_input=False)})
        raise SystemExit(f"The service cannot start: set {', '.join(names)} (step 2.3)") from None


# The dependencies: each endpoint asks for what it needs by naming one of these, and a test can replace any of them
# with app.dependency_overrides. The store is made with the app; the settings and the rota client at start-up.


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_store(request: Request) -> JobStore:
    store: JobStore = request.app.state.store
    return store


def get_rota(request: Request) -> RotaService:
    rota: RotaService = request.app.state.rota
    return rota


# The key check. APIKeyHeader reads the header and adds the key to the OpenAPI description, so the /docs page has an
# Authorize button. auto_error=False gives None for a missing header, so that require_api_key answers both cases.
API_KEY = APIKeyHeader(name=KEY_HEADER, auto_error=False, description="The key that acme-hotels gives each caller.")


async def require_api_key(
    key: Annotated[str | None, Security(API_KEY)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Refuse a request whose X-API-Key header is missing or is not settings.service_api_key.

    Compare the two keys with secrets.compare_digest, as bytes in UTF-8, so the time it takes does not depend on how
    much of the key is right, and a key with any character in it is compared rather than raising TypeError. Refuse
    with HTTPException: 401 Unauthorized, the detail NO_KEY, and the header WWW-Authenticate: APIKey.
    """
    expected = settings.service_api_key.get_secret_value().encode()
    if key is None or not secrets.compare_digest(key.encode(), expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=NO_KEY, headers={"WWW-Authenticate": "APIKey"})


# Every endpoint on this router needs the key.
router = APIRouter(dependencies=[Security(require_api_key)])


@router.post("/reports", status_code=status.HTTP_201_CREATED, response_model=Job)
async def report_a_problem(report: Report, response: Response, store: Annotated[JobStore, Depends(get_store)]) -> Job:
    """Record a maintenance report as a new job."""
    job = store.add(report)
    response.headers["Location"] = f"/jobs/{job.id}"
    return job


@router.get("/jobs/{job_id}", response_model=Job, responses={404: {"description": "No job has this id"}})
async def get_job(job_id: Annotated[str, Path(pattern=JOB_ID)], store: Annotated[JobStore, Depends(get_store)]) -> Job:
    """One job, by its id."""
    job = store.get(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_SUCH_JOB)
    return job


@router.get("/jobs", response_model=Queue)
async def queue(store: Annotated[JobStore, Depends(get_store)]) -> Queue:
    """Every job in the store, by job_priority, and jobs with the same place in the order they were reported:
    job-9999 before job-10000. The store keeps its jobs in that order, and sorted() keeps it for equal places."""
    return Queue(jobs=sorted(store.jobs.values(), key=job_priority))


@router.get(
    "/on-shift/{day}",
    response_model=OnShift,
    responses={503: {"description": "The rota system could not answer; the detail says why"}},
)
async def on_shift(day: date, rota: Annotated[RotaService, Depends(get_rota)]) -> OnShift:
    """The engineers on shift on `day` (a date such as 2026-12-28), from the rota system.

    A RotaError becomes HTTPException 503 Service Unavailable, with the RotaError's reason as the detail: the reasons
    are the service's own words (step 4.4), so they are safe to send.
    """
    try:
        engineers = await rota.engineers(day)
    except RotaError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from None
    return OnShift(day=day, engineers=engineers)


def safe_errors(errors: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Each of FastAPI's validation errors as {"field": ..., "problem": ...}, in order, as in step 2.2.

    FastAPI's location starts with where the value came from: "body", "path", "query" or "header". Leave that part
    out and join the rest with "."; nothing left, or a json_invalid error, is the field "report". When any part left
    is text that PLAIN_NAME does not match in full, the field is UNKNOWN_FIELD. The problem is PATTERNS[field] for
    string_pattern_mismatch (FALLBACK for a field not in PATTERNS), and otherwise the error type's words from
    PROBLEMS, with placeholders filled from the error's ctx, or FALLBACK. Nothing comes from the input, and nothing
    from Pydantic's own message.
    """
    answers = []
    for detail in errors:
        parts = list(detail["loc"])[1:]
        if detail["type"] == "json_invalid" or not parts:
            field = "report"
        elif all(isinstance(part, int) or PLAIN_NAME.fullmatch(str(part)) for part in parts):
            field = ".".join(str(part) for part in parts)
        else:
            field = UNKNOWN_FIELD
        if detail["type"] == "string_pattern_mismatch":
            problem = PATTERNS.get(field, FALLBACK)
        else:
            problem = PROBLEMS.get(detail["type"], FALLBACK).format(**detail.get("ctx", {}))
        answers.append({"field": field, "problem": problem})
    return answers


async def validation_failed(request: Request, error: RequestValidationError) -> JSONResponse:
    """FastAPI's RequestValidationError as 422 Unprocessable Content: {"errors": [...]} with the first MAX_ERRORS of
    safe_errors(error.errors()), and "more_errors", the number left out, when there are more."""
    errors = safe_errors(error.errors())
    reply: dict[str, object] = {"errors": errors[:MAX_ERRORS]}
    if len(errors) > MAX_ERRORS:
        reply["more_errors"] = len(errors) - MAX_ERRORS
    return JSONResponse(reply, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


async def unexpected_failure(request: Request, error: Exception) -> JSONResponse:
    """Any error that no other handler answers, as 500 Internal Server Error with {"detail": BROKEN}: never the
    error's message or where it happened. The server still logs the error in full, for the team that runs it."""
    return JSONResponse({"detail": BROKEN}, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)


def create_app() -> FastAPI:
    """The service, with its own store. At start-up (the lifespan) it reads its settings and opens one rota client
    for its whole life; at shutdown it closes the client."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = load_settings()
        async with rota_client(app.state.settings.rota_api_key) as client:
            app.state.rota = RotaService(client, RateLimit(PER_SECOND))
            yield

    app = FastAPI(
        title="Acme Riverside Hotel maintenance service",
        version="0.4.0",
        lifespan=lifespan,
        exception_handlers={RequestValidationError: validation_failed, Exception: unexpected_failure},
    )
    app.state.store = JobStore()
    # A body larger than MAX_BODY is refused with 413 Content Too Large before the service reads it all.
    app.include_router(router, max_body_size=MAX_BODY)
    return app


async def demo() -> None:
    """Report three problems in memory, with a demo key, then print the duty manager's queue.

    The lifespan does not run in memory, so the settings are given with app.dependency_overrides.
    """
    app = create_app()
    demo_settings = Settings(service_api_key=SecretStr("demo-key-0123456789"), rota_api_key=SecretStr("demo"))
    app.dependency_overrides[get_settings] = lambda: demo_settings
    reports = [
        {"room": "301", "issue": "dripping shower head", "urgency": "low"},
        {"room": "214", "issue": "water coming through the ceiling", "urgency": "urgent"},
        {"room": "102", "issue": "no hot water", "urgency": "urgent", "guest_in_room": True},
    ]
    transport = httpx.ASGITransport(app=app)
    headers = {KEY_HEADER: "demo-key-0123456789"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://maintenance.acme-hotels.test", headers=headers
    ) as service:
        for report in reports:
            await service.post("/reports", json=report)
        for job in (await service.get("/jobs")).json()["jobs"]:
            guest = "guest in the room" if job["guest_in_room"] else "no guest"
            print(f"{job['id']}  room {job['room']}  {job['urgency']:<7} {guest:<17}  {job['issue']}")


if __name__ == "__main__":
    asyncio.run(demo())
