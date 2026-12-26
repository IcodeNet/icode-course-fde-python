"""The maintenance service as an HTTP API: a report in, a job out, built with FastAPI.

Everything here is synthetic: acme-hotels is an invented hotel group, and no report describes a real place or person.
Run it with `python main.py`, which calls the service in memory, or serve it with
`uvicorn main:create_app --factory` and open http://127.0.0.1:8000/docs.
"""

import asyncio
import json
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, HTTPException, Path, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core import PydanticCustomError

# The rooms that exist at the Acme Riverside Hotel.
ROOMS = frozenset({"101", "102", "103", "201", "202", "214", "215", "301", "312"})
# A job's id: "job-" and its number, in four digits or more with no extra zeros in front: job-0001, job-9999,
# job-10000. JobStore makes ids in exactly this form, so every id it makes can be read back.
JOB_ID = r"^job-(?:[0-9]{4}|[1-9][0-9]{4,})$"
# The words of the 404 Not Found answer. They never repeat the id that was asked for.
NO_SUCH_JOB = "no job has this id"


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
        """Before the Literal check: " URGENT " becomes "urgent". Anything that is not text is left for the check."""
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("room")
    @classmethod
    def room_exists(cls, room: str) -> str:
        """After the pattern check: the room is on the hotel's list."""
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


class JobStore:
    """The jobs, kept in memory while the service runs. Module 6 (planned) keeps them in a database."""

    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        # How many jobs the store has made: the next job's number is one more.
        self.made = 0

    def add(self, report: Report) -> Job:
        """A new job for `report`, numbered in order: job-0001, job-0002 ... job-9999, job-10000 ..."""
        self.made += 1
        job = Job(id=f"job-{self.made:04d}", **report.model_dump())
        self.jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)


def create_app(store: JobStore | None = None) -> FastAPI:
    """The service, with its own JobStore (a new one when `store` is None), and two endpoints:

    1. POST /reports takes a Report as the JSON body and answers 201 Created with the new Job, and a Location header
       that gives the job's address, such as /jobs/job-0001. FastAPI answers a body that is not a Report with
       422 Unprocessable Content by itself.
    2. GET /jobs/{job_id} answers 200 OK with the Job. The id must match JOB_ID (FastAPI answers 422 otherwise),
       and a job that does not exist is 404 Not Found with the detail NO_SUCH_JOB. Its OpenAPI description lists
       the 404 answer, with the description "No job has this id".

    Both endpoints declare Job as their response model, so the OpenAPI description shows what they answer.
    """
    jobs = store if store is not None else JobStore()
    app = FastAPI(
        title="Acme Riverside Hotel maintenance service",
        version="0.1.0",
        description="Staff report a problem in a room, and the service records it as a job.",
    )

    @app.post("/reports", status_code=status.HTTP_201_CREATED, response_model=Job)
    async def report_a_problem(report: Report, response: Response) -> Job:
        """Record a maintenance report as a new job."""
        job = jobs.add(report)
        response.headers["Location"] = f"/jobs/{job.id}"
        return job

    @app.get("/jobs/{job_id}", response_model=Job, responses={404: {"description": "No job has this id"}})
    async def get_job(job_id: Annotated[str, Path(pattern=JOB_ID)]) -> Job:
        """One job, by its id."""
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SUCH_JOB)
        return job

    return app


async def demo() -> None:
    """Call the service in memory, as the tests do (step 5.4 explains how), and print each answer."""
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://maintenance.acme-hotels.test") as client:
        calls = [
            ("POST", "/reports", {"room": "214", "issue": "leaking tap in the bathroom", "urgency": " URGENT "}),
            ("GET", "/jobs/job-0001", None),
            ("GET", "/jobs/job-0042", None),
            ("POST", "/reports", {"room": "999", "issue": "no hot water", "urgency": "urgent"}),
        ]
        for method, path, body in calls:
            response = await client.request(method, path, json=body)
            print(f"{method} {path} -> {response.status_code}  {json.dumps(response.json())}")


if __name__ == "__main__":
    asyncio.run(demo())
