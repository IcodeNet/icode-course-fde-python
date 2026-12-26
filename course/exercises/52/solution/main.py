"""The maintenance service with dependencies: its settings, its store and the rota client, and an API-key check.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff rota system does not exist.
Run it with `python main.py`, which calls the service in memory with a fake rota system. To serve it, set the two
keys first (step 2.3), then run `uvicorn main:create_app --factory`.
"""

import asyncio
import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request, Response, Security, status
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


def create_app() -> FastAPI:
    """The service, with its own store. At start-up (the lifespan) it reads its settings and opens one rota client
    for its whole life; at shutdown it closes the client."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = load_settings()
        async with rota_client(app.state.settings.rota_api_key) as client:
            app.state.rota = RotaService(client, RateLimit(PER_SECOND))
            yield

    app = FastAPI(title="Acme Riverside Hotel maintenance service", version="0.2.0", lifespan=lifespan)
    app.state.store = JobStore()
    app.include_router(router)
    return app


async def demo() -> None:
    """Call GET /on-shift/2026-12-28 in memory three times, with no key, a wrong key and the right one.

    The lifespan does not run in memory (step 5.4), so the settings and the rota client are given with
    app.dependency_overrides: demo keys, and a fake rota system.
    """

    def fake_rota(request: httpx.Request) -> httpx.Response:
        on_shift = [{"name": "Robin", "role": "engineer"}, {"name": "Sam", "role": "housekeeping"}]
        return httpx.Response(200, json={"day": request.url.params["day"], "on_shift": on_shift})

    app = create_app()
    demo_settings = Settings(service_api_key=SecretStr("demo-key-0123456789"), rota_api_key=SecretStr("demo"))
    app.dependency_overrides[get_settings] = lambda: demo_settings
    async with rota_client(demo_settings.rota_api_key, transport=httpx.MockTransport(fake_rota)) as client:
        rota = RotaService(client, RateLimit(PER_SECOND))
        app.dependency_overrides[get_rota] = lambda: rota
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://maintenance.acme-hotels.test") as service:
            for key in (None, "a-wrong-key", "demo-key-0123456789"):
                headers = {KEY_HEADER: key} if key else {}
                response = await service.get("/on-shift/2026-12-28", headers=headers)
                print(f"key {key!r} -> {response.status_code}  {json.dumps(response.json())}")


if __name__ == "__main__":
    asyncio.run(demo())
