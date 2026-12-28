"""Tests for step 4.4: retries with tenacity, checked against a fake rota system and a fake clock.

No test reaches the network or waits. FakeTime's sleep moves the fake clock on by the time asked, and the rate limit
and the retries share it. Most tests pass Highest, a stand-in for random.Random whose uniform(a, b) always gives b,
so that each wait is the longest that the back-off allows, and the test knows it exactly.
"""

import asyncio
import email.utils
import random
from datetime import UTC, date, datetime

import httpx
import pytest
from pydantic import SecretStr

from main import (
    ATTEMPTS,
    DEADLINE,
    FAILED,
    NOT_A_ROTA,
    REFUSED,
    SLOW_DOWN,
    TIMED_OUT,
    UNREACHABLE,
    RateLimit,
    RotaError,
    backoff,
    engineers_with_retries,
    retry_after_seconds,
    rota_client,
)

DAY = date(2026, 12, 28)
NEW_YEAR = datetime(2027, 1, 1, tzinfo=UTC)
ROTA = {"day": "2026-12-28", "on_shift": [{"name": "Robin", "role": "engineer"}]}


class FakeTime:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class Highest:
    """uniform(a, b) gives b, and records what it was asked."""

    def __init__(self):
        self.asked = []

    def uniform(self, a, b):
        self.asked.append((a, b))
        return b


class Lowest(Highest):
    def uniform(self, a, b):
        self.asked.append((a, b))
        return a


class Scripted:
    """A fake rota system that gives its answers in order, one per attempt. An exception class is raised instead."""

    def __init__(self, *answers, fake_time=None, takes=0.0):
        self.answers = list(answers)
        self.requests = []
        self.fake_time = fake_time
        self.takes = takes

    def __call__(self, request):
        self.requests.append(request)
        if self.fake_time:
            self.fake_time.now += self.takes
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, type):
            raise answer("spec", request=request)
        return answer


def ok():
    return httpx.Response(200, json=ROTA)


def status(code, **headers):
    return httpx.Response(code, headers=headers)


class CountingLimit(RateLimit):
    def __init__(self, fake):
        super().__init__(5.0, clock=fake.clock, sleep=fake.sleep)
        self.waits = 0

    async def wait(self):
        self.waits += 1
        await super().wait()


def call(rota, fake=None, rng=None, now=lambda: NEW_YEAR):
    fake = fake or FakeTime()
    limit = CountingLimit(fake)

    async def run():
        async with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(rota)) as client:
            return await engineers_with_retries(
                client, DAY, limit, clock=fake.clock, sleep=fake.sleep, rng=rng or Highest(), now=now
            )

    return asyncio.run(run()), fake, limit


def failure(rota, fake=None, rng=None):
    with pytest.raises(RotaError) as error:
        call(rota, fake, rng)
    return error.value


# retry_after_seconds: a number of seconds, or a date.


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("120", 120.0),
        ("0", 0.0),
        (" 3 ", 3.0),
        ("Fri, 01 Jan 2027 00:00:30 GMT", 30.0),
        ("Thu, 31 Dec 2026 23:59:00 GMT", 0.0),
        (None, None),
        ("", None),
        ("soon", None),
        ("-5", None),
        ("1.5", None),
        ("\u00b2", None),
        ("\u0663", None),
    ],
    ids=[
        "seconds",
        "zero",
        "spaces",
        "a-date",
        "a-date-in-the-past",
        "none",
        "empty",
        "words",
        "negative",
        "fraction",
        "superscript-two",
        "arabic-indic-three",
    ],
)
def test_retry_after_seconds(value, seconds):
    assert retry_after_seconds(value, NEW_YEAR) == seconds


