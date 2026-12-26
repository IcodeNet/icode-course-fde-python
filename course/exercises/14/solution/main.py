"""Where is the job? Directions for the maintenance engineer's round at the Acme Riverside Hotel.

The code runs, and the tests that a colleague wrote for it pass. mypy, in strict mode, finds what they miss.
Run it with `python main.py`.
"""

from dataclasses import dataclass
from typing import Literal

Urgency = Literal["low", "normal", "urgent"]


@dataclass(frozen=True)
class Room:
    number: str
    floor: int
    wing: str


@dataclass(frozen=True)
class Job:
    room: str
    issue: str
    urgency: Urgency


ROOMS = {
    room.number: room
    for room in [
        Room("101", 1, "river"),
        Room("102", 1, "river"),
        Room("214", 2, "garden"),
        Room("215", 2, "garden"),
        Room("312", 3, "river"),
    ]
}

TONIGHT = [
    Job("312", "air conditioning not working", "normal"),
    Job("214", "leaking tap in the bathroom", "urgent"),
    Job("999", "no hot water", "urgent"),
    Job("101", "wardrobe door sticks", "low"),
]


def find_room(number: str) -> Room | None:
    return ROOMS.get(number)


def directions(job: Job) -> str:
    room = find_room(job.room)
    if room is None:
        return f"Room {job.room} is not on the room list: check with reception"
    return f"Floor {room.floor}, {room.wing} wing: room {room.number}, {job.issue} ({job.urgency})"


def engineer_round(jobs: list[Job]) -> list[str]:
    """Directions for each job, by floor and then by room number; jobs for rooms that are not in ROOMS come last.

    A job for a room that is not in ROOMS has the line "Room <number> is not on the room list: check with reception".
    """
    known = [(room, job) for job in jobs if (room := find_room(job.room)) is not None]
    unknown = [job for job in jobs if find_room(job.room) is None]
    known.sort(key=lambda pair: (pair[0].floor, pair[0].number))
    return [directions(job) for _room, job in known] + [directions(job) for job in unknown]


def main() -> None:
    print("\n".join(engineer_round(TONIGHT)))


if __name__ == "__main__":
    main()
