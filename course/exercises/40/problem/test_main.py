"""Tests for step 4.1: the four timeouts of the rota client, how the read timeout is chosen, and what a timeout means.

Every test uses a fake rota system built with httpx.MockTransport: none reaches the network, and none waits.
"""

import random
from datetime import date

import httpx
import pytest
from pydantic import SecretStr

from main import (
    ANSWER_TIMED_OUT,
    CONNECT_TIMED_OUT,
    POOL_TIMED_OUT,
    SEND_TIMED_OUT,
    UNREACHABLE,
    RotaError,
    after_timeout,
    engineers_on_shift,
    read_timeout_from,
    rota_client,
    rota_timeout,
)

DAY = date(2026, 12, 26)


def ask(handler):
    with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(handler)) as client:
        return engineers_on_shift(client, DAY)


# rota_timeout and the client: the four limits, each set on purpose.


def test_rota_timeout_sets_all_four_limits():
    assert rota_timeout(5.0) == httpx.Timeout(connect=2.0, read=5.0, write=5.0, pool=1.0)
    assert rota_timeout(2.5) == httpx.Timeout(connect=2.0, read=2.5, write=5.0, pool=1.0)


def test_every_call_carries_the_four_limits():
    seen = []

    def fake(request):
        seen.append(request.extensions["timeout"])
        return httpx.Response(200, json={"day": "2026-12-26", "on_shift": [{"name": "Robin", "role": "engineer"}]})

    assert ask(fake) == ["Robin"]
    assert seen == [{"connect": 2.0, "read": 5.0, "write": 5.0, "pool": 1.0}]


# read_timeout_from: twice the 99th percentile of measured answers, rounded up to a half second, at least 1 second.


@pytest.mark.parametrize(
    ("seconds", "read"),
    [
        ([3.0], 6.0),
        ([2.0] * 10, 4.0),
        ([1.1] * 99 + [30.0], 2.5),
        ([0.2] * 99 + [9.0], 1.0),
        ([n / 10 for n in range(1, 101)], 20.0),
        ([n / 10 for n in range(1, 201)], 40.0),
    ],
    ids=["one-answer", "already-a-half-second", "one-slow-answer-ignored", "at-least-1", "1-to-100", "1-to-200"],
)
def test_the_read_timeout_is_twice_the_99th_percentile_rounded_up(seconds, read):
    assert read_timeout_from(seconds) == read


def test_the_order_of_the_measurements_does_not_matter():
    seconds = [n / 10 for n in range(1, 101)]
    random.Random(4).shuffle(seconds)
    assert read_timeout_from(seconds) == 20.0


def test_the_slowest_answer_counts_when_there_are_few():
    # With 50 answers, ceil(0.99 * 50) is 50: the 99th percentile is the slowest of them.
    assert read_timeout_from([0.5] * 49 + [4.2]) == 8.5


def test_no_measurements_is_an_error():
    with pytest.raises(ValueError):
        read_timeout_from([])


# after_timeout: whether the request reached the rota system decides whether it may be sent again.


def failure(kind):
    return kind("spec", request=httpx.Request("GET", "https://rota.acme-hotels.test/shifts"))


@pytest.mark.parametrize(
    ("kind", "method", "reason", "safe"),
    [
        (httpx.ConnectTimeout, "GET", CONNECT_TIMED_OUT, True),
        (httpx.ConnectTimeout, "POST", CONNECT_TIMED_OUT, True),
        (httpx.PoolTimeout, "GET", POOL_TIMED_OUT, True),
        (httpx.PoolTimeout, "PATCH", POOL_TIMED_OUT, True),
        (httpx.WriteTimeout, "PUT", SEND_TIMED_OUT, True),
        (httpx.WriteTimeout, "POST", SEND_TIMED_OUT, False),
        (httpx.ReadTimeout, "GET", ANSWER_TIMED_OUT, True),
        (httpx.ReadTimeout, "get", ANSWER_TIMED_OUT, True),
        (httpx.ReadTimeout, "DELETE", ANSWER_TIMED_OUT, True),
        (httpx.ReadTimeout, "POST", ANSWER_TIMED_OUT, False),
        (httpx.ReadTimeout, "PATCH", ANSWER_TIMED_OUT, False),
        (httpx.TimeoutException, "GET", ANSWER_TIMED_OUT, True),
        (httpx.TimeoutException, "POST", ANSWER_TIMED_OUT, False),
    ],
)
def test_after_a_timeout(kind, method, reason, safe):
    assert after_timeout(failure(kind), method) == (reason, safe)


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        (httpx.ConnectTimeout, CONNECT_TIMED_OUT),
        (httpx.WriteTimeout, SEND_TIMED_OUT),
        (httpx.ReadTimeout, ANSWER_TIMED_OUT),
        (httpx.PoolTimeout, POOL_TIMED_OUT),
    ],
)
def test_a_timeout_of_the_rota_call_names_the_limit_and_is_safe_to_retry(kind, reason):
    def fake(request):
        raise kind("spec", request=request)

    with pytest.raises(RotaError) as error:
        ask(fake)
    assert str(error.value) == reason
    assert error.value.safe_to_retry
    assert error.value.__suppress_context__


def test_an_unreachable_rota_system_is_safe_to_retry():
    def fake(request):
        raise httpx.ConnectError("spec", request=request)

    with pytest.raises(RotaError) as error:
        ask(fake)
    assert (str(error.value), error.value.safe_to_retry) == (UNREACHABLE, True)
