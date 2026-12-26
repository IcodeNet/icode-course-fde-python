"""Tests for step 4.5: a POST that calls out an engineer, retried only when that cannot call out a second one.

No test reaches the network or waits. FakeRotaSystem keeps each idempotency key with its first answer, as a real
system that supports keys does, and counts the engineers it calls out. Its `drop` list makes an attempt fail in a
chosen way: "before" fails before the call-out is made, "after" makes it and then loses the answer on the way back.
"""

import asyncio
import json
import uuid
from datetime import UTC, date, datetime

import httpx
import pytest
from pydantic import SecretStr

from main import (
    ATTEMPTS,
    FAILED,
    KEY_HEADER,
    KEY_REUSED,
    NOT_A_CALL_OUT,
    REFUSED,
    SLOW_DOWN,
    STILL_WORKING,
    TIMED_OUT,
    UNREACHABLE,
    CallOut,
    Job,
    RateLimit,
    RotaError,
    call_out_engineer,
    call_out_once,
    new_key,
    retry_after_seconds,
    rota_client,
)

JOB = Job(room="214", issue="water coming through the ceiling", day=date(2026, 12, 28))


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
    def uniform(self, a, b):
        return b


class FakeRotaSystem:
    """A rota system that remembers each key with its first answer.

    `drop` lists what happens to each attempt in turn: an httpx error class raised "before" the call-out is made or
    "after" it (the answer is lost), a status or a response answered instead, or "ok". Once the list is used up, every
    attempt is ok.
    """

    def __init__(self, *drop):
        self.drop = list(drop)
        self.remembered = {}
        self.called_out = 0
        self.requests = []

    def make(self):
        self.called_out += 1
        return httpx.Response(201, json={"call_out": f"co-{self.called_out:04d}", "engineer": "Robin"})

    def __call__(self, request):
        self.requests.append(request)
        what = self.drop.pop(0) if self.drop else "ok"
        if isinstance(what, int):
            return httpx.Response(what)
        if isinstance(what, httpx.Response):
            return what
        if isinstance(what, tuple) and what[1] == "before":
            raise what[0]("spec", request=request)
        key = request.headers.get(KEY_HEADER)
        if key is None:
            answer = self.make()
        else:
            if key not in self.remembered:
                self.remembered[key] = self.make()
            answer = self.remembered[key]
        if isinstance(what, tuple):
            raise what[0]("spec", request=request)
        return answer


def keys(*values):
    made = list(values)
    return lambda: made.pop(0)


def call(rota, make_key=new_key, fake=None, now=lambda: datetime(2027, 1, 1, tzinfo=UTC)):
    fake = fake or FakeTime()

    async def run():
        async with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(rota)) as client:
            limit = RateLimit(5.0, clock=fake.clock, sleep=fake.sleep)
            return await call_out_engineer(
                client, JOB, limit, make_key=make_key, clock=fake.clock, sleep=fake.sleep, rng=Highest(), now=now
            )

    return asyncio.run(run())


def failure(rota, make_key=new_key):
    with pytest.raises(RotaError) as error:
        call(rota, make_key)
    return error.value


async def once(handler, key):
    async with rota_client(SecretStr("spec-key"), transport=httpx.MockTransport(handler)) as client:
        return await call_out_once(client, JOB, key)


# call_out_once: the request it sends, and what each failure means.


def test_one_call_out_sends_the_job_and_the_key():
    rota = FakeRotaSystem()
    assert asyncio.run(once(rota, "key-1")) == CallOut(call_out="co-0001", engineer="Robin")
    [request] = rota.requests
    assert (request.method, request.url.path) == ("POST", "/call-outs")
    assert json.loads(request.content) == {
        "room": "214",
        "issue": "water coming through the ceiling",
        "day": "2026-12-28",
    }
    assert request.headers[KEY_HEADER] == "key-1"
    assert request.headers["Authorization"] == "Bearer spec-key"


def test_with_no_key_no_key_header_is_sent():
    rota = FakeRotaSystem()
    asyncio.run(once(rota, None))
    assert KEY_HEADER not in rota.requests[0].headers


@pytest.mark.parametrize(
    ("failure_kind", "reason", "safe_without_key"),
    [
        (httpx.ConnectTimeout, TIMED_OUT, True),
        (httpx.PoolTimeout, TIMED_OUT, True),
        (httpx.ConnectError, UNREACHABLE, True),
        (httpx.ReadTimeout, TIMED_OUT, False),
        (httpx.WriteTimeout, TIMED_OUT, False),
        (httpx.RemoteProtocolError, UNREACHABLE, False),
    ],
)
def test_a_failure_to_send_or_receive(failure_kind, reason, safe_without_key):
    for key, safe in ((None, safe_without_key), ("key-1", True)):
        with pytest.raises(RotaError) as error:
            asyncio.run(once(FakeRotaSystem((failure_kind, "before")), key))
        assert (str(error.value), error.value.safe_to_retry) == (reason, safe)


@pytest.mark.parametrize(
    ("code", "reason"),
    [(408, TIMED_OUT), (409, STILL_WORKING), (429, SLOW_DOWN), (502, FAILED), (503, FAILED), (504, FAILED)],
)
def test_a_status_that_means_not_now_is_safe_to_retry_only_with_a_key(code, reason):
    for key, safe in ((None, False), ("key-1", True)):
        with pytest.raises(RotaError) as error:
            asyncio.run(once(FakeRotaSystem(code), key))
        assert (str(error.value), error.value.safe_to_retry) == (reason, safe)


