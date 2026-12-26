"""The night handover list at the Acme Riverside Hotel: the open jobs, most urgent first.

A colleague wrote add_job and handover, and they look fine. Turn on the full set of ruff rules and it finds the bugs.
Run it with `python main.py`.
"""

from dataclasses import dataclass

URGENCY_ORDER = {"urgent": 0, "normal": 1, "low": 2}


@dataclass
class Job:
    room: str
    issue: str
    urgency: str
    done: bool = False


def add_job(job: Job, jobs: list[Job] | None = None) -> list[Job]:
    """Add a job to a list of jobs (a new list when none is given) and return the list."""
    if jobs is None:
        jobs = []
    jobs.append(job)
    return jobs


def handover(jobs: list[Job]) -> list[Job]:
    """The jobs that are not done, most urgent first. An urgency that is not in URGENCY_ORDER is an error."""
    open_jobs = [job for job in jobs if not job.done]
    for job in open_jobs:
        if job.urgency not in URGENCY_ORDER:
            raise ValueError(f"Unknown urgency {job.urgency!r} for room {job.room}")
    return sorted(open_jobs, key=lambda job: URGENCY_ORDER[job.urgency])


def handover_lines(jobs: list[Job]) -> list[str]:
    """One line per open job, most urgent first: "urgent: room 214, leaking tap in the bathroom".

    With no open jobs, the one line is "Nothing open.".
    """
    lines = [f"{job.urgency}: room {job.room}, {job.issue}" for job in handover(jobs)]
    return lines or ["Nothing open."]


def main() -> None:
    jobs = add_job(Job("214", "leaking tap in the bathroom", "urgent"))
    jobs = add_job(Job("101", "wardrobe door sticks", "low"), jobs)
    jobs = add_job(Job("202", "TV remote missing", "low", done=True), jobs)
    jobs = add_job(Job("312", "air conditioning not working", "normal"), jobs)
    print("\n".join(handover_lines(jobs)))


if __name__ == "__main__":
    main()
