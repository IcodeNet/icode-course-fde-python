"""A colleague's tests of on_shift. They run every line of it, and every branch, and they still miss bugs.

Make them catch every bug that the step plants (Hands-on, step 3): test the edges of each kind of shift.
"""

from datetime import time

from main import on_shift


def test_a_day_shift():
    assert on_shift(time(6, 0), time(14, 0), time(9, 30))


def test_outside_a_day_shift():
    assert not on_shift(time(6, 0), time(14, 0), time(20, 0))


def test_a_night_shift():
    assert on_shift(time(22, 0), time(6, 0), time(23, 30))


def test_a_shift_of_24_hours():
    assert on_shift(time(8, 0), time(8, 0), time(3, 0))