def test_a_retry_after_date_with_a_year_too_large_for_a_date_is_none(monkeypatch):
    # Python 3.12's parser raises OverflowError for a year this large, and later ones raise ValueError. The stand-in
    # makes email.utils.parsedate_to_datetime raise OverflowError on every Python, however the code imports it: the
    # function reads the date with email.utils._parsedate_tz, looked up each time it runs.
    def overflows(data):
        raise OverflowError("Python int too large to convert to C long")

    huge = "Fri, 01 Jan 99999999999999999999999 00:00:00 GMT"
    for parser in (None, overflows):
        if parser is not None:
            monkeypatch.setattr(email.utils, "_parsedate_tz", parser)
        try:
            seconds = retry_after_seconds(huge, NEW_YEAR)
        except OverflowError:
            pytest.fail("a date the parser cannot read must give None, not OverflowError")
        assert seconds is None


# backoff: full jitter, from 0 to a cap that doubles and stops at MOST_WAIT.


def test_the_cap_doubles_from_half_a_second_up_to_four():
    rng = Highest()
    assert [backoff(attempt, rng) for attempt in range(1, 7)] == [0.5, 1.0, 2.0, 4.0, 4.0, 4.0]
    assert rng.asked == [(0, 0.5), (0, 1.0), (0, 2.0), (0, 4.0), (0, 4.0), (0, 4.0)]


def test_the_wait_can_be_as_short_as_nothing():
    assert backoff(3, Lowest()) == 0


def test_with_a_real_random_generator_every_wait_is_between_0_and_the_cap():
    rng = random.Random(7)
    waits = [backoff(3, rng) for _ in range(200)]
    assert all(0 <= wait <= 2.0 for wait in waits)
    assert len(set(waits)) > 150, "jitter: the waits differ, so many clients do not retry at the same moment"


# engineers_with_retries: what is retried, how long it waits, and when it stops.


def test_an_answer_at_the_first_attempt_needs_no_retry():
    names, fake, limit = call(Scripted(ok()))
    assert names == ["Robin"]
    assert fake.sleeps == []
    assert limit.waits == 1


@pytest.mark.parametrize("code", [408, 429, 502, 503, 504])
def test_a_status_that_means_not_now_is_retried(code):
    rota = Scripted(status(code), ok())
    names, fake, _ = call(rota)
    assert names == ["Robin"]
    assert len(rota.requests) == 2
    assert fake.sleeps == [0.5]


@pytest.mark.parametrize("failure_kind", [httpx.ReadTimeout, httpx.ConnectTimeout, httpx.ConnectError])
def test_a_timeout_or_a_failure_to_connect_is_retried(failure_kind):
    rota = Scripted(failure_kind, ok())
    assert call(rota)[0] == ["Robin"]
    assert len(rota.requests) == 2


def test_the_waits_grow_between_attempts():
    rota = Scripted(status(503), status(503), status(503), ok())
    names, fake, _ = call(rota)
    assert names == ["Robin"]
    assert fake.sleeps == [0.5, 1.0, 2.0]


def test_after_the_last_attempt_its_rota_error_is_raised():
    rota = Scripted(status(503))
    error = failure(rota)
    assert str(error) == FAILED
    assert len(rota.requests) == ATTEMPTS == 4


def test_the_last_error_is_the_one_raised():
    rota = Scripted(status(503), status(502), httpx.ReadTimeout, status(429))
    assert str(failure(rota)) == SLOW_DOWN


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (status(400), FAILED),
        (status(404), FAILED),
        (status(500), FAILED),
        (status(401), REFUSED),
        (status(403), REFUSED),
        (httpx.Response(200, content=b"<html>maintenance</html>"), NOT_A_ROTA),
    ],
    ids=["400-bad-request", "404-not-found", "500-internal-server-error", "401", "403", "not-a-rota"],
)
def test_a_failure_that_means_the_request_is_wrong_is_not_retried(answer, reason):
    rota = Scripted(answer, ok())
    fake = FakeTime()
    assert str(failure(rota, fake)) == reason
    assert len(rota.requests) == 1
    assert fake.sleeps == []


