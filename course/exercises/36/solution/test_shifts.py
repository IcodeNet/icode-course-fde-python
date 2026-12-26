"""Your own tests for step 3.4: on_shift at the edges of each kind of shift, not only somewhere in the middle.

The step's own tests, in test_main.py, measure how much of on_shift these tests run, and run them on copies of main.py
with a bug planted in each.
"""

from datetime import time

import pytest

from main import on_shift

DAY = (time(6, 0), time(14, 0))
NIGHT = (time(22, 0), time(6, 0))
ON_CALL = (time(8, 0), time(8, 0))


@pytest.mark.parametrize(
    ("shift", "at", "expected"),
    [
        (DAY, time(5, 59), False),
        (DAY, time(6, 0), True),
        (DAY, time(9, 30), True),
        (DAY, time(13, 59), True),
        (DAY, time(14, 0), False),
        (NIGHT, time(21, 59), False),
        (NIGHT, time(22, 0), True),
        (NIGHT, time(23, 30), True),
        (NIGHT, time(0, 0), True),
        (NIGHT, time(2, 0), True),
        (NIGHT, time(5, 59), True),
        (NIGHT, time(6, 0), False),
        (NIGHT, time(12, 0), False),
        (ON_CALL, time(8, 0), True),
        (ON_CALL, time(7, 59), True),
        (ON_CALL, time(20, 0), True),
    ],
)
def test_on_shift(shift, at, expected):
    start, end = shift
    assert on_shift(start, end, at) is expected
