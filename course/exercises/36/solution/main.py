"""Who is on shift at a given time, including shifts that cross midnight, with tests of your own and their coverage.

Everything here is synthetic: acme-hotels is an invented hotel group, and its staff and shifts are made up.
Run it with `python main.py`. Your own tests are in test_shifts.py.
"""

from datetime import time

# Tonight's rota at the Acme Riverside Hotel: who, from when, until when. A start equal to the end is 24 hours on call.
ROTA = [
    ("Robin, engineer", time(6, 0), time(14, 0)),
    ("Alex, engineer", time(14, 0), time(22, 0)),
    ("Kit, night engineer", time(22, 0), time(6, 0)),
    ("Sam, duty manager on call", time(8, 0), time(8, 0)),
]


def on_shift(start: time, end: time, at: time) -> bool:
    """Is a shift from `start` until `end` under way at the time `at`?

    The start belongs to the shift and the end does not: at 14:00 the 06:00 to 14:00 shift is over and the 14:00 to
    22:00 shift has begun. A shift whose end comes before its start crosses midnight: 22:00 to 06:00 is under way at
    23:00 and at 02:00. A shift whose start equals its end lasts 24 hours, so it is under way at any time.
    """
    if start == end:
        return True
    if start < end:
        return start <= at < end
    return at >= start or at < end


def who_is_on(at: time) -> list[str]:
    """The staff on the rota whose shift is under way at `at`."""
    return [name for name, start, end in ROTA if on_shift(start, end, at)]


def main() -> None:
    for at in (time(2, 0), time(6, 0), time(14, 0), time(21, 59)):
        print(f"{at:%H:%M}: {', '.join(who_is_on(at))}")


if __name__ == "__main__":
    main()