def test_every_attempt_sends_the_same_request():
    rota = Scripted(status(503), ok())
    call(rota)
    assert {(r.method, str(r.url), r.headers["Authorization"]) for r in rota.requests} == {
        ("GET", "https://rota.acme-hotels.test/shifts?day=2026-12-28", "Bearer spec-key")
    }


def test_every_attempt_goes_through_the_rate_limit():
    rota = Scripted(status(503), status(503), ok())
    _, _, limit = call(rota, rng=Lowest())
    assert limit.waits == 3


def test_with_no_back_off_the_rate_limit_still_spaces_the_attempts():
    # Lowest makes every back-off 0, so only the rate limit waits: 0.2 seconds before each retry.
    rota = Scripted(status(503), status(503), ok())
    _, fake, _ = call(rota, rng=Lowest())
    assert [wait for wait in fake.sleeps if wait] == pytest.approx([0.2, 0.2])


# Retry-After and the deadline.


def test_retry_after_is_waited_for_instead_of_the_back_off():
    rota = Scripted(status(429, **{"Retry-After": "3"}), ok())
    names, fake, _ = call(rota)
    assert names == ["Robin"]
    assert fake.sleeps == [3.0]


def test_retry_after_on_503_is_honoured_too():
    rota = Scripted(status(503, **{"Retry-After": "2"}), ok())
    assert call(rota)[1].sleeps == [2.0]


def test_a_retry_after_that_makes_no_sense_falls_back_to_the_back_off():
    rota = Scripted(status(429, **{"Retry-After": "soon"}), ok())
    assert call(rota)[1].sleeps == [0.5]


def test_a_retry_after_date_is_waited_for_from_now():
    rota = Scripted(status(429, **{"Retry-After": "Fri, 01 Jan 2027 00:00:03 GMT"}), ok())
    assert call(rota, now=lambda: NEW_YEAR)[1].sleeps == [3.0]


def test_a_retry_after_byte_that_is_not_an_ascii_digit_falls_back_to_the_back_off():
    # Byte 0xB2 reads as "\u00b2", a superscript two: a digit to str.isdigit(), and not a number of seconds.
    rota = Scripted(httpx.Response(429, headers=[(b"Retry-After", b"\xb2")]), ok())
    names, fake, _ = call(rota)
    assert names == ["Robin"]
    assert fake.sleeps == [0.5]


def test_a_retry_after_beyond_the_deadline_stops_at_once():
    rota = Scripted(status(429, **{"Retry-After": "30"}), ok())
    fake = FakeTime()
    assert str(failure(rota, fake)) == SLOW_DOWN
    assert len(rota.requests) == 1
    assert fake.sleeps == []


def test_the_deadline_counts_every_wait():
    # Waits of 4 seconds: attempts at 0, 4 and 8 seconds. Another wait would end at 12, past the 10-second deadline.
    rota = Scripted(status(429, **{"Retry-After": "4"}))
    fake = FakeTime()
    assert str(failure(rota, fake)) == SLOW_DOWN
    assert len(rota.requests) == 3
    assert fake.sleeps == [4.0, 4.0]
    assert DEADLINE == 10.0


def test_the_deadline_counts_the_time_the_attempts_take():
    # Each attempt takes 3 seconds and fails: they end at 3, 6.5 and 10.5 seconds, after waits of 0.5 and 1.
    fake = FakeTime()
    rota = Scripted(httpx.ReadTimeout, fake_time=fake, takes=3.0)
    error = failure(rota, fake)
    assert str(error) == TIMED_OUT
    assert len(rota.requests) == 3
    assert fake.sleeps == [0.5, 1.0]


def test_an_unreachable_system_is_tried_four_times_then_named():
    rota = Scripted(httpx.ConnectError)
    error = failure(rota)
    assert str(error) == UNREACHABLE
    assert len(rota.requests) == 4