# Each answer is made inside the fake, as the network would make it: httpx reads a body, and decodes it, when the
# response is made, so the body that cannot be decoded fails there.
@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda: httpx.Response(422), KEY_REUSED),
        (lambda: httpx.Response(401), REFUSED),
        (lambda: httpx.Response(403), REFUSED),
        (lambda: httpx.Response(400), FAILED),
        (lambda: httpx.Response(500), FAILED),
        (lambda: httpx.Response(200, json={"call_out": "co-0001", "engineer": "Robin"}), FAILED),
        (lambda: httpx.Response(201, content=b"<html></html>"), NOT_A_CALL_OUT),
        (lambda: httpx.Response(201, content=b"not gzip", headers={"Content-Encoding": "gzip"}), NOT_A_CALL_OUT),
    ],
    ids=["422", "401", "403", "400", "500", "200-is-not-201", "html", "not-decodable"],
)
def test_a_status_that_means_the_request_is_wrong_is_never_retried(answer, reason):
    with pytest.raises(RotaError) as error:
        asyncio.run(once(lambda request: answer(), "key-1"))
    assert (str(error.value), error.value.safe_to_retry) == (reason, False)


# call_out_engineer: one key for every attempt, so a lost answer never calls out a second engineer.


def test_a_lost_answer_is_retried_with_the_same_key_and_calls_out_one_engineer():
    rota = FakeRotaSystem((httpx.ReadTimeout, "after"))
    assert call(rota) == CallOut(call_out="co-0001", engineer="Robin")
    assert len(rota.requests) == 2
    assert rota.called_out == 1
    assert len({request.headers[KEY_HEADER] for request in rota.requests}) == 1


def test_every_attempt_sends_the_same_body_and_key():
    rota = FakeRotaSystem(503, (httpx.ReadTimeout, "after"), 409)
    call(rota, keys("key-1"))
    assert len(rota.requests) == 4
    assert {(request.content, request.headers[KEY_HEADER]) for request in rota.requests} == {
        (rota.requests[0].content, "key-1")
    }


def test_the_key_is_made_once_per_call_out_and_each_call_out_has_its_own():
    made = []

    def make_key():
        made.append(f"key-{len(made) + 1}")
        return made[-1]

    rota = FakeRotaSystem(503, 503)
    call(rota, make_key)
    call(rota, make_key)
    assert made == ["key-1", "key-2"]
    assert [request.headers[KEY_HEADER] for request in rota.requests] == ["key-1", "key-1", "key-1", "key-2"]
    assert rota.called_out == 2


def test_without_a_key_a_lost_answer_is_not_retried():
    rota = FakeRotaSystem((httpx.ReadTimeout, "after"))
    assert str(failure(rota, make_key=None)) == TIMED_OUT
    assert len(rota.requests) == 1
    assert rota.called_out == 1
    assert KEY_HEADER not in rota.requests[0].headers


def test_without_a_key_a_503_is_not_retried():
    rota = FakeRotaSystem(503)
    assert str(failure(rota, make_key=None)) == FAILED
    assert len(rota.requests) == 1


def test_without_a_key_a_request_that_never_left_is_still_retried():
    rota = FakeRotaSystem((httpx.ConnectError, "before"))
    assert call(rota, make_key=None) == CallOut(call_out="co-0001", engineer="Robin")
    assert len(rota.requests) == 2
    assert rota.called_out == 1


def test_a_reused_key_is_not_retried():
    rota = FakeRotaSystem(422)
    assert str(failure(rota)) == KEY_REUSED
    assert len(rota.requests) == 1


def test_after_the_last_attempt_its_rota_error_is_raised():
    rota = FakeRotaSystem(*[503] * 10)
    assert str(failure(rota)) == FAILED
    assert len(rota.requests) == ATTEMPTS


def test_retry_after_is_honoured():
    fake = FakeTime()
    rota = FakeRotaSystem(httpx.Response(429, headers={"Retry-After": "2"}))
    assert call(rota, fake=fake).engineer == "Robin"
    assert fake.sleeps == [2.0]


def test_a_retry_after_date_is_waited_for_from_now():
    fake = FakeTime()
    rota = FakeRotaSystem(httpx.Response(503, headers={"Retry-After": "Fri, 01 Jan 2027 00:00:02 GMT"}))
    call(rota, fake=fake, now=lambda: datetime(2027, 1, 1, tzinfo=UTC))
    assert fake.sleeps == [2.0]


@pytest.mark.parametrize(
    "value", ["\u00b2", "\u0663", "1.5", "-5"], ids=["superscript-two", "arabic-indic-three", "fraction", "negative"]
)
def test_only_the_ascii_digits_0_to_9_are_seconds(value):
    assert retry_after_seconds(value, datetime(2027, 1, 1, tzinfo=UTC)) is None


def test_a_retry_after_byte_that_is_not_an_ascii_digit_falls_back_to_the_back_off():
    # Byte 0xB2 reads as "\u00b2", a superscript two: a digit to str.isdigit(), and not a number of seconds.
    fake = FakeTime()
    rota = FakeRotaSystem(httpx.Response(429, headers=[(b"Retry-After", b"\xb2")]))
    assert call(rota, fake=fake).engineer == "Robin"
    assert fake.sleeps == [0.5]


def test_new_key_is_a_random_uuid():
    first, second = new_key(), new_key()
    assert first != second
    assert uuid.UUID(first).version == 4
